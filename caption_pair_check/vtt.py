from typing import List, Tuple

from .model import Cue, Finding, shown
from .srt import Line, blocks_of, timing_positions
from .timestamps import read_timing

BLANKS = " " + chr(9)


def is_word(text: str, word: str) -> bool:
    return text == word or (text.startswith(word) and text[len(word)] in BLANKS)


def is_marker(text: str, word: str) -> bool:
    return text.startswith(word) and text[len(word):].strip(BLANKS) == ""


def add_cue(seg: List[Line], file: int, cues: List[Cue], found: List[Finding]) -> None:
    t = timing_positions(seg)[0]
    if t > 1:
        found.append(Finding(file, seg[1][0], "vtt-framing", "error", "unexpected text before the timing line"))
    number, text = seg[t]
    at = text.find("-->")
    if at == 0 or text[at - 1] not in BLANKS or text[at + 3:at + 4] not in tuple(BLANKS):
        found.append(Finding(file, number, "vtt-framing", "error", "the arrow --> needs a space or tab on each side"))
    left, _, right = text.partition("-->")
    pieces = right.split(None, 1)
    start, end = read_timing(left.strip(), pieces[0] if pieces else "", "vtt", file, number, found)
    cues.append(Cue(len(cues) + 1, number, start, end, [x for _, x in seg[t + 1:]]))


def parse_vtt(lines: List[str], file: int) -> Tuple[List[Cue], List[Finding]]:
    cues: List[Cue] = []
    found: List[Finding] = []
    first = 0
    if is_word(lines[0], "WEBVTT"):
        first = 1
        while first < len(lines) and lines[first].strip() != "":
            if "-->" in lines[first]:
                found.append(Finding(file, first + 1, "vtt-framing", "error", "the WEBVTT header is not followed by a blank line"))
                break
            first += 1
    else:
        found.append(Finding(file, 1, "vtt-framing", "error", "the file does not start with WEBVTT (found %s)" % shown(lines[0])))
    seen_cue = False
    for block in blocks_of(lines, first):
        head = block[0][1]
        if is_word(head, "NOTE") or is_marker(head, "STYLE") or is_marker(head, "REGION"):
            name = "NOTE" if is_word(head, "NOTE") else ("STYLE" if is_marker(head, "STYLE") else "REGION")
            if name != "NOTE" and seen_cue:
                found.append(Finding(file, block[0][0], "vtt-framing", "error", "%s block after the first cue" % name))
            for number, text in block:
                if "-->" in text:
                    found.append(Finding(file, number, "vtt-framing", "error", "%s block contains -->" % name))
            continue
        timing = timing_positions(block)
        if not timing:
            found.append(Finding(file, block[0][0], "vtt-framing", "error", "this block is not a cue, NOTE, STYLE or REGION: it has no timing line"))
            continue
        seen_cue = True
        starts = [0] + timing[1:]
        for k in range(1, len(timing)):
            found.append(Finding(file, block[timing[k]][0], "vtt-framing", "error", "the cue payload contains -->; a blank line is missing before this cue"))
        for a, b in zip(starts, starts[1:] + [len(block)]):
            add_cue(block[a:b], file, cues, found)
    return cues, found
