"""Picks repositories for an unseen test by a fixed rule, so that the choice is not made by looking at them.

Usage: python pick_repos.py <folder of repositories already used> <output.json> [seed]

Rule: for each category, search GitHub (public, no login) with a fixed query, keep non-fork, non-archived
repositories of 300 to 6,000 stars, pushed recently and between 0.5 and 150 MB, drop the ones already used and
well-known frameworks, then choose at random (seeded) among the first 30 results. The 15 picks are split into
batch A (for tuning) and batch B (frozen until the end) with the same seed. Only names and counts are read here;
no repository code is opened or run.
"""
import json
import pathlib
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

COMMON = "stars:300..6000 pushed:>2026-09-01 fork:false archived:false"
CATEGORIES = [  # (name, how many, queries)
    ("agent app", 5, ["topic:ai-agents language:Python", "topic:llm-agent language:Python"]),
    ("typescript app", 3, ["topic:llm language:TypeScript", "topic:chatbot language:TypeScript"]),
    ("hugging face / vision / audio", 3, ["topic:huggingface language:Python", "topic:speech-recognition language:Python",
                                          "topic:object-detection language:Python"]),
    ("deploy", 2, ["topic:llm-serving language:Python", "topic:self-hosted topic:llm"]),
    ("notebooks", 2, ["topic:llm language:\"Jupyter Notebook\"", "topic:rag language:\"Jupyter Notebook\""]),
]
# frameworks and tools the project already knows or compares with
FRAMEWORKS = {"langchain", "llama_index", "crewai", "autogen", "dspy", "smolagents", "litellm", "transformers",
              "openai-python", "semantic-kernel", "haystack", "mem0", "lightrag", "nemo", "ollama", "vllm"}
MIN_KB, MAX_KB = 500, 150_000  # enough code to be a program, small enough to clone fast


def search(query: str) -> list:
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
        {"q": f"{query} {COMMON}", "sort": "stars", "order": "desc", "per_page": 30})
    request = urllib.request.Request(url, headers={"User-Agent": "aimanifest-benchmark",
                                                    "Accept": "application/vnd.github+json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)["items"]
        except urllib.error.HTTPError as error:
            if error.code != 403 or attempt == 2:
                raise
            time.sleep(65)  # the search limit is 10 requests a minute without a login


def main():
    used = {p.name.lower() for p in pathlib.Path(sys.argv[1]).iterdir()}
    used |= {name.split("__")[-1] for name in used}
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 2026
    rng = random.Random(seed)
    picks, taken = [], set()
    for category, count, queries in CATEGORIES:
        pool = {}
        for query in queries:
            for item in search(query):
                pool[item["full_name"]] = item
            time.sleep(8)  # stay under the search rate limit
        usable = [item for item in pool.values()
                  if MIN_KB <= item["size"] <= MAX_KB and item["name"].lower() not in FRAMEWORKS
                  and item["full_name"].replace("/", "__").lower() not in used
                  and item["name"].lower() not in used and item["full_name"] not in taken]
        usable.sort(key=lambda item: item["full_name"])  # same order whatever the search returned
        for item in rng.sample(usable, count):
            taken.add(item["full_name"])
            picks.append({"repo": item["full_name"], "category": category, "stars": item["stargazers_count"],
                          "size_kb": item["size"], "language": item["language"], "branch": item["default_branch"],
                          "url": item["html_url"]})
    order = list(range(len(picks)))
    rng.shuffle(order)
    for rank, index in enumerate(order):
        picks[index]["batch"] = "B" if rank < 8 else "A"
    pathlib.Path(sys.argv[2]).write_text(json.dumps({"seed": seed, "picked": picks}, indent=1), encoding="utf-8")
    for pick in picks:
        print(f"{pick['batch']}  {pick['repo']:45} {pick['category']:30} {pick['stars']:>5} stars {pick['size_kb']:>7} KB")


if __name__ == "__main__":
    main()
