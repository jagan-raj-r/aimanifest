"""Reads a notebook without loading its saved output.

Notebook files are often large because of images and audio saved in cell outputs. The file is read
in pieces and the value of every "outputs" and "attachments" key is dropped as it streams past, so
the size limit applies to what remains: the code and text.
"""
import io
import json
import re
from pathlib import Path

DROP = {'"outputs"', '"attachments"'}
MAX_KEPT = 5 * 1024 * 1024    # characters left after dropping outputs
MAX_FILE = 500 * 1024 * 1024  # a safety stop for absurd files
CHUNK = 64 * 1024
STRUCTURE = re.compile(r'["\[\]{}]')
IN_STRING = re.compile(r'["\\]')


class _Stream:
    def __init__(self, handle):
        self.handle, self.buffer, self.position = handle, "", 0

    def fill(self) -> bool:
        more = self.handle.read(CHUNK)
        self.buffer = self.buffer[self.position:] + more
        self.position = 0
        return bool(more)

    def until(self, pattern, sink):
        """Pass text to sink up to the next match, then consume and return the matched character."""
        while True:
            match = pattern.search(self.buffer, self.position)
            if match:
                sink(self.buffer[self.position:match.start()])
                self.position = match.end()
                return match[0]
            sink(self.buffer[self.position:])
            self.position = len(self.buffer)
            if not self.fill():
                return ""

    def take(self) -> str:
        if self.position >= len(self.buffer) and not self.fill():
            return ""
        self.position += 1
        return self.buffer[self.position - 1]

    def peek_token(self, sink) -> str:
        """Pass whitespace to sink and return the next character without consuming it."""
        while True:
            char = self.take()
            if not char:
                return ""
            if not char.isspace():
                self.position -= 1
                return char
            sink(char)

    def string(self, sink):
        """Consume the rest of a string, after its opening quote."""
        while True:
            found = self.until(IN_STRING, sink)
            if not found:
                raise ValueError("unterminated string")
            if found == '"':
                sink('"')
                return
            sink("\\" + self.take())

    def skip_container(self):
        """Consume a whole array or object without keeping it."""
        depth, nothing = 0, lambda text: None
        while True:
            found = self.until(STRUCTURE, nothing)
            if not found:
                raise ValueError("unterminated value")
            if found == '"':
                self.string(nothing)
                continue
            depth += 1 if found in "[{" else -1
            if depth == 0:
                return


def strip_outputs(handle) -> str:
    stream = _Stream(handle)
    kept, size = io.StringIO(), 0

    def keep(text):
        nonlocal size
        size += len(text)
        if size > MAX_KEPT:
            raise ValueError("code and text larger than 5 MB")
        kept.write(text)

    while True:
        found = stream.until(STRUCTURE, keep)
        if not found:
            return kept.getvalue()
        if found != '"':
            keep(found)
            continue
        parts, length = ['"'], 1

        def part(text):
            nonlocal length
            parts.append(text)
            length += len(text)
            if length > MAX_KEPT:  # stop while reading, not after the whole string is in memory
                raise ValueError("code and text larger than 5 MB")

        stream.string(part)
        text = "".join(parts)
        keep(text)
        if text in DROP and stream.peek_token(keep) == ":":
            keep(stream.take())
            opening = stream.peek_token(keep)
            if opening in ("[", "{"):
                stream.skip_container()
                keep("[]" if opening == "[" else "{}")


def read_notebook(path: Path) -> str:
    """Return the notebook's JSON text with outputs removed."""
    if path.stat().st_size > MAX_FILE:
        raise ValueError("file larger than 500 MB")
    with path.open(encoding="utf-8-sig", errors="replace") as handle:
        text = strip_outputs(handle)
    json.loads(text)  # fail here, with a clear error, if the file is not valid
    return text
