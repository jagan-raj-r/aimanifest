"""Finds Hugging Face style model IDs in Python, notebooks and YAML.

Precision first: a string is reported only when the surrounding code shows it is used as a model.
"""
import ast
import json
import re
import warnings

# organisation/name
REPO_ID = re.compile(r"[A-Za-z0-9][\w.-]{0,95}/[A-Za-z0-9][\w.:-]{0,95}")
# a name without an organisation, accepted only as the argument of a Hugging Face loader
BARE_ID = re.compile(r"[A-Za-z][\w.-]{2,95}")
# variable, keyword, parameter, option or YAML key names that hold a model
MODEL_KEY = re.compile(
    r"(?:^|_)(?:(?:model|models|llm|vision_tower|tokenizer)(?:_(?:id|ids|name|names|path|name_or_path|checkpoint))?"
    r"|repo_id)$", re.IGNORECASE)

# calls whose first argument names a model
LOADERS = {"from_pretrained", "SentenceTransformer", "CrossEncoder"}
DOWNLOADERS = {"snapshot_download", "hf_hub_download"}
NOT_MODEL_REPOS = {"dataset", "space"}
# notebook cell magics whose body is still Python
PYTHON_CELL_MAGICS = {"%%time", "%%timeit", "%%capture", "%%prun"}

FILE_SUFFIXES = (".json", ".jsonl", ".yaml", ".yml", ".txt", ".csv", ".tsv", ".py", ".sh", ".md",
                 ".pt", ".pth", ".bin", ".pkl", ".ckpt", ".safetensors", ".gguf", ".onnx",
                 ".parquet", ".pdf", ".png", ".jpg", ".zip", ".log")
NOT_ORGS = {"application", "text", "image", "audio", "video", "multipart", "path", "checkpoints",
            "checkpoint", "models", "model", "data", "datasets", "outputs", "output", "results",
            "weights", "ckpt", "logs", "tmp", "home", "workspace", "configs", "config", "src", "usr",
            "mock", "fake", "dummy"}


def is_repo_id(value: str) -> bool:
    if not REPO_ID.fullmatch(value):
        return False
    org, name = value.split("/")
    return (org.lower() not in NOT_ORGS
            and not name.lower().endswith(FILE_SUFFIXES)
            and "path/to" not in value.lower())


def is_model_key(name: str) -> bool:
    return bool(MODEL_KEY.search(name.lstrip("-").replace("-", "_")))


def _name_of(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        return _text(node.slice) or ""
    return ""


def _text(node) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _literals(node):
    """String constants a value expression can evaluate to."""
    if _text(node) is not None:
        yield node
    elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for item in node.elts:
            yield from _literals(item)
    elif isinstance(node, ast.BoolOp):
        for item in node.values:
            yield from _literals(item)
    elif isinstance(node, ast.IfExp):
        yield from _literals(node.body)
        yield from _literals(node.orelse)
    elif isinstance(node, ast.Call):
        func = _name_of(node.func)
        if func in {"field", "Field"}:
            for kw in node.keywords:
                if kw.arg == "default":
                    yield from _literals(kw.value)
            if func == "Field" and node.args:
                yield from _literals(node.args[0])
        elif func in {"getenv", "get"} and len(node.args) == 2:
            yield from _literals(node.args[1])


class _Visitor(ast.NodeVisitor):
    def __init__(self):
        self.found = {}          # (line, id) -> rule
        self.unresolved = set()  # lines
        self.functions = []

    def take(self, node, rule, bare=False):
        for literal in _literals(node):
            value = literal.value.strip()
            if is_repo_id(value) or (bare and BARE_ID.fullmatch(value) and "." not in value[-6:]):
                self.found.setdefault((literal.lineno, value), rule)

    def visit_Call(self, node):
        if any(kw.arg == "repo_type" and _text(kw.value) in NOT_MODEL_REPOS for kw in node.keywords):
            self.generic_visit(node)
            return
        func = _name_of(node.func)
        if func in LOADERS or func in DOWNLOADERS:
            keys = {"pretrained_model_name_or_path", "repo_id", "model_name_or_path"}
            target = node.args[0] if node.args else next(
                (kw.value for kw in node.keywords if kw.arg in keys), None)
            if target is not None:
                self.take(target, f"hf.{func}", bare=True)
                if isinstance(target, (ast.Name, ast.Attribute, ast.Subscript)):
                    self.unresolved.add(node.lineno)
        if func == "pipeline":
            for kw in node.keywords:
                if kw.arg in {"model", "tokenizer"}:
                    self.take(kw.value, "hf.pipeline", bare=True)
        if func == "add_argument" and node.args and is_model_key(_text(node.args[0]) or ""):
            for kw in node.keywords:
                if kw.arg in {"default", "choices"}:
                    self.take(kw.value, "python.option-default")
        for kw in node.keywords:
            if kw.arg and is_model_key(kw.arg):
                self.take(kw.value, "python.keyword")
        self.generic_visit(node)

    def visit_Assign(self, node):
        if any(is_model_key(_name_of(t)) for t in node.targets):
            self.take(node.value, "python.assignment")
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if node.value is not None and is_model_key(_name_of(node.target)):
            self.take(node.value, "python.assignment")
        self.generic_visit(node)

    def visit_Dict(self, node):
        if any(_text(k) == "repo_type" and _text(v) in NOT_MODEL_REPOS
               for k, v in zip(node.keys, node.values) if k is not None):
            self.generic_visit(node)
            return
        for key, value in zip(node.keys, node.values):
            if key is not None and is_model_key(_text(key) or ""):
                self.take(value, "python.dict-entry")
        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        args = node.args.posonlyargs + node.args.args
        pairs = list(zip(args[len(args) - len(node.args.defaults):], node.args.defaults))
        pairs += [(a, d) for a, d in zip(node.args.kwonlyargs, node.args.kw_defaults) if d is not None]
        for arg, default in pairs:
            if is_model_key(arg.arg):
                self.take(default, "python.parameter-default")
        self.functions.append(node.name)
        self.generic_visit(node)
        self.functions.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Return(self, node):
        # e.g. def valid_models(): return ["org/a", "org/b"]
        if self.functions and self.functions[-1].lower().endswith("models") and node.value:
            self.take(node.value, "python.model-list")
        self.generic_visit(node)


def strip_magics(source: str) -> str:
    """Replace notebook magics and shell escapes with `pass`, keeping line numbers and indentation."""
    lines, continued = source.split("\n"), False
    for index, line in enumerate(lines):
        text = line.lstrip()
        if continued:
            continued = line.rstrip().endswith("\\")
            lines[index] = ""
        elif text.startswith(("%", "!")) or re.match(r"[\w, ]+=\s*[!%]\w", text):
            continued = line.rstrip().endswith("\\")
            lines[index] = line[:len(line) - len(text)] + "pass"
    return "\n".join(lines)


def scan_python(source: str):
    """Return ([(line, id, rule)], [unresolved lines]). Raises SyntaxError."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tree = ast.parse(source)
    visitor = _Visitor()
    visitor.visit(tree)
    found = sorted((line, value, rule) for (line, value), rule in visitor.found.items())
    return found, sorted(visitor.unresolved)


def scan_notebook(source: str):
    """Return ([(cell, line, id, rule)], [(cell, line)], failed cell count)."""
    found, unresolved, failed = [], [], 0
    cells = json.loads(source).get("cells", [])
    for number, cell in enumerate(cells):
        if cell.get("cell_type") != "code":
            continue
        code = cell.get("source", "")
        code = code if isinstance(code, str) else "".join(code)
        first = code.lstrip().split(maxsplit=1)
        if first and first[0].startswith("%%") and first[0] not in PYTHON_CELL_MAGICS:
            continue  # a shell, HTML or file-writing cell
        try:
            hits, runtime = scan_python(strip_magics(code))
        except (SyntaxError, ValueError, RecursionError):
            failed += 1
            continue
        found += [(number, *hit) for hit in hits]
        unresolved += [(number, line) for line in runtime]
    return found, unresolved, failed


YAML_PAIR = re.compile(r"""^\s*(?:-\s+)?["']?([\w.-]+)["']?\s*:\s*["']?([^\s"'#]+)["']?\s*(?:#.*)?$""")


def scan_yaml(source: str):
    """Return [(line, id, rule)] for 'model-like key: org/name' lines."""
    found = []
    for number, line in enumerate(source.split("\n"), 1):
        match = YAML_PAIR.match(line.rstrip("\r"))
        if match and is_model_key(match[1].split(".")[-1]) and is_repo_id(match[2]):
            found.append((number, match[2], "yaml.key"))
    return found
