"""Decides whether a string names a model, and who serves it.

Providers:
  openai, anthropic, google, ...  a hosted model name that matches that provider's naming
  api-catalog                     a hosted catalogue style such as meta/llama-3.1-8b-instruct,
                                  used by NVIDIA, Replicate and others
  hf-style                        organisation/name, or a name given to a model loader.
                                  Not confirmed against any registry.
"""
import json
import re
from functools import cache
from importlib import resources

from ..core import known

REPO_ID = re.compile(r"[A-Za-z0-9][\w.-]{0,95}/[A-Za-z0-9][\w.:-]{0,95}")
# a name without an organisation, accepted only as the argument of a model loader
BARE_ID = re.compile(r"[A-Za-z][\w.-]{2,95}")
# variable, keyword, parameter, option or key names that hold a model
MODEL_KEY = re.compile(
    r"(?:^|_)(?:(?:model|models|llm|lm|vision_tower|tokenizer)(?:_(?:id|ids|name|names|path|name_or_path|checkpoint))?"
    r"|repo_id|(?:default|pretrained)_checkpoint)$", re.IGNORECASE)
# a setting that names a pretrained checkpoint: a plain name such as bert-base-uncased counts there
CHECKPOINT_KEY = re.compile(r"(?:^|_)checkpoint(?:_name)?$", re.IGNORECASE)
# settings so clearly about one model that an unfamiliar name is still reported
CLEAR_KEY = re.compile(r"(?:^|_)(?:model|model_id)$|^model_name$", re.IGNORECASE)
# one token with a model signal: a name:tag (mistral-nemo:latest) or a digit with a separator (all-MiniLM-L6-v2,
# llama3.1). Words without either (default, studio-default, openhermes) are as likely to be labels, so no.
UNFAMILIAR = re.compile(r"[a-z][a-z0-9]*(?:\.[a-z0-9]+)*(?:[-_:][a-z0-9]+(?:\.[a-z0-9]+)*)*",
                        re.IGNORECASE)
GGUF_PATH = re.compile(r"[\w.-]+/[\w.-]+/[\w.-]+\.gguf", re.IGNORECASE)
# no real model name is this long; longer strings are not tried, which also keeps the patterns fast
MAX_NAME = 200
PLACEHOLDERS = ("my-", "your-", "test-", "fake-", "mock-", "dummy-", "example-", "custom-")
# model names inside REST URLs
API_URL = re.compile(r"generativelanguage[.]googleapis[.]com/v[0-9a-z]+/models/([a-z][a-z0-9.-]*[a-z0-9])")
# keys that hold a model only when the value is clearly a hosted model name
HOSTED_ONLY_KEYS = {"deployment_name", "azure_deployment", "fallbacks"}

FILE_SUFFIXES = (".json", ".jsonl", ".yaml", ".yml", ".txt", ".csv", ".tsv", ".py", ".sh", ".md",
                 ".pt", ".pth", ".bin", ".pkl", ".ckpt", ".safetensors", ".gguf", ".onnx",
                 ".parquet", ".pdf", ".png", ".jpg", ".zip", ".log")
NOT_ORGS = {"application", "text", "image", "audio", "video", "multipart", "path", "checkpoints",
            "checkpoint", "models", "model", "data", "datasets", "outputs", "output", "results",
            "weights", "ckpt", "logs", "tmp", "home", "workspace", "configs", "config", "src", "usr",
            "mock", "fake", "dummy"}

_HOSTED = [(provider, re.compile(pattern)) for provider, pattern in (
    ("openai", r"(?:chat)?gpt-[3-9](?:[\w.-]*\w)?|o[134](?:-(?:mini|pro|preview))?(?:-\d{4}-\d\d-\d\d)?"
               r"|text-embedding-(?:3-(?:small|large)|ada-002)|text-davinci-\d+|dall-e-\d|tts-1(?:-hd)?"
               r"|whisper-1|gpt-image-[\w.-]*\w|sora-\d(?:-pro)?"),
    ("anthropic", r"claude-(?:\d|opus|sonnet|haiku|instant|fable)(?:[\w.-]*\w)?"),
    ("google", r"gemini-(?:\d|pro|flash|embedding)(?:[\w.-]*\w)?|(?:imagen|veo)-\d(?:[\w.-]*\w)?"
               r"|text-embedding-00\d|embedding-001"),
    ("aws-bedrock", r"(?:(?:us|eu|apac|global)\.)?(?:amazon|anthropic|meta|mistral|cohere|ai21|stability|deepseek)"
                    r"\.[a-z][\w.-]*-[\w.-]*\w(?::\d+)?"),
    ("groq", r"llama-?\d(?:\.\d)?-\d+b-(?:\d{4,}|versatile|instant)|mixtral-8x7b-32768"),
    ("mistral", r"(?:open-)?(?:mistral|ministral|codestral|pixtral)-(?:tiny|small|medium|large|embed|latest|nemo)"
                r"(?:-[\w.]*\w)?"),
    ("cohere", r"command-(?:r|a|light|nightly)(?:-[\w.-]*\w)?|(?:embed|rerank)-(?:english|multilingual)-[\w.]*\w"),
    ("xai", r"grok-\d(?:[\w.-]*\w)?"),
    ("deepseek", r"deepseek-(?:chat|reasoner)"),
    ("ollama", r"(?:llama|qwen|phi|gemma|mistral|deepseek-r)[\d.]*:[\w.-]*\w"),
)]
# "provider/model" routing prefixes used by libraries such as LiteLLM
_ROUTES = {"anthropic": "anthropic", "gemini": "google", "vertex_ai": "google", "xai": "xai",
           "ollama": "ollama", "ollama_chat": "ollama", "groq": "groq", "azure": "azure",
           "bedrock": "aws-bedrock", "apigee": "apigee", "mistral": "mistral",
           "openrouter": "openrouter", "together_ai": "together"}


@cache
def _hygiene() -> tuple[frozenset, tuple]:
    data = json.loads(resources.files(__package__).joinpath("non_models.json").read_text(encoding="utf-8"))
    return frozenset(data["encodings"]), tuple(re.compile(p, re.IGNORECASE) for p in data["family_names"])


def is_non_model(value: str) -> bool:
    """A tokenizer encoding such as o200k_base: it looks like a model name but is not one."""
    return value.strip().lower() in _hygiene()[0]


def is_family(value: str) -> bool:
    """A family stem such as gemini-3, which names no model."""
    return any(p.fullmatch(value.strip()) for p in _hygiene()[1])


# LangChain writes provider:model, e.g. openai:gpt-4.1
COLON_PROVIDERS = {"openai", "anthropic", "google_genai", "google_vertexai", "azure_openai", "bedrock",
                   "bedrock_converse", "groq", "mistralai", "cohere", "fireworks", "together", "xai", "deepseek",
                   "perplexity", "nvidia", "ibm", "huggingface"}


def strong(value: str) -> tuple[str, str] | None:
    """(provider, model id) when a string is clearly a hosted model name wherever it appears.

    Only a provider's own naming pattern, or a name the providers' official lists carry, counts; never an
    organisation/name. A family stem, a file name, a tokenizer encoding or a name with an underscore (a run
    or file label) does not.
    """
    value = value.strip()
    if (len(value) > MAX_NAME or is_non_model(value) or is_family(value)
            or value.lower().endswith(FILE_SUFFIXES)):
        return None
    result = classify(value) or (known.match(value) if known.level(value) == "official" else None)
    if (result and result[0] not in ("hf-style", "api-catalog", "unknown")
            and "-" in result[1] and "_" not in result[1] and not is_family(result[1])):
        return result
    return None


def hosted_provider(value: str) -> str | None:
    if len(value) > MAX_NAME or value.lower().endswith(FILE_SUFFIXES):  # "gpt-4-prompt.txt" is a file
        return None
    return next((provider for provider, pattern in _HOSTED if pattern.fullmatch(value)), None)


def is_repo_id(value: str) -> bool:
    if not REPO_ID.fullmatch(value):
        return False
    org, name = value.split("/")
    # a folder such as "gpt-5/results" is an output path: the first part is a model, not an organisation,
    # and the second is a folder name
    return (org.lower() not in NOT_ORGS and name.lower() not in NOT_ORGS and hosted_provider(org) is None
            and not name.lower().endswith(FILE_SUFFIXES)
            and "path/to" not in value.lower())


TOKENIZER_KEY = re.compile(r"(?:^|_)tokenizer(?:_|$)", re.IGNORECASE)


def is_tokenizer_key(name: str) -> bool:
    """A setting that names a tokenizer. A hosted model there is a name for counting tokens, not a request."""
    return bool(TOKENIZER_KEY.search(name.lstrip("-").replace("-", "_")))


def is_checkpoint_key(name: str) -> bool:
    return bool(CHECKPOINT_KEY.search(name.lstrip("-").replace("-", "_")))


def is_model_key(name: str) -> bool:
    return bool(MODEL_KEY.search(name.lstrip("-").replace("-", "_")))


def unfamiliar(value: str) -> tuple[str, str] | None:
    """A name no pattern knows, used where the code clearly means a model."""
    value = value.strip()
    if len(value) > MAX_NAME or is_non_model(value):
        return None
    if value.startswith("models/"):  # the form Google's API uses
        rest = value.removeprefix("models/")
        if re.fullmatch(r"[a-z][a-z0-9.-]*-[a-z0-9.-]*[a-z0-9]", rest):
            return "google", rest
        return None
    if GGUF_PATH.fullmatch(value):  # LM Studio names a model by org/repo/file.gguf
        return "unknown", value
    tagged = re.fullmatch(r"[^:]+:(?:latest|[\w.-]*\d[\w.-]*)", value)  # name:tag, the way Ollama writes it
    signal = tagged or (re.search(r"[-_.]", value) and re.search(r"[0-9]", value))
    if (signal and UNFAMILIAR.fullmatch(value) and not value.lower().startswith(PLACEHOLDERS)
            and not value.lower().endswith(FILE_SUFFIXES)):
        return "unknown", value
    return None


PLAIN_NAME = re.compile(r"[a-z][a-z0-9]*(?:[-.][a-z0-9]+)+")


# words that mark a pretrained checkpoint name such as bert-base-uncased
SIZE_WORD = re.compile(r"(?:^|[-.])(?:base|large|small|tiny|medium|mini|xl|uncased|cased|distil\w*)(?:[-.]|$)")


def plain_name(value: str, strict: bool = False) -> tuple[str, str] | None:
    """A lowercase hyphenated name such as solar-mini, accepted only where the code passes it to a call that
    asks a model (a function named ...complete... or ...embed...). `strict` (a checkpoint setting, which also
    holds labels such as "single-best") needs a digit or a size word as well."""
    value = value.strip()
    if strict and not (re.search(r"\d", value) or SIZE_WORD.search(value)):
        return None
    if (len(value) > MAX_NAME or len(value) < 5 or is_non_model(value) or is_family(value)
            or not PLAIN_NAME.fullmatch(value) or value.startswith(PLACEHOLDERS)
            or value.endswith(FILE_SUFFIXES)):
        return None
    return "unknown", value


def classify(value: str, loader: bool = False) -> tuple[str, str] | None:
    """Return (provider, model id) for a string used as a model, or None.

    `loader` means the string is the argument of a model loader, so a bare name is accepted.
    """
    value = value.strip()
    if len(value) > MAX_NAME:
        return None
    if is_non_model(value):
        return None
    plain = value.removeprefix("models/") if value.startswith("models/gemini") else value
    provider = hosted_provider(plain)
    if provider:
        return provider, plain
    head, colon, tail = value.partition(":")
    if colon and head.lower() in COLON_PROVIDERS and tail and tail != value:
        inner = classify(tail)  # openai:gpt-4.1 names gpt-4.1, not fileid1 or other text
        if inner and inner[0] != "unknown":
            return inner
    prefix, slash, rest = value.partition("/")
    if slash and rest and "/" not in rest:
        if prefix in _ROUTES and re.fullmatch(r"[\w.:-]*\w", rest):
            return _ROUTES[prefix], rest
        # openai/gpt-oss-* and openai/whisper-large-* are open weights, not the hosted API
        if prefix == "openai" and hosted_provider(rest) == "openai" and not rest.startswith("gpt-oss"):
            return "openai", rest
        # google/gemini-* is the Gemini API (Gemini is not on Hugging Face); google/gemma-* is a Hugging Face model
        if prefix == "google" and hosted_provider(rest) == "google":
            return "google", rest
    # a route in front of an organisation/name, e.g. groq/openai/gpt-oss-120b
    if prefix in _ROUTES and is_repo_id(rest):
        return _ROUTES[prefix], rest
    if is_repo_id(value):
        return ("api-catalog" if prefix == "meta" else "hf-style"), value
    if (loader and BARE_ID.fullmatch(value) and "." not in value[-6:]
            and value.lower() not in NOT_ORGS):
        return "hf-style", value
    return None
