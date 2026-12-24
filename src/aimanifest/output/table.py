"""Tables for the terminal, drawn by hand: box lines or plain ASCII, wrapped cells, optional color.

draw() returns the lines of one table, or None when the table cannot fit the width. The caller then
drops a column, shortens the text, or falls back to a simple list.
"""
import os
import shutil
import sys
import textwrap
import unicodedata

BOX = dict(tl="┌", tm="┬", tr="┐", ml="├", mm="┼", mr="┤", bl="└", bm="┴", br="┘", h="─", v="│")
ASCII = dict(tl="+", tm="+", tr="+", ml="+", mm="+", mr="+", bl="+", bm="+", br="+", h="-", v="|")
CODES = {"bold": "1", "dim": "2", "red": "31", "yellow": "33"}
BOX_CHARACTERS = "".join(BOX.values())
NOT_A_TERMINAL = 400  # columns for a pipe or a file: wide enough that nothing is shortened in practice


def paint(text: str, style: str | None, color: bool) -> str:
    if not (color and style and text):
        return text
    return f"\x1b[{';'.join(CODES[s] for s in style.split('+'))}m{text}\x1b[0m"


def span(text: str) -> int:
    """Columns the text takes on screen: wide characters take two."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 0 if unicodedata.combining(c) else 1
               for c in text)


def _cut(text: str, width: int) -> list[str]:
    """Break a line into pieces of at most `width` columns, at spaces where that is possible."""
    if span(text) <= width:
        return [text]
    pieces = []
    for piece in textwrap.wrap(text, width, break_long_words=False, break_on_hyphens=False) or [text]:
        while span(piece) > width:  # one word longer than the column: cut it, at a path or line separator if any
            head = ""
            for char in piece:
                if span(head + char) > width:
                    break
                head += char
            head = head or piece[0]
            # a better place to cut: just after a "/" inside the width, or just before a ":" that ends it
            after_slash, before_colon = head.rfind("/") + 1, piece[:len(head) + 1].rfind(":")
            cut = max(c for c in (after_slash, before_colon, 0) if c > len(head) // 3 or c == 0)
            head = piece[:cut] if cut else head
            pieces.append(head)
            piece = piece[len(head):]
        pieces.append(piece)
    return pieces


def _lines(cell, width: int | None) -> list[str]:
    text = cell[0] if isinstance(cell, tuple) else cell
    out = []
    for line in text.split("\n"):
        out += [line] if width is None else _cut(line, width)
    return out


def draw(headers: list[str], rows: list[list], *, width: int, boxes: bool, color: bool,
         floors: list[int | None], last: tuple[int, ...] = ()) -> list[str] | None:
    """One table. A cell is a string, or (string, style) with the style one of bold, dim, red, yellow.

    floors[i] is the narrowest the column may be squeezed to by wrapping its text, or None when the column
    must keep the width of its longest line. Columns listed in `last` are only squeezed when nothing else can
    give. A row is dimmed as a whole when its first cell has the style "dim".
    """
    count = len(headers)
    natural = [max(span(line) for cell in [headers[i]] + [row[i] for row in rows] for line in _lines(cell, None))
               for i in range(count)]
    widths = list(natural)
    spare = sum(natural) + 3 * count + 1 - width
    while spare > 0:
        squeezable = [i for i in range(count) if floors[i] is not None and widths[i] > floors[i]]
        if not squeezable:
            return None
        widest = max([i for i in squeezable if i not in last] or squeezable, key=lambda i: widths[i])
        step = min(spare, widths[widest] - floors[widest])
        widths[widest] -= step
        spare -= step
    chars = BOX if boxes else ASCII

    def rule(left, middle, right):
        return left + middle.join(chars["h"] * (w + 2) for w in widths) + right

    def block(cells, header=False):
        columns = [_lines(cell, widths[i]) for i, cell in enumerate(cells)]
        out = []
        for n in range(max(len(c) for c in columns)):
            parts = []
            for i, cell in enumerate(cells):
                text = columns[i][n] if n < len(columns[i]) else ""
                style = "bold" if header else (cell[1] if isinstance(cell, tuple) else None)
                if not header and isinstance(cells[0], tuple) and cells[0][1] == "dim" and style is None:
                    style = "dim"
                parts.append(paint(text, style, color) + " " * (widths[i] - span(text)))
            out.append(f"{chars['v']} " + f" {chars['v']} ".join(parts) + f" {chars['v']}")
        return out

    lines = [rule(chars["tl"], chars["tm"], chars["tr"])]
    lines += block(headers, header=True)
    lines.append(rule(chars["ml"], chars["mm"], chars["mr"]))
    for row in rows:
        lines += block(row)
    lines.append(rule(chars["bl"], chars["bm"], chars["br"]))
    return lines


def _ansi() -> bool:
    """True when the terminal understands color codes; on Windows this asks the console to."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetStdHandle.restype = ctypes.c_void_p  # a handle is pointer-sized
        kernel.GetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        kernel.SetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        handle, mode = kernel.GetStdHandle(-11), ctypes.c_uint32()
        return bool(kernel.GetConsoleMode(handle, ctypes.byref(mode))
                    and kernel.SetConsoleMode(handle, mode.value | 4))  # virtual terminal processing
    except (AttributeError, OSError, ValueError):
        return False


def screen(stream) -> tuple[int, bool, bool]:
    """(width, box lines, color) for a report written to this stream.

    Anything that is not a terminal (a pipe, a file, a CI log) gets plain ASCII tables without color, and is
    not narrowed: a saved report keeps every folder name and model name on one line. Color also follows the
    NO_COLOR convention.
    """
    if not (hasattr(stream, "isatty") and stream.isatty()):
        return NOT_A_TERMINAL, False, False
    width = shutil.get_terminal_size((100, 24)).columns
    try:
        BOX_CHARACTERS.encode(getattr(stream, "encoding", None) or "ascii")
        boxes = True
    except (UnicodeEncodeError, LookupError):
        boxes = False
    color = "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb" and _ansi()
    return width, boxes, color
