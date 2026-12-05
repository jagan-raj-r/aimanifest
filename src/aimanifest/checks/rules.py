"""What each risk rule means and how to fix it."""

SEVERITIES = ("medium", "high")  # lowest first

# rule id -> (explanation, suggested fix)
RULES = {
    "remote-code": (
        "trust_remote_code runs code from the model's repository on your machine",
        "remove it if the model works without it; otherwise review that code and pin revision=<commit SHA>"),
    "unpinned-model": (
        "the model has no fixed version, so a later run can download different files",
        "pass revision=<full commit SHA>"),
    "pickle-weights": (
        "pickle-based weight files can run code when loaded",
        "use safetensors where possible, and load only files from a source you trust"),
}

# weight formats built on Python pickle
PICKLE_SUFFIXES = (".pt", ".pth", ".ckpt", ".bin", ".nemo")
