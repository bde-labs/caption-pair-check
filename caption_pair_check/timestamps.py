from typing import List, Optional, Tuple

from .model import Cue, Finding, all_digits, clock, shown

CHECK = {"srt": "srt-framing", "vtt": "vtt-framing"}


def parse_timestamp(token: str, kind: str) -> Tuple[Optional[int], Optional[str], List[str]]:
    """Milliseconds (None if the stamp is not exact), a separator problem for the framing check, and timing problems."""
    right, wrong = ("," if kind == "srt" else "."), ("." if kind == "srt" else ",")
    framing: Optional[str] = None
    sep = None
    if right in token and wrong not in token:
        sep = right
    elif wrong in token and right not in token:
        sep = wrong
        framing = ("WebVTT separator in SRT: write a comma before the milliseconds" if kind == "srt"
                   else "SRT separator in WebVTT: write a full stop before the milliseconds")
    unreadable = ["cannot read the timestamp %s" % shown(token)]
    if sep is None or token.count(sep) != 1:
        return None, framing, unreadable
    head, frac = token.split(sep)
    parts = head.split(":")
    if len(parts) not in (2, 3) or not all(all_digits(p) for p in parts) or not all_digits(frac) or len(head) > 12:
        return None, framing, unreadable
    problems: List[str] = []
    if len(parts) == 2:
        parts.insert(0, "0")
        if kind == "srt":
            problems.append("the SRT timestamp %s has no hours (write HH:MM:SS,mmm)" % token)
    elif len(parts[0]) < 2:
        problems.append("the hours in %s need at least two digits" % token)
    if len(frac) != 3:
        problems.append("the fraction in %s has %d digits, expected exactly 3 (00:00:01,5 is not 5 ms)" % (token, len(frac)))
    if len(parts[1]) != 2 or len(parts[2]) != 2:
        problems.append("the minutes and seconds in %s need two digits each" % token)
    if int(parts[1]) > 59:
        problems.append("the minutes in %s are above 59" % token)
    if int(parts[2]) > 59:
        problems.append("the seconds in %s are above 59" % token)
    if problems:
        return None, framing, problems
    return ((int(parts[0]) * 60 + int(parts[1])) * 60 + int(parts[2])) * 1000 + int(frac), framing, []


def read_timing(left: str, right: str, kind: str, file: int, line: int, found: List[Finding]) -> Tuple[Optional[int], Optional[int]]:
    seen = set()
    values = []
    for token in (left, right):
        ms, framing, problems = parse_timestamp(token, kind)
        values.append(ms)
        if framing is not None and framing not in seen:
            seen.add(framing)
            found.append(Finding(file, line, CHECK[kind], "error", framing))
        for problem in problems:
            found.append(Finding(file, line, "timing", "error", problem))
    return values[0], values[1]


def check_timing(cues: List[Cue], file: int, found: List[Finding]) -> None:
    previous: Optional[Cue] = None
    overlaps: List[int] = []
    touching: List[int] = []
    for cue in cues:
        if cue.start is not None and cue.end is not None and cue.end <= cue.start:
            found.append(Finding(file, cue.line, "timing", "error", "the end time %s is not after the start time %s" % (clock(cue.end), clock(cue.start))))
        if cue.start is not None:
            if previous is not None and previous.start is not None:
                if cue.start < previous.start:
                    found.append(Finding(file, cue.line, "timing", "error", "caption %d starts at %s, before the previous caption starts (%s)" % (cue.number, clock(cue.start), clock(previous.start))))
                elif previous.end is not None and cue.start < previous.end:
                    overlaps.append(cue.line)
                elif previous.end is not None and cue.start == previous.end:
                    touching.append(cue.line)
            previous = cue
    if overlaps:
        found.append(Finding(file, overlaps[0], "timing", "info", "%d caption pairs overlap in time (valid in both formats)" % len(overlaps)))
    if touching:
        found.append(Finding(file, touching[0], "timing", "info", "%d caption pairs are back to back (valid in both formats)" % len(touching)))
