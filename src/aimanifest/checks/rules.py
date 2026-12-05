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
    "retired-model": (
        "the provider has shut this model down, so requests to it fail",
        "move to the suggested replacement or another current model, and test it"),
    "deprecated-model": (
        "the provider has announced that this model is going away",
        "plan the move to a replacement before the date"),
    "redirected-model": (
        "the provider answers requests for this name with a different model",
        "name the model you want, and test its output"),
    "floating-model": (
        "a '-latest' name can point to a new model without any change in your code",
        "use a dated or numbered model name"),
    "pickle-weights": (
        "pickle-based weight files can run code when loaded",
        "use safetensors where possible, and load only files from a source you trust"),
}

# weight formats built on Python pickle
PICKLE_SUFFIXES = (".pt", ".pth", ".ckpt", ".bin", ".nemo")
