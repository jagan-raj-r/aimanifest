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


def _is_fixed(node) -> bool:
    """True when the code alone decides the value: a string, or a choice between strings."""
    if _text(node) is not None:
        return True
    if isinstance(node, ast.IfExp):
        return _is_fixed(node.body) and _is_fixed(node.orelse)
    if isinstance(node, ast.BoolOp):
        return all(_is_fixed(v) for v in node.values)
    return False


class _Binding:
    """What the code assigns to one variable."""

    def __init__(self):
        self.literals = []
        self.runtime = False  # it can also hold a value that is not written in the code

    def add(self, value):
        if isinstance(value, ast.Constant) and value.value is None:
            return  # an empty placeholder
        if value is not None:
            self.literals += list(_literals(value))
        if value is None or not _is_fixed(value):
            self.runtime = True


_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPES = (*_FUNCTIONS, ast.ClassDef, ast.Lambda)


def _walk_scope(nodes):
    """All nodes belonging to one scope, without entering nested functions or classes."""
    pending = list(nodes)
    while pending:
        node = pending.pop()
        yield node
        if not isinstance(node, _SCOPES):
            pending.extend(ast.iter_child_nodes(node))


def _bindings(body, arguments=None):
    """Map each variable assigned in a scope to its _Binding."""
    found = {}

    def bind(name, value):
        found.setdefault(name, _Binding()).add(value)

    if arguments is not None:
        positional = arguments.posonlyargs + arguments.args
        defaults = [None] * (len(positional) - len(arguments.defaults)) + list(arguments.defaults)
        every = list(zip(positional, defaults)) + list(zip(arguments.kwonlyargs, arguments.kw_defaults))
        every += [(a, None) for a in (arguments.vararg, arguments.kwarg) if a is not None]
        for arg, default in every:
            bind(arg.arg, None)  # the caller can pass anything
            if default is not None:
                bind(arg.arg, default)
    explicit = set()  # ids of Name nodes already handled
    for node in _walk_scope(body):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    explicit.add(id(target))
                    bind(target.id, node.value)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            explicit.add(id(node.target))
            if node.value is not None:
                bind(node.target.id, node.value)
    for node in _walk_scope(body):
        # loops, unpacking, += and the like
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and id(node) not in explicit:
            bind(node.id, None)
    return found


def _attribute_bindings(cls: ast.ClassDef):
    """What `self.x` can hold: class fields plus assignments to self.x in the class's methods."""
    found = _bindings(cls.body)
    for method in (n for n in cls.body if isinstance(n, _FUNCTIONS)):
        for node in _walk_scope(method.body):
            if not isinstance(node, (ast.Assign, ast.AnnAssign)) or node.value is None:
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                        and target.value.id == "self"):
                    found.setdefault(target.attr, _Binding()).add(node.value)
    return found


class _Visitor(ast.NodeVisitor):
    def __init__(self):
        self.found = {}          # (line, id) -> rule
        self.unresolved = set()  # lines
        self.functions = []
        self.scopes = []         # variable bindings, outermost first
        self.attributes = []     # self.x bindings of the enclosing classes

    def accept(self, value, line, rule, bare):
        value = value.strip()
        if is_repo_id(value) or (bare and BARE_ID.fullmatch(value) and "." not in value[-6:]
                                 and value.lower() not in NOT_ORGS):
            self.found.setdefault((line, value), rule)
            return True
        return False

    def take(self, node, rule, bare=False):
        for literal in _literals(node):
            self.accept(literal.value, literal.lineno, rule, bare)

    def lookup(self, node):
        if isinstance(node, ast.Name):
            return next((s[node.id] for s in reversed(self.scopes) if node.id in s), None)
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id == "self" and self.attributes):
            return self.attributes[-1].get(node.attr)
        return None

    def load(self, node, rule):
        """Handle the argument that names the model in a loader call."""
        binding = self.lookup(node)
        if binding is not None:
            # report the line where the model is loaded
            hits = [self.accept(x.value, node.lineno, f"{rule}.variable", True) for x in binding.literals]
            if binding.runtime or not any(hits):
                self.unresolved.add(node.lineno)
            return
        self.take(node, rule, bare=True)
        if not _is_fixed(node):
            self.unresolved.add(node.lineno)

    def visit_Module(self, node):
        self.scopes.append(_bindings(node.body))
        self.generic_visit(node)
        self.scopes.pop()

    def visit_ClassDef(self, node):
        self.attributes.append(_attribute_bindings(node))
        self.generic_visit(node)
        self.attributes.pop()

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
                self.load(target, f"hf.{func}")
        if func == "pipeline":
            for kw in node.keywords:
                # `tokenizer=` is often an object that was loaded earlier, so only follow `model=`
                if kw.arg == "model":
                    self.load(kw.value, "hf.pipeline")
                elif kw.arg == "tokenizer":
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
        self.scopes.append(_bindings(node.body, node.args))
        self.generic_visit(node)
        self.scopes.pop()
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
