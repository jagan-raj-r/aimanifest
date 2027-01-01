"""Finds models in Python source and notebooks. Code is parsed, never imported or run.

Precision first: a string is reported only when the surrounding code shows it is used as a model.
"""
import ast
import json
import re
import sys
import warnings
from dataclasses import dataclass

from ..core import known
from .names import (API_URL, CLEAR_KEY, HOSTED_ONLY_KEYS, classify, hosted_provider, is_checkpoint_key, is_model_key, is_tokenizer_key,
                    plain_name, strong, unfamiliar)
from .text import WEIGHTS, remote_code_lines, scan_shell, unpinned_downloads, unverified_downloads

# calls whose first argument names a model
LOADERS = {"from_pretrained", "SentenceTransformer", "CrossEncoder"}
DOWNLOADERS = {"snapshot_download", "hf_hub_download"}
NOT_MODEL_REPOS = {"dataset", "space"}
# libraries whose loaders take no revision=, so asking for one would be wrong advice
NO_REVISION_LIBRARIES = {"nemo"}
COMMIT_SHA = re.compile(r"[0-9a-f]{40}")
ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
REFERENCE = ".reference"
# calls whose string arguments are text or patterns, not a request to a model
NOT_MODEL_CALLS = {"print", "startswith", "endswith", "format", "join", "replace", "split", "strip", "match",
                   "search", "fullmatch", "sub", "compile", "warn", "warning", "debug", "info", "error",
                   "exception", "critical", "echo", "write"}  # ends the rule of a mention that is not a call, e.g. in a sample API response
# calls whose first argument is a model name when the function is named for asking a model (complete, embed),
# e.g. openai_complete_if_cache("solar-mini", prompt)
ASKING_CALLS = ("complet", "embed")
EXAMPLE_KEYS = {"example", "examples"}
# a name that says it holds several models: MODELS, _MODELS, models_by_size, get_available_embedding_models
MODELS_NAME = re.compile(r"(?:^|_)models(?:_|$)", re.IGNORECASE)
# notebook cells whose body is a shell script
SHELL_CELL_MAGICS = {"%%bash", "%%sh", "%%shell", "%%script"}
# notebook cell magics whose body is still Python
PYTHON_CELL_MAGICS = {"%%time", "%%timeit", "%%capture", "%%prun"}


@dataclass(frozen=True)
class Hit:
    line: int
    provider: str
    id: str
    rule: str
    defined: str | None = None  # where a variable got the value, when not on the same line


def _name_of(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        return _text(node.slice) or ""
    return ""


def _root_name(node) -> str:
    """`a` in a.b.c"""
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else ""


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
        elif func in {"getenv", "get", "ask", "prompt", "Option"}:
            # e.g. Prompt.ask("Model ID", default="org/name")
            for kw in node.keywords:
                if kw.arg == "default":
                    yield from _literals(kw.value)


def _is_fixed(node) -> bool:
    """True when the code alone decides the value: a string, or a choice between strings."""
    if _text(node) is not None:
        return True
    if isinstance(node, ast.IfExp):
        return _is_fixed(node.body) and _is_fixed(node.orelse)
    if isinstance(node, ast.BoolOp):
        return all(_is_fixed(v) for v in node.values)
    return False


def _membership_names(nodes) -> set:
    """Names tested with `x in name` or `x not in name` somewhere in a scope (given its nodes)."""
    found = set()
    for node in nodes:
        if isinstance(node, ast.Compare):
            for op, right in zip(node.ops, node.comparators):
                if isinstance(op, (ast.In, ast.NotIn)) and isinstance(right, ast.Name):
                    found.add(right.id)
    return found


class _Binding:
    """What the code assigns to one variable."""

    def __init__(self):
        self.values = []      # (string, line, file or None for the current file)
        self.runtime = False  # it can also hold a value that is not written in the code

    def add(self, value):
        if isinstance(value, ast.Constant) and value.value is None:
            return  # an empty placeholder
        if value is not None:
            self.values += [(x.value, x.lineno, None) for x in _literals(value)]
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


def _bindings(body, arguments=None, nodes=None):
    """Map each variable assigned in a scope to its _Binding. `nodes` is the scope's nodes, when already walked."""
    found = {}
    if nodes is None:
        nodes = list(_walk_scope(body))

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
    for node in nodes:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    explicit.add(id(target))
                    bind(target.id, node.value)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            explicit.add(id(node.target))
            if node.value is not None:
                bind(node.target.id, node.value)
    for node in nodes:
        # loops, unpacking, += and the like
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and id(node) not in explicit:
            bind(node.id, None)
    return found


def _attribute_bindings(cls: ast.ClassDef, nodes_of):
    """What `self.x` can hold: class fields plus assignments to self.x in the class's methods.
    `nodes_of(function)` returns a function's nodes, walked once and shared with the visit of that function."""
    found = _bindings(cls.body)
    for method in (n for n in cls.body if isinstance(n, _FUNCTIONS)):
        for node in nodes_of(method):
            if not isinstance(node, (ast.Assign, ast.AnnAssign)) or node.value is None:
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if (isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                        and target.value.id == "self"):
                    found.setdefault(target.attr, _Binding()).add(node.value)
    return found


class Modules:
    """Constants defined at the top level of the project's own modules, for following imports."""

    def __init__(self):
        self.constants = {}  # module parts -> (file, {name: _Binding})
        self._by_last = {}   # last part of a module path -> its keys in `constants`
        self.aliases = set()  # names the project gives to groups of models in a LiteLLM router

    def add(self, relative: str, tree: ast.Module):
        parts = tuple(relative.removesuffix(".py").split("/"))
        if parts[-1] == "__init__":
            parts = parts[:-1]
        fixed = {name: b for name, b in _bindings(tree.body).items() if b.values and not b.runtime}
        if parts and fixed:
            if parts not in self.constants:
                self._by_last.setdefault(parts[-1], []).append(parts)
            self.constants[parts] = (relative, fixed)

    def find(self, current: str, module: str, level: int):
        """Return (file, constants) for an import, only when exactly one module matches."""
        wanted = tuple(module.split(".")) if module else ()
        here = tuple(current.split("/")[:-1])
        if level:
            if level - 1 > len(here):
                return None
            return self.constants.get(here[:len(here) - (level - 1)] + wanted)
        if not wanted:
            return None
        if here + wanted in self.constants:  # a sibling module
            return self.constants[here + wanted]
        matches = [self.constants[k] for k in self._by_last.get(wanted[-1], ()) if k[-len(wanted):] == wanted]
        return matches[0] if len(matches) == 1 else None


class _Visitor(ast.NodeVisitor):
    def __init__(self, modules, relative, no_revision=None, carry=None, imported=None):
        self.modules = modules
        self.carry = {} if carry is None else carry  # variables set in earlier notebook cells
        self.no_revision = set() if no_revision is None else no_revision  # names imported from such libraries
        self.relative = relative
        self.found = {}          # (line, provider, id) -> Hit
        self.unresolved = set()  # lines
        self.issues = set()      # (line, rule, severity, model or None)
        self.functions = []
        self.tokenizers = []     # per function: does it use tiktoken?
        self.membership = []     # per scope: names used on the right of `in`
        self.example = 0         # depth inside an "example" entry of a dictionary
        self.scopes = []         # variable bindings, outermost first
        self.attributes = []     # self.x bindings of the enclosing classes
        self.imported = {} if imported is None else imported  # local module alias -> (file, constants)
        self.torch = {"torch"}   # names that stand for torch, numpy or torch.hub in this file
        self.numpy = {"numpy"}
        self.loaders = set()     # names imported straight from torch: `from torch import load`
        self.hashing = False     # the file imports hashlib, so a download may be checked there
        self._walked = {}        # id(function) -> its nodes, when a class has already walked them

    def nodes_of(self, function):
        """The nodes of a function's own scope, walked once however many readers need them."""
        nodes = self._walked.get(id(function))
        if nodes is None:
            nodes = self._walked[id(function)] = list(_walk_scope(function.body))
        return nodes

    def accept(self, value, line, rule, loader=False, defined=None, hosted_only=False, clear=False, plain=False):
        result = classify(value, loader)
        if plain == "checkpoint" and result and result[0] in ("hf-style", "api-catalog"):
            result = None  # runs/step_500 is a folder of the project, not an organisation/name
        result = (result or known.match(value) or (unfamiliar(value) if clear else None)
                  or (plain_name(value, strict=plain == "checkpoint") if plain else None))
        if result is None or (hosted_only and hosted_provider(result[1]) is None):
            return False
        key = (line, *result)
        if key not in self.found or (defined and not self.found[key].defined):
            self.found[key] = Hit(line, *result, rule, defined)
        return True

    def take(self, node, rule, loader=False, hosted_only=False, clear=False, plain=False):
        for literal in _literals(node):
            self.accept(literal.value, literal.lineno, rule, loader, hosted_only=hosted_only, clear=clear,
                        plain=plain)

    def mention(self) -> str:
        """REFERENCE when the code only mentions a name: a sample response, or a list for a tokenizer."""
        return REFERENCE if self.example or (self.tokenizers and self.tokenizers[-1]) else ""

    def listed_collection(self, node, suffix=None):
        """Items of a collection of models, e.g. the keys of {"voyage-3-large": {...}}. Listed names only."""
        # a table of names says what exists, not that a request is made, so it raises no retirement warning
        suffix = REFERENCE if suffix is None else suffix
        if isinstance(node, ast.Dict):
            items = node.keys
        elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            items = node.elts
        else:
            return
        for item in items:
            value = None if item is None else _text(item)
            if value is not None and known.match(value, collection=True):
                self.accept(value, item.lineno, "python.listed-collection" + suffix)

    def lookup(self, node):
        if isinstance(node, ast.Name):
            return next((s[node.id] for s in reversed(self.scopes) if node.id in s), None)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == "self" and self.attributes:
                return self.attributes[-1].get(node.attr)
            if node.value.id in self.imported:
                file, constants = self.imported[node.value.id]
                return _from_file(constants.get(node.attr), file)
        return None

    def follow(self, binding, line, rule, loader):
        """Report what a variable holds at the line that uses it."""
        hits = [self.accept(value, line, rule, loader, f"{file or self.relative}:{at}")
                for value, at, file in binding.values]
        return any(hits)

    def load(self, node, rule):
        """Handle the argument that names the model in a loader call."""
        binding = self.lookup(node)
        if binding is not None:
            if not self.follow(binding, node.lineno, f"{rule}.variable", True) or binding.runtime:
                self.unresolved.add(node.lineno)
            return
        self.take(node, rule, loader=True)
        if not _is_fixed(node):
            self.unresolved.add(node.lineno)

    def loaded_models(self, node):
        """Hugging Face style names a loader argument can hold, as written in the code."""
        if node is None:
            return []
        binding = self.lookup(node)
        values = [v for v, _, _ in binding.values] if binding else [x.value for x in _literals(node)]
        found = (classify(value, loader=True) for value in values)
        return sorted({result[1] for result in found if result and result[0] == "hf-style"})

    def pin_state(self, call) -> str:
        """'pinned' to a commit, 'unpinned', or 'unknown' when only run time can tell."""
        if any(kw.arg is None for kw in call.keywords):
            return "unknown"  # **kwargs may carry a revision
        value = next((kw.value for kw in call.keywords if kw.arg == "revision"), None)
        if value is None or (isinstance(value, ast.Constant) and value.value is None):
            return "unpinned"
        if _text(value) is not None:
            values = [_text(value)]
        else:
            binding = self.lookup(value)
            if binding is None or binding.runtime or not binding.values:
                return "unknown"
            values = [v for v, _, _ in binding.values]
        # branches and tags can be moved, so only a full commit SHA counts
        return "pinned" if all(COMMIT_SHA.fullmatch(v) for v in values) else "unpinned"

    def remote_code(self, name, value, line, models=(), pinned=False, runtime=False):
        if name == "trust_remote_code" and isinstance(value, ast.Constant) and value.value is True:
            for model in models or [None]:
                self.issues.add((line, "remote-code", "medium" if pinned else "high", model, runtime))

    def check_call(self, node, target):
        """Risks visible in one call. `target` is the argument naming the model, for loader calls."""
        models = self.loaded_models(target)
        state = self.pin_state(node)
        if state == "unpinned" and _root_name(node.func) not in self.no_revision:
            for model in models:
                self.issues.add((target.lineno, "unpinned-model", "medium", model, False))
        runtime = False
        if target is not None and not models:
            binding = self.lookup(target)
            runtime = binding.runtime if binding else not _is_fixed(target)
        for kw in node.keywords:
            self.remote_code(kw.arg, kw.value, kw.value.lineno, models, state == "pinned", runtime)

    def visit_Expr(self, node):
        if _text(node.value) is None:  # a bare string is a docstring or a comment
            self.generic_visit(node)

    def visit_Constant(self, node):
        if isinstance(node.value, str):
            for name in API_URL.findall(node.value):
                self.found.setdefault((node.lineno, "google", name), Hit(node.lineno, "google", name, "python.api-url"))
            # a name that clearly is a hosted model counts wherever it appears; if no rule above explained
            # the place, it is only mentioned (a table, a router, a prefix list), so it raises no warning
            if strong(node.value):
                self.accept(node.value, node.lineno, "python.string" + REFERENCE)

    def visit_Module(self, node):
        nodes = list(_walk_scope(node.body))
        self.scopes.append({**self.carry, **_bindings(node.body, nodes=nodes)})
        self.membership.append(_membership_names(nodes))
        self.generic_visit(node)
        self.membership.pop()
        self.scopes.pop()

    def visit_ImportFrom(self, node):
        base = (node.module or "").split(".")[0]
        if not node.level and base == "hashlib":
            self.hashing = True
        if not node.level and (node.module or "") == "torch":
            self.loaders.update(a.asname or a.name for a in node.names if a.name == "load")
        if not node.level and (node.module or "") == "torch.hub":
            pass
        if not node.level and (node.module or "").split(".")[0] in NO_REVISION_LIBRARIES:
            self.no_revision.update(a.asname or a.name for a in node.names)
        if self.modules is None or not self.scopes:
            return
        source = self.modules.find(self.relative, node.module or "", node.level)
        for alias in node.names:
            local = alias.asname or alias.name
            if source and alias.name in source[1]:
                self.scopes[-1][local] = _from_file(source[1][alias.name], source[0])
                if len(self.scopes) == 1:
                    self.carry[local] = self.scopes[-1][local]  # a later notebook cell still sees it
            else:  # the imported name may itself be a module
                dotted = f"{node.module}.{alias.name}" if node.module else alias.name
                module = self.modules.find(self.relative, dotted, node.level)
                if module:
                    self.imported[local] = module

    def visit_Import(self, node):
        for alias in node.names:
            if alias.name == "hashlib":
                self.hashing = True
            if alias.name == "torch":
                self.torch.add(alias.asname or alias.name)
            if alias.name == "numpy":
                self.numpy.add(alias.asname or alias.name)
            if alias.name.split(".")[0] in NO_REVISION_LIBRARIES:
                self.no_revision.add(alias.asname or alias.name.split(".")[0])
        if self.modules is None:
            return
        for alias in node.names:
            module = self.modules.find(self.relative, alias.name, 0)
            if module and (alias.asname or "." not in alias.name):
                self.imported[alias.asname or alias.name] = module

    def visit_ClassDef(self, node):
        self.attributes.append(_attribute_bindings(node, self.nodes_of))
        self.generic_visit(node)
        self.attributes.pop()

    def unsafe_load(self, node, func):
        """torch.load and numpy.load with pickle, and downloads of weight files that nothing checks."""
        dotted = isinstance(node.func, ast.Attribute)
        root = _root_name(node.func)
        keywords = {kw.arg: kw.value for kw in node.keywords}
        if any(kw.arg is None for kw in node.keywords):
            return  # **kwargs may carry the safe setting
        line = node.lineno
        if func == "load" and ((dotted and root in self.torch) or (not dotted and func in self.loaders)):
            safe = keywords.get("weights_only")
            if isinstance(safe, ast.Constant) and safe.value is False:
                self.issues.add((line, "unsafe-load", "high", None, False))
            elif safe is None:
                self.issues.add((line, "unsafe-load", "medium", None, False))
        elif func == "load" and dotted and root in self.numpy:
            allow = keywords.get("allow_pickle")
            if isinstance(allow, ast.Constant) and allow.value is True:
                self.issues.add((line, "unsafe-load", "medium", None, False))
        elif func == "load_state_dict_from_url":
            check = keywords.get("check_hash")
            if not (isinstance(check, ast.Constant) and check.value is True) and check is None:
                self.issues.add((line, "unverified-download", "medium", None, False))
        elif func in {"urlretrieve", "download"} and (root in {"urllib", "request", "wget", "urlretrieve"} or not dotted):
            url = node.args[0] if node.args else keywords.get("url")
            binding = self.lookup(url) if url is not None else None
            values = [v for v, _, _ in binding.values] if binding else [x.value for x in _literals(url)] if url is not None else []
            if any(v.split("?")[0].lower().endswith(WEIGHTS) for v in values if isinstance(v, str)):
                self.issues.add((line, "unverified-download", "medium", None, False))

    def visit_Call(self, node):
        self.unsafe_load(node, _name_of(node.func))
        if any(kw.arg == "repo_type" and _text(kw.value) in NOT_MODEL_REPOS for kw in node.keywords):
            self.generic_visit(node)
            return
        func = _name_of(node.func)
        followed = set()
        target = None
        if func in LOADERS or func in DOWNLOADERS:
            keys = {"pretrained_model_name_or_path", "repo_id", "model_name_or_path"}
            target = node.args[0] if node.args else next(
                (kw.value for kw in node.keywords if kw.arg in keys), None)
            if target is not None:
                self.load(target, f"hf.{func}")
                followed.add(id(target))
        if func == "pipeline":
            for kw in node.keywords:
                # `tokenizer=` is often an object that was loaded earlier, so only follow `model=`
                if kw.arg == "model":
                    self.load(kw.value, "hf.pipeline")
                    followed.add(id(kw.value))
                    target = kw.value
                elif kw.arg == "tokenizer":
                    self.take(kw.value, "hf.pipeline", loader=True)
        # os.getenv("LLM_MODEL", "x"), or a project's own helper such as get_env_value(...)
        if (len(node.args) >= 2 and (func in {"get", "getenv"} or "env" in func.lower())
                and ENV_NAME.fullmatch(_text(node.args[0]) or "") and is_model_key(_text(node.args[0]))):
            self.take(node.args[1], "python.env-default", clear=True)
        self.check_call(node, target)
        self.call_arguments(node, func)
        if func == "add_argument" and node.args:
            option = (_text(node.args[0]) or "").lstrip("-").replace("-", "_")
            for kw in node.keywords:
                if kw.arg == "default":
                    self.remote_code(option, kw.value, kw.value.lineno)
        if func == "add_argument" and node.args and is_model_key(_text(node.args[0]) or ""):
            for kw in node.keywords:
                if kw.arg in {"default", "choices"}:
                    self.take(kw.value, "python.option-default")
        for kw in node.keywords:
            if not kw.arg or id(kw.value) in followed:
                continue
            if is_model_key(kw.arg):
                self.take(kw.value, "python.keyword" + (REFERENCE if is_tokenizer_key(kw.arg) else ""),
                          clear=bool(CLEAR_KEY.search(kw.arg)))
                binding = self.lookup(kw.value)
                if binding is not None:
                    self.follow(binding, kw.value.lineno, "python.keyword.variable", False)
            elif kw.arg in HOSTED_ONLY_KEYS:
                self.take(kw.value, "python.keyword", hosted_only=True)
            elif is_checkpoint_key(kw.arg):
                self.take(kw.value, "python.keyword", plain="checkpoint")
        self.generic_visit(node)

    def assigned(self, name, value, direct=False):
        self.remote_code(name, value, getattr(value, "lineno", 0))
        # names in sample API responses, and lists of names for a tokenizer, are mentioned rather than called;
        # so is a collection used for `x in names`, which classifies models without calling them
        sorting = bool(self.membership) and name in self.membership[-1]
        rule = "python.assignment" + (REFERENCE if sorting or is_tokenizer_key(name) else self.mention())
        if is_model_key(name):
            self.take(value, rule, clear=direct and bool(CLEAR_KEY.search(name)))
        elif name.lower() in HOSTED_ONLY_KEYS or name.lower().startswith("models_to_"):
            self.take(value, rule, hosted_only=True)
        elif is_checkpoint_key(name):
            self.take(value, rule, plain="checkpoint")
        if MODELS_NAME.search(name):  # after the above, so a name that is also a plain setting keeps its rule
            self.listed_collection(value)

    def visit_Assign(self, node):
        for target in node.targets:
            self.assigned(_name_of(target), node.value, direct=True)
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self.assigned(_name_of(node.target), node.value, direct=True)
        self.generic_visit(node)

    def call_arguments(self, node, func):
        """A hosted model name given straight to a call, e.g. dspy.LM("openai/gpt-4o").

        Only a name that is clearly a hosted model counts (a provider's own pattern, or provider/model),
        never an organisation/name, because the call itself says nothing about what it takes.
        """
        last = (func or "").rsplit(".", 1)[-1].lower()
        if last in NOT_MODEL_CALLS or last.startswith(("assert", "log")):
            return
        rule = "python.call-argument" + (REFERENCE if "token" in last or "encoding" in last else self.mention())
        first = _text(node.args[0]) if node.args else None
        if first and any(word in last for word in ASKING_CALLS) and "token" not in last and not strong(first):
            self.accept(first, node.args[0].lineno, "python.call-positional" + self.mention(), plain=True)
        for arg in node.args:
            value = _text(arg)
            if value and strong(value):
                self.accept(value, arg.lineno, rule)

    def visit_List(self, node):
        self.table(node)
        self.generic_visit(node)

    visit_Tuple = visit_Set = visit_List

    def table(self, node):
        """A list of at least two listed model names, or of (name, value) pairs, is a table of models:
        what the code supports or limits, not a request to any of them."""
        items = []
        for item in node.elts:
            if isinstance(item, (ast.Tuple, ast.List)) and item.elts:
                item = item.elts[0]  # (name, limit) pairs
            value = _text(item)
            if value and known.match(value, collection=True):
                items.append((value, item.lineno))
        if len(items) >= 2:
            for value, line in items:
                self.accept(value, line, "python.listed-collection" + REFERENCE)

    def visit_Dict(self, node):
        if any(_text(k) == "repo_type" and _text(v) in NOT_MODEL_REPOS
               for k, v in zip(node.keys, node.values) if k is not None):
            self.generic_visit(node)
            return
        entries = {_text(k): v for k, v in zip(node.keys, node.values) if k is not None}
        if self.modules is not None and "litellm_params" in entries:
            # a router entry: `model_name` is the project's own label, the real model is inside
            alias = _text(entries.get("model_name"))
            if alias:
                self.modules.aliases.add(alias.lower())
        for key, value in zip(node.keys, node.values):
            if key is not None:
                # {"model": "all-MiniLM-L6-v2"} is a model setting, so an unfamiliar name counts
                self.assigned(_text(key) or "", value, direct=True)
        # a table with several listed names as keys is a table of models, e.g. {"text-embedding-3-small": 1536, ...}
        keys = [_text(k) for k in node.keys if k is not None]
        if sum(1 for k in keys if k and known.match(k, collection=True)) >= 2:
            self.listed_collection(node)
        for key, value in zip(node.keys, node.values):
            if key is not None:
                self.visit(key)
            sample = key is not None and (_text(key) or "").lower() in EXAMPLE_KEYS
            self.example += sample
            self.visit(value)
            self.example -= sample

    def visit_FunctionDef(self, node):
        args = node.args.posonlyargs + node.args.args
        pairs = list(zip(args[len(args) - len(node.args.defaults):], node.args.defaults))
        pairs += [(a, d) for a, d in zip(node.args.kwonlyargs, node.args.kw_defaults) if d is not None]
        for arg, default in pairs:
            self.assigned(arg.arg, default, direct=True)  # a parameter named model is a model setting
        self.functions.append(node.name)
        nodes = self._walked.pop(id(node), None) or list(_walk_scope(node.body))
        self.tokenizers.append(any(
            isinstance(n, (ast.Import, ast.ImportFrom))
            and "tiktoken" in [(getattr(n, "module", None) or "").split(".")[0]] + [a.name.split(".")[0] for a in n.names]
            for n in nodes))
        self.scopes.append(_bindings(node.body, node.args, nodes))
        self.membership.append(_membership_names(nodes))
        self.generic_visit(node)
        self.membership.pop()
        self.scopes.pop()
        self.tokenizers.pop()
        self.functions.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Return(self, node):
        # e.g. def valid_models(): return ["org/a", "org/b"]
        if self.functions and self.functions[-1].lower().endswith("models") and node.value:
            self.take(node.value, "python.model-list")
            self.listed_collection(node.value)
        self.generic_visit(node)


def _from_file(binding, file):
    if binding is None:
        return None
    copy = _Binding()
    copy.values = [(value, line, file) for value, line, _ in binding.values]
    copy.runtime = binding.runtime
    return copy


# lines a notebook accepts but Python does not
NOTEBOOK_ONLY = re.compile(
    r"%{1,2}[A-Za-z]"                       # %magic (a line starting "% (" is ordinary Python)
    r"|!(?!=)"                              # !shell command
    r"|[\w, ]+=\s*[!%]\w"                   # x = !command
    r"|pip3?\s+(?:install|uninstall)\s"     # pip without "%"
    r"|(?:ls|cd|cat|mkdir)\s+(?:-\w+\s+)?(?:\.{0,2}/|~/)"  # shell-like command on a path, without "%"
    r"|\?{0,2}[A-Za-z_][\w.]*\?{1,2}\s*$"   # help: name? or name??
    r"|\?{1,2}[A-Za-z_][\w.]*\s*$"          # help: ?name
)


STRING_OR_COMMENT = re.compile(r"""'[^']*'|"[^"]*"|#.*""")


def _bracket_change(line: str) -> int:
    """How much a line opens more brackets than it closes, ignoring one-line strings and comments."""
    code = STRING_OR_COMMENT.sub("", line)
    return sum(code.count(c) for c in "([{") - sum(code.count(c) for c in ")]}")


def strip_magics(source: str) -> str:
    """Replace notebook magics and shell escapes with `pass`, keeping line numbers and indentation."""
    lines, continued, depth = source.split("\n"), False, 0
    for index, line in enumerate(lines):
        text = line.lstrip()
        inside = depth > 0  # a line inside brackets is a continuation: `% b)` is a remainder, not a magic
        depth = max(0, depth + _bracket_change(line))
        if inside:
            continue
        if continued:
            continued = line.rstrip().endswith("\\")
            lines[index] = ""
        elif NOTEBOOK_ONLY.match(text):
            continued = line.rstrip().endswith("\\")
            lines[index] = line[:len(line) - len(text)] + "pass"
    return "\n".join(lines)


def parse(source: str) -> ast.Module:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return ast.parse(source)


DEEPEST = 10_000  # the recursion limit while one tree is visited; a long `"a" + "a" + ...` is a deep tree


def scan_tree(tree, modules=None, relative="", no_revision=None, carry=None, imported=None):
    """Return ([Hit], [unresolved lines], [(line, rule, severity, model, runtime)])."""
    visitor = _Visitor(modules, relative, no_revision, carry, imported)
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, DEEPEST))
    try:
        visitor.visit(tree)
    finally:
        sys.setrecursionlimit(limit)
    hits = sorted(visitor.found.values(), key=lambda h: (h.line, h.id))
    if visitor.hashing:  # the file computes a hash somewhere; a download there may be checked
        visitor.issues = {i for i in visitor.issues if i[1] != "unverified-download"}
    issues = sorted(visitor.issues, key=lambda i: (i[0], i[1], i[3] or ""))
    return hits, sorted(visitor.unresolved), issues


def scan_notebook(source: str, modules=None, relative=""):
    """Return ([(cell, Hit)], [(cell, line)], failed cell count, [(cell, issue)])."""
    found, unresolved, failed, issues = [], [], 0, []
    no_revision = set()  # imports carry over from one cell to the next
    carry = {}           # and so do variables, and names imported from the project's own files
    imported = {}        # and project modules imported under a name

    def shell_flags(cell, lines):
        issues.extend((cell, (line, "remote-code", "high", None, False))
                      for line in remote_code_lines("\n".join(lines), "shell"))
        issues.extend((cell, (line, "unpinned-model", "medium", model, False))
                      for line, model in unpinned_downloads("\n".join(lines)))
        issues.extend((cell, (line, "unverified-download", "medium", None, False))
                      for line, _ in unverified_downloads("\n".join(lines), relative))

    document = json.loads(source)
    cells = document.get("cells", []) if isinstance(document, dict) else None
    if not isinstance(cells, list):
        raise ValueError("not a notebook: it has no list of cells")
    for number, cell in enumerate(cells):
        if not isinstance(cell, dict):
            failed += 1  # a cell of the wrong shape cannot be read
            continue
        if cell.get("cell_type") != "code":
            continue
        code = cell.get("source", "")
        if isinstance(code, list) and all(isinstance(line, str) for line in code):
            code = "".join(code)
        elif not isinstance(code, str):
            failed += 1
            continue
        first = code.lstrip().split(maxsplit=1)
        if first and first[0] in SHELL_CELL_MAGICS:
            found += [(number, Hit(line, provider, model_id, rule))
                      for line, provider, model_id, rule in scan_shell(code, relative)]
            shell_flags(number, code.split("\n"))
            continue
        if first and first[0].startswith("%%") and first[0] not in PYTHON_CELL_MAGICS:
            continue  # an HTML or file-writing cell
        # `!command` lines are shell; blank the others so that line numbers stay the same
        shell = [x.lstrip()[1:] if x.lstrip().startswith("!") else "" for x in code.split("\n")]
        shell_flags(number, shell)
        if any(shell):  # `!huggingface-cli download org/x` and the like
            found += [(number, Hit(line, provider, model_id, rule))
                      for line, provider, model_id, rule in scan_shell("\n".join(shell), relative)]
        try:
            tree = parse(strip_magics(code))
            hits, runtime, risks = scan_tree(tree, modules, relative, no_revision, carry, imported)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            failed += 1
            continue
        for name, binding in _bindings(tree.body).items():
            carry[name] = _from_file(binding, f"{relative} cell {number}")
        found += [(number, hit) for hit in hits]
        unresolved += [(number, line) for line in runtime]
        issues += [(number, issue) for issue in risks]
    return found, unresolved, failed, issues
