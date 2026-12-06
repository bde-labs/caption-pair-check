import json
import sys
from typing import Callable, List, NamedTuple, Optional, TextIO, Tuple

from .model import BOM, CHECKS, MAX_FILE_BYTES, Finding, InputError, all_digits, normalize_breaks, split_lines
from .pair import compare
from .srt import parse_srt
from .timestamps import check_timing
from .vtt import parse_vtt

USAGE = "expected [--json] [--tolerance-ms N] FILE.srt FILE.vtt"
Reader = Callable[[str], bytes]


class Options(NamedTuple):
    as_json: bool
    tolerance: int
    srt: str
    vtt: str


def read_file(path: str) -> bytes:
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise InputError("cannot read the file")
    return raw


def parse_args(argv: List[str]) -> Options:
    as_json, tolerance = False, None
    files: List[str] = []
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--json" and not as_json:
            as_json = True
        elif arg == "--tolerance-ms" and tolerance is None and index + 1 < len(argv) and all_digits(argv[index + 1]) and len(argv[index + 1]) <= 7:
            tolerance = int(argv[index + 1])
            index += 1
        elif arg.startswith("--"):
            raise InputError(USAGE)
        else:
            files.append(arg)
        index += 1
    if len(files) != 2:
        raise InputError(USAGE)
    return Options(as_json, tolerance or 0, files[0], files[1])


def decode(raw: bytes, file: int, check: str, found: List[Finding]) -> str:
    if raw == b"" or raw == BOM.encode("utf-8"):
        raise InputError("the file is empty")
    if len(raw) > MAX_FILE_BYTES:
        raise InputError("the file is over %d bytes" % MAX_FILE_BYTES)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as problem:
        before = normalize_breaks(raw[:problem.start].decode("utf-8", "replace"))
        found.append(Finding(file, before.count(chr(10)) + 1, check, "error", "invalid UTF-8 at byte offset %d" % problem.start))
        text = raw.decode("utf-8", "replace")
    return text[1:] if text.startswith(BOM) else text


def lone_cr_line(text: str) -> int:
    for i, c in enumerate(text):
        if c == chr(13) and text[i + 1:i + 2] != chr(10):
            return normalize_breaks(text[:i]).count(chr(10)) + 1
    return 0


def analyze(srt_text: str, vtt_text: str, tolerance: int, found: List[Finding]) -> Tuple[int, int, int]:
    srt_lines, _ = split_lines(srt_text)
    vtt_lines, vtt_ended = split_lines(vtt_text)
    srt_cues, srt_found = parse_srt(srt_lines, 0)
    vtt_cues, vtt_found = parse_vtt(vtt_lines, 1)
    found.extend(srt_found + vtt_found)
    lone = lone_cr_line(vtt_text)
    if lone:
        found.append(Finding(1, lone, "vtt-framing", "warning", "the file uses CR-only line endings (valid, but some players reject it)"))
    if not vtt_ended:
        found.append(Finding(1, len(vtt_lines), "vtt-framing", "info", "the file does not end with a line terminator"))
    check_timing(srt_cues, 0, found)
    check_timing(vtt_cues, 1, found)
    matched = compare(srt_cues, vtt_cues, tolerance, found)
    found.sort(key=lambda f: (f.file, f.line, CHECKS.index(f.check)))
    return len(srt_cues), len(vtt_cues), matched


def summary(options: Options, found: List[Finding], counts: Tuple[int, int, int]) -> str:
    errors = sum(1 for f in found if f.severity == "error")
    warnings = sum(1 for f in found if f.severity == "warning")
    return "%s and %s: %d SRT captions, %d VTT captions, %d matched, %d errors, %d warnings" % (options.srt, options.vtt, counts[0], counts[1], counts[2], errors, warnings)


def main(argv: List[str], out: Optional[TextIO] = None, err: Optional[TextIO] = None, reader: Reader = read_file) -> int:
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    current = ""
    try:
        options = parse_args(argv)
        found: List[Finding] = []
        current = options.srt
        srt_text = decode(reader(options.srt), 0, "srt-framing", found)
        current = options.vtt
        vtt_text = decode(reader(options.vtt), 1, "vtt-framing", found)
        current = ""
        n_srt, n_vtt, matched = analyze(srt_text, vtt_text, options.tolerance, found)
    except InputError as problem:
        prefix = "" if current == "" else current + ": "
        err.write("error: %s%s%s" % (prefix, problem, chr(10)))
        return 2
    paths = (options.srt, options.vtt)
    line = summary(options, found, (n_srt, n_vtt, matched))
    if options.as_json:
        rows = [{"file": paths[f.file], "line": f.line, "check": f.check, "severity": f.severity, "message": f.message} for f in found]
        out.write(json.dumps({"srt": options.srt, "vtt": options.vtt, "summary": line, "findings": rows}, indent=2) + chr(10))
    else:
        out.write("".join("%s:%d %s %s: %s" % (paths[f.file], f.line, f.check, f.severity, f.message) + chr(10) for f in found) + line + chr(10))
    return 1 if any(f.severity == "error" for f in found) else 0


def main_cli() -> int:
    return main(sys.argv[1:])
