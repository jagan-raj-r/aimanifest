"""A light reader for JavaScript and TypeScript: no parsing, line by line.

It finds a model name in the places that code shows one: a model key in an object or assignment (`model: "gpt-4o"`,
`modelName = '...'`), a provider call of the Vercel AI SDK style (`openai("gpt-4o")`), an environment variable with
a default (`process.env.MODEL || "gpt-4o"`) and a Hugging Face loader (`pipeline("task", "Xenova/name")`). It does
not follow variables or imports, so a name built at run time is missed, and it never runs the code.
"""
import re

from ..core import known
from .config import _result, _snake
from .names import classify, is_model_key, strong

KEY_VALUE = re.compile(r"""(?<![\w$.])(["']?)([A-Za-z_$][\w$-]*)\1\s*[:=]\s*(["'`])([^"'`\n]{1,120})\3""")
PROVIDER_CALL = re.compile(
    r"""\b(?:openai|anthropic|google|vertex|mistral|groq|cohere|xai|deepseek|perplexity|togetherai|fireworks|bedrock|"""
    r"""azure|ollama|openrouter|cerebras)\w*\s*(?:\.\w+)?\(\s*(["'])([A-Za-z0-9][\w./:-]{2,80})\1""")
ENV_DEFAULT = re.compile(r"""process\.env\.(\w+)\s*(?:\|\||\?\?)\s*(["'`])([^"'`\n]{1,120})\2""")
HF_LOADER = re.compile(r"""\b(?:from_pretrained|pipeline)\(\s*(?:["'][\w-]+["']\s*,\s*)?(["'])([\w.-]+/[\w.-]+)\1""")
STRING = re.compile(r"""(["'`])([A-Za-z0-9][\w./:-]{4,60})\1""")
LINE_COMMENT = re.compile(r"""(?<![:"'\w])//.*$""")


def _code_lines(source: str):
    """(number, line) without comments. A line inside /* ... */ is skipped."""
    inside = False
    for number, raw in enumerate(source.split("\n"), 1):
        line = raw
        if inside:
            if "*/" not in line:
                continue
            line, inside = line.split("*/", 1)[1], False
        while "/*" in line:
            head, _, rest = line.partition("/*")
            if "*/" in rest:
                line = head + rest.split("*/", 1)[1]
            else:
                line, inside = head, True
        line = LINE_COMMENT.sub("", line)
        if line.strip():
            yield number, line


def scan_javascript(source: str):
    """[(line, provider, id, rule)] for JavaScript and TypeScript source text."""
    found = []
    for number, line in _code_lines(source):
        hits = {}
        for _, key, _, value in KEY_VALUE.findall(line):
            result = _result(key, value)
            if result:
                hits[result[1]] = (result[0], "js.key" + (".reference" if result[2] else ""))
        for variable, _, value in ENV_DEFAULT.findall(line):
            if is_model_key(_snake(variable)):
                result = _result(variable, value)
                if result:
                    hits[result[1]] = (result[0], "js.env-default")
        for _, value in PROVIDER_CALL.findall(line):
            result = classify(value) or known.match(value)
            if result:
                hits.setdefault(result[1], (result[0], "js.provider-call"))
        for _, value in HF_LOADER.findall(line):
            result = classify(value, loader=True)
            if result and result[0] == "hf-style":
                hits.setdefault(result[1], (result[0], "js.hf-loader"))
        for _, value in STRING.findall(line):
            result = strong(value)  # a name that is clearly a hosted model, wherever it appears: only mentioned
            if result:
                hits.setdefault(result[1], (result[0], "js.string.reference"))
        found += [(number, provider, model_id, rule) for model_id, (provider, rule) in hits.items()]
    return found
