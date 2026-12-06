from typing import List, Optional, Tuple

from .model import Cue, Finding, all_digits, shown
from .timestamps import read_timing

Line = Tuple[int, str]


def blocks_of(lines: List[str], first: int = 0) -> List[List[Line]]:
    """Runs of non-blank lines, each line with its 1-based number."""
    blocks: List[List[Line]] = []
    current: List[Line] = []
    for number, text in enumerate(lines[first:], first + 1):
        if text.strip() == "":
            if current:
                blocks.append(current)
            current = []
        else:
            current.append((number, text))
    if current:
        blocks.append(current)
    return blocks


def timing_positions(block: List[Line]) -> List[int]:
    return [i for i, (_, text) in enumerate(block) if "-->" in text]


def _looks_like_timestamp(token: str) -> bool:
    if not token:
        return False
    sep = "," if "," in token else ("." if "." in token else None)
    if sep is not None:
        if token.count(sep) != 1 or ("," in token and "." in token):
            return False
        head, frac = token.split(sep, 1)
        if not all_digits(frac):
            return False
    else:
        head = token
    parts = head.split(":")
    if not all(all_digits(p) for p in parts):
        return False
    return len(parts) == 3 or (len(parts) == 2 and sep is not None)


def _timing_sides(text: str) -> Optional[Tuple[str, str]]:
    if "-->" not in text:
        return None
    left, _, right = text.partition("-->")
    pieces = right.split(None, 1)
    return left.strip(), (pieces[0] if pieces else "")


def is_srt_timing_line(text: str) -> bool:
    sides = _timing_sides(text)
    return sides is not None and (_looks_like_timestamp(sides[0]) or _looks_like_timestamp(sides[1]))


def srt_timing_positions(block: List[Line]) -> List[int]:
    return [i for i, (_, text) in enumerate(block) if is_srt_timing_line(text)]


def segments(block: List[Line], file: int, found: List[Finding]) -> List[List[Line]]:
    """Split a block that holds several captions because a blank line is missing."""
    timing = srt_timing_positions(block)
    starts = [0]
    for k in range(1, len(timing)):
        t = timing[k]
        found.append(Finding(file, block[t][0], "srt-framing", "error", "the text contains another timing line; a blank line is missing before this caption"))
        starts.append(t - 1 if t - 1 > timing[k - 1] and all_digits(block[t - 1][1].strip()) else t)
    return [block[a:b] for a, b in zip(starts, starts[1:] + [len(block)])]


def add_cue(seg: List[Line], file: int, cues: List[Cue], found: List[Finding]) -> None:
    timing = srt_timing_positions(seg)
    if not timing:
        found.append(Finding(file, seg[0][0], "srt-framing", "error", "no timing line (HH:MM:SS,mmm --> HH:MM:SS,mmm) in this block"))
        return
    t = timing[0]
    number, text = seg[t]
    counter: Optional[str] = None
    if t == 0:
        found.append(Finding(file, number, "srt-framing", "error", "the caption has no counter line"))
    else:
        counter = seg[0][1].strip()
        if not all_digits(counter):
            found.append(Finding(file, seg[0][0], "srt-framing", "error", "the counter %s is not a number" % shown(counter)))
            counter = None
        if t > 1:
            found.append(Finding(file, seg[1][0], "srt-framing", "error", "unexpected text between the counter and the timing line"))
    left, _, right = text.partition("-->")
    pieces = right.split(None, 1)
    start, end = read_timing(left.strip(), pieces[0] if pieces else "", "srt", file, number, found)
    if len(pieces) > 1:
        found.append(Finding(file, number, "srt-framing", "warning", "text after the end timestamp (FFmpeg reads it as an extension)"))
    body = [x for _, x in seg[t + 1:]]
    if not body:
        found.append(Finding(file, number, "srt-framing", "warning", "the caption has no text"))
    expected = len(cues) + 1
    if counter is not None and (counter.lstrip("0") or "0") != str(expected):
        found.append(Finding(file, seg[0][0], "srt-framing", "warning", "the counter is %s, expected %d" % (shown(counter), expected)))
    cues.append(Cue(expected, number, start, end, body))


def parse_srt(lines: List[str], file: int) -> Tuple[List[Cue], List[Finding]]:
    cues: List[Cue] = []
    found: List[Finding] = []
    for block in blocks_of(lines):
        for seg in segments(block, file, found):
            add_cue(seg, file, cues, found)
    return cues, found
