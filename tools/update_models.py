"""Rebuilds the names in src/aimanifest/data/models.json, the list of known model names. The deprecation
fields of the same file are left as they are (see update_retirements.py).

Usage: python tools/update_models.py              download the sources now
       python tools/update_models.py DIR DATE     read the files from DIR, saved on DATE (YYYY-MM-DD)

Two levels, and the official one wins:
  official   the provider's own SDK or documentation
  community  models.dev and LiteLLM, both MIT licensed and not confirmed by the providers, and the list of
             models Ollama publishes at ollama.com/library (local models, provider "ollama")

Only names and the company that makes the model are kept. Review the difference before committing. A rebuild
that drops more than 5% of the models writes nothing unless --allow-shrink is given.
"""
import datetime
import json
import pathlib
import re
import sys
import modeldata
from fetch_page import fetch_page

RAW = "https://raw.githubusercontent.com/"
OPENAI = RAW + "openai/openai-python/main/src/openai/types/"
SOURCES = {  # file name -> address
    "openai_sdk_chat.py": OPENAI + "shared/chat_model.py",
    "openai_sdk_all.py": OPENAI + "shared/all_models.py",
    "openai_sdk_embed.py": OPENAI + "embedding_model.py",
    "anthropic_sdk.py": RAW + "anthropics/anthropic-sdk-python/main/src/anthropic/types/model.py",
    "google_docs.md": "https://ai.google.dev/gemini-api/docs/models.md.txt",
    "voyage_emb.md": "https://docs.voyageai.com/docs/embeddings.md",
    "modelsdev.json": "https://models.dev/api.json",
    "litellm.json": RAW + "BerriAI/litellm/main/model_prices_and_context_window.json",
    "ollama_library.html": "https://ollama.com/library",
}
# file -> (provider, pattern for a name, fewest names expected)
OFFICIAL = {
    "openai_sdk_chat.py": ("openai", r'^\s*"([a-z0-9][a-z0-9.:-]+)",', 50),
    "openai_sdk_all.py": ("openai", r'^\s*"([a-z0-9][a-z0-9.:-]+)",', 10),
    "openai_sdk_embed.py": ("openai", r'"(text-embedding-[a-z0-9-]+)"', 2),
    "anthropic_sdk.py": ("anthropic", r'^\s*"(claude-[a-z0-9.-]+)",', 8),
    "google_docs.md": ("google", r"`((?:gemini|gemma|imagen|veo|lyria|genie|deep-research)-[a-z0-9.-]*[a-z0-9])`", 20),
    "voyage_emb.md": ("voyage", r"^\|\s*`(voyage-[a-z0-9.-]*[a-z0-9])`", 12),
}
# companies that make models, under the names the community lists use
MAKERS = {"openai": "openai", "anthropic": "anthropic", "google": "google", "gemini": "google",
          "mistral": "mistral", "cohere": "cohere", "cohere_chat": "cohere", "xai": "xai",
          "deepseek": "deepseek", "voyage": "voyage", "upstage": "upstage", "zhipuai": "zhipu",
          "moonshotai": "moonshot", "perplexity": "perplexity", "jina": "jina", "jina_ai": "jina"}
# a name needs a separator, so that words such as "auto" or "default" are never treated as models
NAME = re.compile(r"(?=.{5,120}$)@?[A-Za-z0-9][\w.@-]*(?:[-/:][\w.@-]+)+")
NOT_MODELS = {"text-to-speech", "speech-to-text", "text-embedding", "computer-use", "deep-research",
              "text-moderation", "image-generation", "gemini-api", "open-source"}


def usable(name: str) -> bool:
    return bool(NAME.fullmatch(name)) and name.lower() not in NOT_MODELS


OLLAMA_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{1,60}")


def ollama(pages: dict) -> dict:
    """Names from Ollama's library page: each model is a link to /library/<name>. A plain word such as
    "mistral" or "phi3" is a model there, so these names need no separator; the scanner only trusts them
    where the code clearly names a model."""
    names = {n.lower() for n in re.findall(r'href="/library/([^"/?#]+)"', pages["ollama_library.html"])}
    names = {n for n in names if OLLAMA_NAME.fullmatch(n)}
    if len(names) < 150:
        sys.exit(f"ollama_library.html: only {len(names)} names found; the layout may have changed")
    return {name: "ollama" for name in names}


def official(pages: dict) -> dict:
    found = {}
    for file, (provider, pattern, fewest) in OFFICIAL.items():
        names = {n for n in re.findall(pattern, pages[file], re.M) if usable(n)}
        names = {n for n in names if not n.endswith("-models")}  # page anchors
        if len(names) < fewest:
            sys.exit(f"{file}: only {len(names)} names found; the layout may have changed")
        for name in names:
            found[name.lower()] = provider
    return found


def community(pages: dict) -> dict:
    listed = {}  # name -> companies that make it, according to who lists it

    def add(name, lister):
        if usable(name):
            makers = listed.setdefault(name.lower(), set())
            if lister in MAKERS:
                makers.add(MAKERS[lister])

    dev = json.loads(pages["modelsdev.json"])
    for provider, details in dev.items():
        models = details.get("models") if isinstance(details, dict) else None
        for name in models if isinstance(models, dict) else ():
            add(name, provider)
    lite = json.loads(pages["litellm.json"])
    for key, details in lite.items():
        if key == "sample_spec" or not isinstance(details, dict):
            continue
        provider = details.get("litellm_provider") or ""
        first, slash, rest = key.partition("/")
        # LiteLLM writes many names as route/name; keep the name itself
        if slash and (first == provider or provider.startswith(first)):
            add(rest, provider)
        else:
            add(key, provider)
    if len(listed) < 3000:
        sys.exit(f"community: only {len(listed)} names found; the layout may have changed")
    found = {}
    for name, makers in listed.items():
        if name.startswith("@cf/"):
            found[name] = "cloudflare"
        else:  # never guess when nobody, or more than one company, claims it
            found[name] = next(iter(makers)) if len(makers) == 1 else "unknown"
    return found


def main():
    if len(sys.argv) == 3:
        folder, checked = pathlib.Path(sys.argv[1]), sys.argv[2]
        pages = {name: (folder / name).read_text(encoding="utf-8") for name in SOURCES}
    else:
        checked = datetime.date.today().isoformat()
        pages = {}
        for name, url in SOURCES.items():
            pages[name] = fetch_page(url, 90)
    first = official(pages)
    second = {name: provider for name, provider in community(pages).items() if name not in first}
    local = {name: provider for name, provider in ollama(pages).items() if name not in first and name not in second}
    second.update(local)  # a name another list already knows keeps its entry
    print(f"official: {len(first)} names, community: {len(second)} more (Ollama: {len(local)})")
    previous = modeldata.load()
    names = {name: ("official", provider) for name, provider in first.items()}
    names.update({name: ("community", provider) for name, provider in second.items()})
    document = modeldata.combine(names, modeldata.lifecycle_of(previous),
                                 {**previous["sources"], "names": list(SOURCES.values())},
                                 {**previous["checked"], "names": checked})
    modeldata.save(document, previous, allow_shrink="--allow-shrink" in sys.argv)


if __name__ == "__main__":
    main()
