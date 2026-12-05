# caption-pair-check

Compare one SRT file and one WebVTT file for the same captions, times, and words.

[![Checks](https://github.com/bde-labs/caption-pair-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/caption-pair-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own files
uvx --from git+https://github.com/bde-labs/caption-pair-check caption-pair-check path/to/captions.srt path/to/captions.vtt

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/caption-pair-check
caption-pair-check path/to/captions.srt path/to/captions.vtt

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/caption-pair-check.git && cd caption-pair-check
python3 -B -m caption_pair_check samples/good.srt samples/good.vtt
```

The bundled sample exits 0:

```
samples/good.srt and samples/good.vtt: 3 SRT captions, 3 VTT captions, 3 matched, 0 errors, 0 warnings
```

An offline checker for two subtitle files made from the same video or transcript: one SubRip (`.srt`) and one WebVTT (`.vtt`). It checks that each file follows its own format, and that the two say the same thing: the same captions, at the same times, with the same words. It prints each problem with the file, line number and a plain reason. It only reads the files you name: no network, nothing is written or fixed.

**A pass means the two files agree and are well formed. It says nothing about caption accuracy against the audio, reading speed or accessibility quality.** All samples are invented.

## Comma or full stop

The two formats look almost the same. SRT writes a time as `00:00:01,200`: hours always shown, a comma before the milliseconds. WebVTT writes `00:01.200`: hours optional, a full stop before the milliseconds. Tools that convert one into the other sometimes forget, and players read the wrong separator differently, so the checker reports it. The SRT rules follow the Library of Congress description and common practice (SRT has no standards body); the WebVTT rules follow the W3C WebVTT Candidate Recommendation Draft of 20 May 2026.

## Run

```
python3 -B -m caption_pair_check [--json] [--tolerance-ms N] FILE.srt FILE.vtt
bash check
```

The SRT file comes first. Files are read as UTF-8 (a byte order mark is fine; a bad byte is an `error` naming its offset). Output: one line per finding, `<file>:<line> <check-id> <severity>: <message>`, then a summary line. Exit 1 on any `error`, 0 otherwise, 2 for an unreadable, empty or oversized file, a usage error, or too many differing captions to align.

## Checks

- `srt-framing`: counter, timing line and text per block; a full stop in a timestamp, a missing counter or timing line, or a missing blank line is an error; counters out of order, empty text and text after the end time are warnings.
- `vtt-framing`: the `WEBVTT` header and its blank line; a comma in a timestamp; STYLE or REGION blocks after the first cue; `-->` inside a payload, NOTE or STYLE block. NOTE blocks are skipped. Cue settings are kept as text and not judged. CR-only line endings are a warning; a missing final newline is `info`.
- `timing`: minutes and seconds up to 59, exactly three fraction digits (`00:00:01,5` is an error, never 5 ms), an end after the start, and a start not before the previous start. Overlapping and back-to-back cues are valid and only counted as `info`.
- `pair-agreement`: each cue's text is stripped of tags, `&amp; &lt; &gt; &nbsp;` are decoded, lines are trimmed and joined with one space; the cue lists are aligned in file order (longest common subsequence). An SRT cue with no match is "dropped from the VTT", a VTT cue with no match is "not in the SRT" (both say so when the times match, which means the text was edited), a matched pair that differs by more than `--tolerance-ms` (default 0) is "shifted", and a cue repeating the one before it exactly is a "duplicate" warning.

Not covered: cue-setting values, REGION settings, ASS, SSA, TTML, HLS segments and `X-TIMESTAMP-MAP`, frame timecodes, audio alignment, fixing files.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/caption-pair-check/issues) or start a [discussion](https://github.com/bde-labs/caption-pair-check/discussions). Run `bash check` from the repository root to verify all tests offline.
