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
    "unsafe-load": (
        "this call can run code hidden in the file it loads (pickle), so a tampered file takes over the program",
        "pass weights_only=True to torch.load (drop allow_pickle=True for numpy), or use safetensors"),
    "unverified-download": (
        "model weights are downloaded and the script never checks a hash, so a changed or swapped file is used as is",
        "check a SHA-256 of the file after the download (or pin the source to a fixed revision)"),
    "noncommercial-license": (
        "the declared license restricts commercial use",
        "read the license, then get permission or choose another model if your use is commercial"),
    "custom-license": (
        "the model has its own license terms, which this tool does not read",
        "read the linked terms before use; they may limit commercial or other use"),
    "no-license": (
        "the author declares no license on Hugging Face, so your right to use the model is unclear",
        "check the model page and its files for terms, or ask the author"),
}

# weight formats built on Python pickle
PICKLE_SUFFIXES = (".pt", ".pth", ".ckpt", ".bin", ".nemo")


def order(finding):
    """Sort key: most severe first, then by rule and place."""
    e = finding.evidence
    return (-SEVERITIES.index(finding.severity), finding.rule, e.file, e.cell or 0, e.line, finding.model or "")
