"""Rebuilds src/aimanifest/core/known_models.json, the list of known model names.

Usage: python tools/update_models.py              download the sources now
       python tools/update_models.py DIR DATE     read the files from DIR, saved on DATE (YYYY-MM-DD)

Two levels, and the official one wins:
  official   the provider's own SDK or documentation
  community  models.dev and LiteLLM, both MIT licensed and not confirmed by the providers

Only names and the company that makes the model are kept. Review the difference before committing.
"""
import datetime
import json
import pathlib
import re
import sys
import urllib.request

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
OUTPUT = pathlib.Path(__file__).parent.parent / "src" / "aimanifest" / "core" / "known_models.json"


def usable(name: str) -> bool:
    return bool(NAME.fullmatch(name)) and name.lower() not in NOT_MODELS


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
        for name in details.get("models", {}):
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
            request = urllib.request.Request(url, headers={"User-Agent": "aimanifest-updater"})
            with urllib.request.urlopen(request, timeout=90) as response:
                pages[name] = response.read().decode("utf-8")
    first = official(pages)
    second = {name: provider for name, provider in community(pages).items() if name not in first}
    document = {"checked": checked, "sources": list(SOURCES.values()),
                "official": dict(sorted(first.items())), "community": dict(sorted(second.items()))}
    OUTPUT.write_text(json.dumps(document, separators=(",", ":")).replace('","', '",\n"') + "\n",
                      encoding="utf-8", newline="\n")
    print(f"official: {len(first)} names, community: {len(second)} more")
    print(f"Wrote {OUTPUT} ({OUTPUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
