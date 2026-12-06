from typing import Dict, List, Optional, Tuple

from .model import MAX_CELLS, Cue, Finding, InputError, clock, shown

TAGS = ("i", "b", "u", "font", "v", "c", "lang", "ruby", "rt", "rp")
MAX_TAG_LEN = max(len(t) for t in TAGS)
STAMP_CHARS = frozenset("0123456789:.")
ENTITIES = {"amp": "&", "lt": "<", "gt": ">", "nbsp": " "}
MAX_ENTITY_LEN = max(len(k) for k in ENTITIES)


def _is_tag_span(text: str, start: int, end: int) -> bool:
    if start >= end or text[start].isspace():
        return False
    p = start + 1 if text[start] == "/" else start
    while p < end and text[p].isspace():
        p += 1
    q = p
    limit = min(end, p + MAX_TAG_LEN + 1)
    while q < limit and not text[q].isspace() and text[q] != ".":
        q += 1
    if q - p <= MAX_TAG_LEN and text[p:q].lower() in TAGS:
        return True
    has_colon = False
    for k in range(start, end):
        ch = text[k]
        if ch not in STAMP_CHARS:
            return False
        if ch == ":":
            has_colon = True
    return has_colon


def is_tag(inner: str) -> bool:
    return _is_tag_span(inner, 0, len(inner))


def clean_line(text: str) -> str:
    """Remove the known tags and decode the four entities in one left-to-right pass."""
    if "<" not in text and "&" not in text:
        return text
    out: List[str] = []
    i = 0
    n = len(text)
    next_gt = -2
    while i < n:
        c = text[i]
        if c == "<":
            if next_gt != -1 and next_gt <= i:
                next_gt = text.find(">", i + 1)
            if next_gt > i and _is_tag_span(text, i + 1, next_gt):
                i = next_gt + 1
                continue
        elif c == "&":
            semi = text.find(";", i + 1, i + MAX_ENTITY_LEN + 2)
            if semi > i:
                ent = ENTITIES.get(text[i + 1:semi])
                if ent is not None:
                    out.append(ent)
                    i = semi + 1
                    continue
        out.append(c)
        i += 1
    return "".join(out)


def normalize(lines: List[str]) -> str:
    return " ".join(clean_line(line).strip() for line in lines)


def align(a: List[str], b: List[str]) -> List[Tuple[Optional[int], Optional[int]]]:
    """Longest common subsequence of two lists: pairs (i, j) with None for an unmatched side, in file order."""
    lo = 0
    while lo < len(a) and lo < len(b) and a[lo] == b[lo]:
        lo += 1
    hi = 0
    while hi < len(a) - lo and hi < len(b) - lo and a[len(a) - 1 - hi] == b[len(b) - 1 - hi]:
        hi += 1
    mid_a, mid_b = a[lo:len(a) - hi], b[lo:len(b) - hi]
    if len(mid_a) * len(mid_b) > MAX_CELLS:
        raise InputError("too many differing captions to align (limit %d comparisons)" % MAX_CELLS)
    table = [[0] * (len(mid_b) + 1) for _ in range(len(mid_a) + 1)]
    for i in range(len(mid_a) - 1, -1, -1):
        for j in range(len(mid_b) - 1, -1, -1):
            table[i][j] = table[i + 1][j + 1] + 1 if mid_a[i] == mid_b[j] else max(table[i + 1][j], table[i][j + 1])
    pairs: List[Tuple[Optional[int], Optional[int]]] = [(i, i) for i in range(lo)]
    i = j = 0
    while i < len(mid_a) or j < len(mid_b):
        if i < len(mid_a) and j < len(mid_b) and mid_a[i] == mid_b[j]:
            pairs.append((lo + i, lo + j))
            i += 1
            j += 1
        elif j >= len(mid_b) or (i < len(mid_a) and table[i + 1][j] >= table[i][j + 1]):
            pairs.append((lo + i, None))
            i += 1
        else:
            pairs.append((None, lo + j))
            j += 1
    pairs.extend((len(a) - hi + k, len(b) - hi + k) for k in range(hi))
    return pairs


def same_times(x: Cue, y: Cue, tolerance: int) -> bool:
    if x.start is None or x.end is None or y.start is None or y.end is None:
        return False
    return abs(x.start - y.start) <= tolerance and abs(x.end - y.end) <= tolerance


def shift_text(label: str, first: int, second: int) -> str:
    diff = second - first
    return "%s is %d ms %s in the VTT (SRT %s, VTT %s)" % (label, abs(diff), "later" if diff > 0 else "earlier", clock(first), clock(second))


def compare(srt: List[Cue], vtt: List[Cue], tolerance: int, found: List[Finding]) -> int:
    texts = ([normalize(c.text) for c in srt], [normalize(c.text) for c in vtt])
    for file, cues in ((0, srt), (1, vtt)):
        for k in range(1, len(cues)):
            same = texts[file][k] == texts[file][k - 1] and cues[k].start == cues[k - 1].start and cues[k].end == cues[k - 1].end
            if same and cues[k].start is not None:
                found.append(Finding(file, cues[k].line, "pair-agreement", "warning", "duplicate: caption %d repeats caption %d exactly" % (k + 1, k)))
    pairs = align(texts[0], texts[1])
    lost = [srt[i] for i, j in pairs if j is None and i is not None]
    extra = [vtt[j] for i, j in pairs if i is None and j is not None]
    matched = 0
    for i, j in pairs:
        if i is not None and j is not None:
            matched += 1
            x, y = srt[i], vtt[j]
            parts = []
            if x.start is not None and y.start is not None and abs(x.start - y.start) > tolerance:
                parts.append(shift_text("start", x.start, y.start))
            if x.end is not None and y.end is not None and abs(x.end - y.end) > tolerance:
                parts.append(shift_text("end", x.end, y.end))
            if parts:
                found.append(Finding(1, y.line, "pair-agreement", "error", "caption %d is shifted: %s" % (y.number, "; ".join(parts))))
        elif i is not None:
            x = srt[i]
            twin = next((y for y in extra if same_times(x, y, tolerance)), None)
            note = "; the VTT caption %d has the same times with different text, so the text may have been edited" % twin.number if twin else ""
            found.append(Finding(0, x.line, "pair-agreement", "error", "caption %d (%s) is dropped from the VTT%s" % (x.number, shown(texts[0][i]), note)))
        elif j is not None:
            y = vtt[j]
            twin = next((x for x in lost if same_times(x, y, tolerance)), None)
            note = "; the SRT caption %d has the same times with different text, so the text may have been edited" % twin.number if twin else ""
            found.append(Finding(1, y.line, "pair-agreement", "error", "caption %d (%s) is not in the SRT%s" % (y.number, shown(texts[1][j]), note)))
    return matched
