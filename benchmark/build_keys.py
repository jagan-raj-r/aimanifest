"""Writes keys/*.json from the hand-made labels below and finds each label's locations.
Locations cover code only: comments, docstrings and markdown cells are skipped.
Usage: python build_keys.py <folder holding the cloned repos>"""
import ast, io, json, pathlib, re, subprocess, sys, tokenize, warnings

EXT = r"\.(py|ipynb|ya?ml|sh|json)$"
OUT = pathlib.Path(__file__).parent / "keys"

def m(i, *aliases, v01=True, note=""):
    names = list(aliases)
    if "/" in i and not i.startswith("."):
        short = i.split("/", 1)[1]  # a tool may report the name without the organisation
        if short not in names:
            names.append(short)
    return {"id": i, "aliases": names, "v01": v01, "note": note}

KEYS = {
 "ml-fastvlm": dict(repo="apple__ml-fastvlm", url="https://github.com/apple/ml-fastvlm", scope=["."],
  required=[m("facebook/opt-350m"), m("facebook/opt-125m")]
   + [m(f"llava-fastvithd_{s}_stage{n}", f"llava-fastvithd_{s}_stage{n}.zip", v01=False, note="downloaded by shell script")
      for s in ("0.5b", "1.5b", "7b") for n in (2, 3)]
   + [m(f"llava-fastvithd_{s}", f"llava-fastvithd_{s}.zip", v01=False, note="downloaded by shell script")
      for s in ("0.5b_stage3_llm.fp16", "1.5b_stage3_llm.int8", "7b_stage3_llm.int4")],
  optional=["./llava-v1.5-13b", "llava-v1.5-13b", "llava-v1.6-34b", "v1.6-34b", "vicuna-13b", "koala-13b",
            "fastvithd", "fastvit_t", "fastvit_s", "fastvit_m", "mobileclip_l", "base",
            "fastvithd.pt", "fastvithd.mlpackage", "mm_projector.bin", "non_lora_trainables.bin"]),
 "llama-cookbook": dict(repo="meta-llama__llama-cookbook", url="https://github.com/meta-llama/llama-cookbook",
  scope=["3p-integrations/groq", "src/llama_cookbook"],
  required=[m("llama3-8b-8192"), m("llama3-70b-8192"),
   m("sentence-transformers/all-MiniLM-L6-v2"), m("BAAI/bge-small-en-v1.5"),
   m("gpt-3.5-turbo"), m("gpt-4"), m("meta-llama/Llama-2-7b-chat-hf"), m("meta-llama/Llama-2-13b-chat-hf"),
   m("meta-llama/Llama-2-70b-chat-hf"), m("codellama/CodeLlama-34b-Instruct-hf"),
   m("mistralai/Mistral-7B-Instruct-v0.1"), m("HuggingFaceH4/zephyr-7b-beta"),
   m("meta-llama/Llama-Guard-3-8B"), m("Salesforce/safety-flan-t5-base")],
  optional=["/home/ubuntu/LG3-interim-hf-weights", "PATH/to/Model", "model.pt", "consolidated.*.pth"]),
 "semantic-kernel": dict(repo="microsoft__semantic-kernel", url="https://github.com/microsoft/semantic-kernel",
  scope=["python/samples/concepts/setup", "python/samples/concepts/memory",
         "python/semantic_kernel/connectors/ai/hugging_face", "python/semantic_kernel/connectors/ai/nvidia"],
  required=[m("gpt-4o"), m("text-embedding-3-small"), m("text-embedding-3-large"),
   m("amazon.titan-text-premier-v1:0"), m("amazon.titan-embed-text-v2:0"),
   m("HuggingFaceM4/tiny-random-LlamaForCausalLM"), m("sentence-transformers/all-MiniLM-L6-v2"),
   m("meta/llama-3.1-8b-instruct"), m("nvidia/nv-embedqa-e5-v5")],
  optional=["id", "phi4mm"]),
}

def python_code(src):
    """Source with comments and docstrings blanked, line numbers unchanged."""
    lines = src.split("\n")
    clean = "\n".join("" if x.lstrip().startswith(("%", "!")) else x for x in lines)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(clean)
        comments = [t for t in tokenize.generate_tokens(io.StringIO(clean).readline) if t.type == tokenize.COMMENT]
    except (SyntaxError, tokenize.TokenError):
        return ["" if x.lstrip().startswith("#") else x for x in lines]
    for t in comments:
        row, col = t.start
        lines[row - 1] = lines[row - 1][:col]
    for n in ast.walk(tree):
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            for i in range(n.lineno - 1, n.end_lineno):
                lines[i] = ""
    return lines

def code_lines(path):
    """Yield (location suffix, code text) for every line of code in a file."""
    src = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".ipynb":
        for c, cell in enumerate(json.loads(src)["cells"]):
            if cell["cell_type"] == "code":
                for n, line in enumerate(python_code("".join(cell["source"])), 1):
                    yield f"cell{c}:{n}", line
        return
    if path.suffix == ".py":
        lines = python_code(src)
    else:
        lines = ["" if x.lstrip().startswith("#") else x for x in src.split("\n")]
    for n, line in enumerate(lines, 1):
        yield str(n), line

def main(repos):
    for name, k in KEYS.items():
        root = repos / k["repo"]
        git = lambda *a: subprocess.check_output(["git", "-C", str(root), *a], text=True, encoding="utf-8")
        files = [f for f in git("ls-files", "--", *k["scope"]).splitlines() if re.search(EXT, f)]
        code = {f: list(code_lines(root / f)) for f in files}
        for e in k["required"]:
            pats = [re.compile(r"(?<![\w.-])" + re.escape(x) + r"(?![\w-]|\.\w)") for x in [e["id"], *e["aliases"]]]
            e["locations"] = [f"{f}:{at}" for f in files for at, line in code[f] if any(p.search(line) for p in pats)]
            if not e["locations"]:
                raise SystemExit(f"{name}: no location for {e['id']}")
        k["commit"] = git("rev-parse", "HEAD").strip()
        k["files_in_scope"] = len(files)
        OUT.mkdir(exist_ok=True)
        (OUT / f"{name}.json").write_text(json.dumps(k, indent=2) + "\n", encoding="utf-8")
        print(name, "files", len(files), "required", len(k["required"]), "of which v0.1",
              sum(e["v01"] for e in k["required"]), "locations", sum(len(e["locations"]) for e in k["required"]))

if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
