from typing import List, NamedTuple, Optional, Tuple

MAX_FILE_BYTES = 1000000
MAX_CELLS = 4000000
BOM = chr(0xFEFF)
CHECKS = ("srt-framing", "vtt-framing", "timing", "pair-agreement")
DIGITS = "0123456789"


class InputError(Exception):
    """The run exits 2 with one stderr line."""


class Finding(NamedTuple):
    file: int
    line: int
    check: str
    severity: str
    message: str


class Cue:
    def __init__(self, number: int, line: int, start: Optional[int], end: Optional[int], text: List[str]) -> None:
        self.number = number
        self.line = line
        self.start = start
        self.end = end
        self.text = text


def shown(text: str) -> str:
    """Text for a message: one line, at most 30 characters."""
    one = " ".join(text.split())
    return one if len(one) <= 30 else one[:27] + "..."


def all_digits(text: str) -> bool:
    return text != "" and all(c in DIGITS for c in text)


def normalize_breaks(text: str) -> str:
    return text.replace(chr(13) + chr(10), chr(10)).replace(chr(13), chr(10))


def split_lines(text: str) -> Tuple[List[str], bool]:
    """Lines of the text (CRLF, LF and CR all end a line) and whether the last line ended with a terminator."""
    lines = normalize_breaks(text).split(chr(10))
    ended = lines[-1] == ""
    if ended:
        lines.pop()
    return lines, ended


def clock(ms: int) -> str:
    return "%02d:%02d:%02d.%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
