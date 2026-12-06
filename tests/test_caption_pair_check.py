import io
import json
import os
import unittest
from typing import Dict, List, Tuple, Union

from caption_pair_check.cli import main
from caption_pair_check.model import clock, split_lines
from caption_pair_check.pair import align, normalize
from caption_pair_check.timestamps import parse_timestamp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "samples")
NL = chr(10)
CR = chr(13)
Rows = List[Tuple[str, str]]
SRT_ROWS: Rows = [("00:00:01,200 --> 00:00:03,450", "Hello there."), ("00:00:04,000 --> 00:00:06,000", "<i>Welcome back.</i>"),
                  ("01:00:00,000 --> 01:00:02,500", "Last line.")]
VTT_ROWS: Rows = [("00:01.200 --> 00:03.450", "Hello there."), ("00:04.000 --> 00:06.000 align:start", "<v Host>Welcome back."),
                  ("01:00:00.000 --> 01:00:02.500", "Last line.")]


def srt(rows: Rows) -> str:
    return (NL + NL).join("%d%s%s%s%s" % (n, NL, t, NL, x) for n, (t, x) in enumerate(rows, 1)) + NL


def vtt(rows: Rows, head: str = "WEBVTT") -> str:
    return head + NL + NL + (NL + NL).join(t + NL + x for t, x in rows) + NL


def good_vtt() -> str:
    lines = vtt(VTT_ROWS).split(NL + NL)
    return (lines[0] + NL + NL + "STYLE" + NL + "::cue { color: yellow }" + NL + NL + lines[1] + NL + NL + "NOTE a note between the cues"
            + NL + NL + lines[2] + NL + NL + lines[3])


GOOD_SRT = srt(SRT_ROWS)
GOOD_VTT = good_vtt()
DROPPED_VTT = vtt(VTT_ROWS[:1] + VTT_ROWS[2:])
SHIFTED_VTT = GOOD_VTT.replace("01:00:00.000 -->", "01:00:00.100 -->")


def as_bytes(value: Union[str, bytes]) -> bytes:
    return value if isinstance(value, bytes) else value.encode("utf-8")


def run(srt_text: Union[str, bytes], vtt_text: Union[str, bytes], *flags: str) -> Tuple[int, str, str]:
    files = {"a.srt": as_bytes(srt_text), "a.vtt": as_bytes(vtt_text)}
    out, err = io.StringIO(), io.StringIO()
    code = main(list(flags) + ["a.srt", "a.vtt"], out, err, lambda path: files[path])
    return code, out.getvalue(), err.getvalue()


def has(out: str, name: str, line: int, check: str, severity: str, fragment: str = "") -> bool:
    prefix = "%s:%d %s %s: " % (name, line, check, severity)
    return any(row.startswith(prefix) and fragment in row for row in out.split(NL))


def tally(out: str) -> Tuple[int, int]:
    last = out.strip().split(NL)[-1].split(", ")
    return int(last[-2].split(" ")[0]), int(last[-1].split(" ")[0])


class CaptionPairTests(unittest.TestCase):
    def test_good_pair_is_clean(self) -> None:
        code, out, err = run(GOOD_SRT, GOOD_VTT)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "a.srt and a.vtt: 3 SRT captions, 3 VTT captions, 3 matched, 0 errors, 0 warnings" + NL)

    def test_dropped_cue_names_the_srt_caption(self) -> None:
        code, out, err = run(GOOD_SRT, DROPPED_VTT)
        self.assertEqual(code, 1)
        self.assertTrue(has(out, "a.srt", 6, "pair-agreement", "error", "caption 2 (Welcome back.) is dropped from the VTT"))
        self.assertEqual(tally(out), (1, 0))

    def test_shifted_cue_and_tolerance(self) -> None:
        code, out, err = run(GOOD_SRT, SHIFTED_VTT)
        self.assertEqual(code, 1)
        self.assertTrue(has(out, "a.vtt", 14, "pair-agreement", "error", "caption 3 is shifted: start is 100 ms later in the VTT (SRT 01:00:00.000, VTT 01:00:00.100)"))
        self.assertEqual(run(GOOD_SRT, SHIFTED_VTT, "--tolerance-ms", "100")[0], 0)
        self.assertEqual(run(GOOD_SRT, SHIFTED_VTT, "--tolerance-ms", "99")[0], 1)

    def test_shifted_end_is_reported_as_earlier(self) -> None:
        code, out, err = run(GOOD_SRT, GOOD_VTT.replace("--> 01:00:02.500", "--> 01:00:02.400"))
        self.assertTrue(has(out, "a.vtt", 14, "pair-agreement", "error", "end is 100 ms earlier in the VTT"))

    def test_edited_text_is_a_drop_plus_an_extra_with_a_note(self) -> None:
        code, out, err = run(GOOD_SRT, GOOD_VTT.replace("Welcome back.", "Welcome back, friends."))
        self.assertEqual((code, tally(out)), (1, (2, 0)))
        self.assertTrue(has(out, "a.srt", 6, "pair-agreement", "error", "the VTT caption 2 has the same times with different text"))
        self.assertTrue(has(out, "a.vtt", 11, "pair-agreement", "error", "caption 2 (Welcome back, friends.) is not in the SRT; the SRT caption 2 has the same times"))

    def test_extra_vtt_cue_is_not_in_the_srt(self) -> None:
        rows = VTT_ROWS[:2] + [("00:10.000 --> 00:12.000", "Extra.")] + VTT_ROWS[2:]
        code, out, err = run(GOOD_SRT, vtt(rows))
        self.assertEqual(code, 1)
        self.assertTrue(has(out, "a.vtt", 9, "pair-agreement", "error", "caption 3 (Extra.) is not in the SRT"))

    def test_srt_with_a_full_stop_is_a_framing_error(self) -> None:
        rows = [("00:00:01.200 --> 00:00:03,450", SRT_ROWS[0][1])] + SRT_ROWS[1:]
        code, out, err = run(srt(rows), GOOD_VTT)
        self.assertEqual((code, tally(out)), (1, (1, 0)))
        self.assertTrue(has(out, "a.srt", 2, "srt-framing", "error", "WebVTT separator in SRT"))

    def test_vtt_with_a_comma_is_a_framing_error(self) -> None:
        code, out, err = run(GOOD_SRT, GOOD_VTT.replace("00:01.200 -->", "00:01,200 -->"))
        self.assertEqual((code, tally(out)), (1, (1, 0)))
        self.assertTrue(has(out, "a.vtt", 6, "vtt-framing", "error", "SRT separator in WebVTT"))

    def test_fractions_must_have_three_digits(self) -> None:
        self.assertEqual(parse_timestamp("00:00:01,5", "srt")[0], None)
        self.assertEqual(parse_timestamp("00:00:01,500", "srt"), (1500, None, []))
        self.assertEqual(parse_timestamp("01:02.003", "vtt"), (62003, None, []))
        rows = [("00:00:01,5 --> 00:00:03,450", SRT_ROWS[0][1])] + SRT_ROWS[1:]
        code, out, err = run(srt(rows), GOOD_VTT)
        self.assertTrue(has(out, "a.srt", 2, "timing", "error", "has 1 digits, expected exactly 3"))
        self.assertFalse(any("shifted" in row for row in out.split(NL)))

    def test_start_before_the_previous_start_is_an_error(self) -> None:
        rows = [("00:01:01,631 --> 00:01:03,000", "One."), ("00:00:59,178 --> 00:01:00,000", "Two.")]
        vrows = [("01:01.631 --> 01:03.000", "One."), ("00:59.178 --> 01:00.000", "Two.")]
        code, out, err = run(srt(rows), vtt(vrows))
        self.assertEqual(code, 1)
        self.assertTrue(has(out, "a.srt", 6, "timing", "error", "caption 2 starts at 00:00:59.178, before the previous caption starts (00:01:01.631)"))
        self.assertTrue(has(out, "a.vtt", 6, "timing", "error", "before the previous caption starts"))

    def test_end_must_be_after_the_start(self) -> None:
        rows = [("00:00:01,200 --> 00:00:01,200", SRT_ROWS[0][1])] + SRT_ROWS[1:]
        code, out, err = run(srt(rows), GOOD_VTT)
        self.assertTrue(has(out, "a.srt", 2, "timing", "error", "the end time 00:00:01.200 is not after the start time 00:00:01.200"))

    def test_minutes_seconds_and_hours_are_checked(self) -> None:
        self.assertIn("minutes in 00:60:00,000 are above 59", parse_timestamp("00:60:00,000", "srt")[2][0])
        self.assertIn("seconds in 00:00:75,000 are above 59", parse_timestamp("00:00:75,000", "srt")[2][0])
        self.assertIn("has no hours", parse_timestamp("01:02,000", "srt")[2][0])
        self.assertIn("at least two digits", parse_timestamp("1:00:02.000", "vtt")[2][0])
        self.assertEqual(parse_timestamp("garbage", "vtt")[2], ["cannot read the timestamp garbage"])

    def test_style_and_region_after_a_cue_and_arrows_in_blocks(self) -> None:
        body = vtt(VTT_ROWS).rstrip(NL) + NL + NL + "STYLE" + NL + "::cue {}" + NL + NL + "REGION" + NL + "id:r" + NL + NL + "NOTE a --> b" + NL
        code, out, err = run(GOOD_SRT, body)
        self.assertEqual(code, 1)
        self.assertTrue(has(out, "a.vtt", 12, "vtt-framing", "error", "STYLE block after the first cue"))
        self.assertTrue(has(out, "a.vtt", 15, "vtt-framing", "error", "REGION block after the first cue"))
        self.assertTrue(has(out, "a.vtt", 18, "vtt-framing", "error", "NOTE block contains -->"))
        self.assertEqual(run(GOOD_SRT, GOOD_VTT)[0], 0)

    def test_arrow_in_a_payload_is_an_error(self) -> None:
        rows = VTT_ROWS[:1] + [("00:04.000 --> 00:06.000", "Welcome back." + NL + "then 00:07.000 --> 00:08.000")] + VTT_ROWS[2:]
        code, out, err = run(GOOD_SRT, vtt(rows))
        self.assertTrue(has(out, "a.vtt", 8, "vtt-framing", "error", "the cue payload contains -->"))

    def test_the_webvtt_header_is_required(self) -> None:
        code, out, err = run(GOOD_SRT, vtt(VTT_ROWS, "WEBVTTX"))
        self.assertTrue(has(out, "a.vtt", 1, "vtt-framing", "error", "the file does not start with WEBVTT (found WEBVTTX)"))
        self.assertEqual(run(GOOD_SRT, vtt(VTT_ROWS, "WEBVTT - title"))[0], 0)
        self.assertEqual(run(GOOD_SRT, vtt(VTT_ROWS, "WEBVTT" + chr(9) + "title"))[0], 0)
        code, out, err = run(GOOD_SRT, vtt(VTT_ROWS)[len("WEBVTT" + NL + NL):])
        self.assertTrue(has(out, "a.vtt", 1, "vtt-framing", "error", "does not start with WEBVTT"))

    def test_the_header_needs_a_blank_line(self) -> None:
        code, out, err = run(GOOD_SRT, "WEBVTT" + NL + VTT_ROWS[0][0] + NL + VTT_ROWS[0][1] + NL)
        self.assertTrue(has(out, "a.vtt", 2, "vtt-framing", "error", "the WEBVTT header is not followed by a blank line"))
        self.assertEqual(run(GOOD_SRT, vtt(VTT_ROWS).replace("WEBVTT", "WEBVTT" + NL + "Kind: captions", 1))[0], 0)

    def test_cr_only_vtt_is_a_warning(self) -> None:
        code, out, err = run(GOOD_SRT, GOOD_VTT.replace(NL, CR))
        self.assertEqual(code, 0)
        self.assertTrue(has(out, "a.vtt", 1, "vtt-framing", "warning", "CR-only line endings"))
        self.assertEqual(tally(out), (0, 1))

    def test_all_three_line_endings_are_read_in_the_srt(self) -> None:
        for mark in (NL, CR + NL, CR):
            code, out, err = run(GOOD_SRT.replace(NL, mark), GOOD_VTT)
            self.assertEqual((code, tally(out)), (0, (0, 0)), repr(mark))

    def test_missing_final_newline_is_info_for_the_vtt_only(self) -> None:
        code, out, err = run(GOOD_SRT.rstrip(NL), GOOD_VTT.rstrip(NL))
        self.assertEqual(code, 0)
        self.assertTrue(has(out, "a.vtt", 15, "vtt-framing", "info", "does not end with a line terminator"))
        self.assertFalse(any(row.startswith("a.srt:") for row in out.split(NL)))

    def test_a_repeated_cue_is_a_duplicate_warning(self) -> None:
        code, out, err = run(srt(SRT_ROWS[:2] + SRT_ROWS[1:]), vtt(VTT_ROWS[:2] + VTT_ROWS[1:]))
        self.assertEqual((code, tally(out)), (0, (0, 2)))
        self.assertTrue(has(out, "a.srt", 10, "pair-agreement", "warning", "duplicate: caption 3 repeats caption 2 exactly"))
        self.assertTrue(has(out, "a.vtt", 9, "pair-agreement", "warning", "duplicate: caption 3 repeats caption 2"))

    def test_a_missing_blank_line_in_the_srt_is_one_error(self) -> None:
        text = GOOD_SRT.replace("Hello there." + NL + NL, "Hello there." + NL)
        code, out, err = run(text, GOOD_VTT)
        self.assertEqual((code, tally(out)), (1, (1, 0)))
        self.assertTrue(has(out, "a.srt", 5, "srt-framing", "error", "the text contains another timing line; a blank line is missing"))
        self.assertIn("3 SRT captions, 3 VTT captions, 3 matched", out)

    def test_srt_payload_arrow_is_not_treated_as_a_timing_line(self) -> None:
        srt_text = srt([("00:00:01,200 --> 00:00:03,450", "A --> B")])
        vtt_text = vtt([("00:01.200 --> 00:03.450", "A --&gt; B")])
        code, out, err = run(srt_text, vtt_text)
        self.assertEqual((code, err, tally(out)), (0, "", (0, 0)))
        self.assertIn("1 SRT captions, 1 VTT captions, 1 matched", out)

    def test_srt_payload_arrow_with_missing_blank_line_still_recovers_next_cue(self) -> None:
        srt_text = ("1" + NL + "00:00:01,200 --> 00:00:03,450" + NL + "A --> B" + NL
                    + "2" + NL + "00:00:04,000 --> 00:00:06,000" + NL + "12:30 --> 13:00" + NL)
        vtt_text = vtt([("00:01.200 --> 00:03.450", "A --&gt; B"), ("00:04.000 --> 00:06.000", "12:30 --&gt; 13:00")])
        code, out, err = run(srt_text, vtt_text)
        self.assertEqual((code, tally(out)), (1, (1, 0)))
        self.assertTrue(has(out, "a.srt", 5, "srt-framing", "error", "the text contains another timing line; a blank line is missing"))
        self.assertIn("2 SRT captions, 2 VTT captions, 2 matched", out)

    def test_srt_missing_blank_line_before_malformed_later_timing_line_preserves_cue(self) -> None:
        vtt_text = vtt([("00:01.200 --> 00:03.450", "Hello there."), ("00:04.000 --> 00:06.000", "Welcome back.")])
        for bad_timing, bad_token in (("bad --> 00:00:06,000", "bad"), ("00:00:04,000 --> bad", "bad")):
            srt_text = ("1" + NL + "00:00:01,200 --> 00:00:03,450" + NL + "Hello there." + NL
                        + "2" + NL + bad_timing + NL + "Welcome back." + NL)
            code, out, err = run(srt_text, vtt_text)
            self.assertEqual((code, err, tally(out)), (1, "", (2, 0)), bad_timing)
            self.assertTrue(has(out, "a.srt", 5, "srt-framing", "error", "the text contains another timing line; a blank line is missing"), out)
            self.assertTrue(has(out, "a.srt", 5, "timing", "error", "cannot read the timestamp " + bad_token), out)
            self.assertIn("2 SRT captions, 2 VTT captions, 2 matched", out)
            self.assertNotIn("pair-agreement", out)

        counterless = ("1" + NL + "00:00:01,200 --> 00:00:03,450" + NL + "Hello there." + NL
                       + "bad --> 00:00:06,000" + NL + "Welcome back." + NL)
        code, out, err = run(counterless, vtt_text)
        self.assertEqual((code, err, tally(out)), (1, "", (3, 0)))
        self.assertTrue(has(out, "a.srt", 4, "srt-framing", "error", "the text contains another timing line; a blank line is missing"))
        self.assertTrue(has(out, "a.srt", 4, "srt-framing", "error", "the caption has no counter line"))
        self.assertTrue(has(out, "a.srt", 4, "timing", "error", "cannot read the timestamp bad"))
        self.assertIn("2 SRT captions, 2 VTT captions, 2 matched", out)

    def test_srt_huge_counter_does_not_crash(self) -> None:
        huge = "9" * 5000
        srt_text = huge + NL + "00:00:01,200 --> 00:00:03,450" + NL + "Hello there." + NL + NL + "2" + NL + "00:00:04,000 --> 00:00:06,000" + NL + "Welcome back." + NL
        vtt_text = vtt([("00:01.200 --> 00:03.450", "Hello there."), ("00:04.000 --> 00:06.000", "Welcome back.")])
        code, out, err = run(srt_text, vtt_text)
        self.assertEqual((code, err, tally(out)), (0, "", (0, 1)))
        self.assertTrue(has(out, "a.srt", 1, "srt-framing", "warning", "the counter is 999999999999999999999999999..., expected 1"))
        self.assertIn("2 SRT captions, 2 VTT captions, 2 matched", out)

    def test_srt_counters_timing_lines_and_text(self) -> None:
        text = GOOD_SRT.replace("2" + NL + "00:00:04", "3" + NL + "00:00:04").replace("3" + NL + "01:00:00", "x" + NL + "01:00:00")
        code, out, err = run(text, GOOD_VTT)
        self.assertTrue(has(out, "a.srt", 5, "srt-framing", "warning", "the counter is 3, expected 2"))
        self.assertTrue(has(out, "a.srt", 9, "srt-framing", "error", "the counter x is not a number"))
        code, out, err = run("00:00:01,200 --> 00:00:03,450" + NL + "Hello there." + NL + NL + "oops" + NL + NL + "3" + NL + "00:00:04,000 --> 00:00:06,000" + NL + NL, GOOD_VTT)
        self.assertTrue(has(out, "a.srt", 1, "srt-framing", "error", "the caption has no counter line"))
        self.assertTrue(has(out, "a.srt", 4, "srt-framing", "error", "no timing line"))
        self.assertTrue(has(out, "a.srt", 7, "srt-framing", "warning", "the caption has no text"))

    def test_text_after_the_end_timestamp_is_a_warning(self) -> None:
        rows = [("00:00:01,200 --> 00:00:03,450 X1:100 X2:200", SRT_ROWS[0][1])] + SRT_ROWS[1:]
        code, out, err = run(srt(rows), GOOD_VTT)
        self.assertEqual(code, 0)
        self.assertTrue(has(out, "a.srt", 2, "srt-framing", "warning", "text after the end timestamp"))

    def test_overlapping_and_back_to_back_cues_are_info_only(self) -> None:
        rows = [("00:00:00,000 --> 00:00:02,000", "A"), ("00:00:01,000 --> 00:00:03,000", "B"), ("00:00:03,000 --> 00:00:04,000", "C")]
        vrows = [("00:00.000 --> 00:02.000", "A"), ("00:01.000 --> 00:03.000", "B"), ("00:03.000 --> 00:04.000", "C")]
        code, out, err = run(srt(rows), vtt(vrows))
        self.assertEqual(code, 0)
        self.assertTrue(has(out, "a.srt", 6, "timing", "info", "1 caption pairs overlap in time"))
        self.assertTrue(has(out, "a.vtt", 9, "timing", "info", "1 caption pairs are back to back"))

    def test_invalid_utf8_names_the_byte_offset(self) -> None:
        raw = GOOD_SRT.encode("utf-8").replace(b"Last line.", b"Last " + bytes([0x98]) + b"line.")
        code, out, err = run(raw, GOOD_VTT)
        self.assertEqual(code, 1)
        self.assertTrue(has(out, "a.srt", 11, "srt-framing", "error", "invalid UTF-8 at byte offset %d" % raw.index(bytes([0x98]))))

    def test_a_byte_order_mark_is_accepted_in_both_files(self) -> None:
        bom = bytes([0xEF, 0xBB, 0xBF])
        code, out, err = run(bom + GOOD_SRT.encode("utf-8"), bom + GOOD_VTT.encode("utf-8"))
        self.assertEqual((code, tally(out)), (0, (0, 0)))

    def test_note_blocks_are_skipped_anywhere(self) -> None:
        text = "WEBVTT" + NL + NL + "NOTE first" + NL + "more" + NL + NL + GOOD_VTT.split(NL + NL, 1)[1] + NL + "NOTE last" + NL
        self.assertEqual(run(GOOD_SRT, text)[0], 0)

    def test_cue_identifiers_starting_with_style_or_region_are_preserved(self) -> None:
        vtt_text = (
            "WEBVTT" + NL + NL
            + "STYLE  " + chr(9) + NL + "::cue { color: yellow }" + NL + NL
            + "REGION " + NL + "id:r1" + NL + NL
            + "STYLE cue title" + NL + "00:01.200 --> 00:03.450" + NL + "Hello there." + NL + NL
            + "REGION introduction" + NL + "00:04.000 --> 00:06.000" + NL + "Welcome back." + NL + NL
            + "01:00:00.000 --> 01:00:02.500" + NL + "Last line." + NL
        )
        code, out, err = run(GOOD_SRT, vtt_text)
        self.assertEqual((code, err, tally(out)), (0, "", (0, 0)), out)
        self.assertIn("3 SRT captions, 3 VTT captions, 3 matched", out)

    def test_style_and_region_with_trailing_blanks_after_cue_still_fail(self) -> None:
        body = (
            vtt(VTT_ROWS).rstrip(NL) + NL + NL
            + "STYLE  " + chr(9) + NL + "::cue {}" + NL + NL
            + "REGION " + NL + "id:r" + NL
        )
        code, out, err = run(GOOD_SRT, body)
        self.assertEqual(code, 1)
        self.assertTrue(has(out, "a.vtt", 12, "vtt-framing", "error", "STYLE block after the first cue"))
        self.assertTrue(has(out, "a.vtt", 15, "vtt-framing", "error", "REGION block after the first cue"))

    def test_clean_line_handles_long_plain_and_unterminated_markup_linearly(self) -> None:
        plain = "a" * 200000
        self.assertEqual(normalize([plain]), plain)
        unterminated_lt = "<" * 100000
        self.assertEqual(normalize([unterminated_lt]), unterminated_lt)
        unterminated_amp = "&" * 100000
        self.assertEqual(normalize([unterminated_amp]), unterminated_amp)
        nested_lt = "<" * 50000 + ">"
        self.assertEqual(normalize([nested_lt]), nested_lt)
        self.assertEqual(normalize(["<notatag" + " " * 10000 + "> &unknown; <i>ok</i> &nbsp;&amp;"]), "<notatag" + " " * 10000 + "> &unknown; ok  &")

    def test_tags_entities_and_lines_are_normalized(self) -> None:
        self.assertEqual(normalize(["  Hello", "there &amp; you &nbsp;"]), "Hello there & you")
        self.assertEqual(normalize(["<lang en>Hello</lang> there <00:00:02.000>&amp; you"]), "Hello there & you")
        self.assertEqual(normalize(["&amp;lt; a < b > c"]), "&lt; a < b > c")
        rows = [("00:00:01,200 --> 00:00:03,450", "  Hello" + NL + "there &amp; you")]
        code, out, err = run(srt(rows), vtt([("00:01.200 --> 00:03.450", "<c.loud>Hello</c> there <00:02.000>&amp; you")]))
        self.assertEqual((code, tally(out)), (0, (0, 0)))

    def test_alignment_keeps_file_order(self) -> None:
        self.assertEqual(align(["a", "b", "c", "d"], ["a", "c", "x", "d"]), [(0, 0), (1, None), (2, 1), (None, 2), (3, 3)])
        self.assertEqual(align([], ["a"]), [(None, 0)])
        self.assertEqual(align(["a", "b"], ["a", "b"]), [(0, 0), (1, 1)])

    def test_empty_unreadable_and_oversized_files_exit_2(self) -> None:
        for raw, what in ((b"", "the file is empty"), (bytes([0xEF, 0xBB, 0xBF]), "the file is empty"), (b"x" * 1000001, "the file is over 1000000 bytes")):
            code, out, err = run(raw, GOOD_VTT)
            self.assertEqual((code, out, err), (2, "", "error: a.srt: " + what + NL))
        self.assertEqual(run(GOOD_SRT, b"")[2], "error: a.vtt: the file is empty" + NL)
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["no-such.srt", "no-such.vtt"], out, err), 2)
        self.assertEqual(err.getvalue(), "error: no-such.srt: cannot read the file" + NL)

    def test_usage_errors_exit_2(self) -> None:
        usage = "error: expected [--json] [--tolerance-ms N] FILE.srt FILE.vtt" + NL
        for argv in ([], ["a.srt"], ["a.srt", "a.vtt", "c"], ["--json", "--json", "a.srt", "a.vtt"], ["--tolerance-ms", "x", "a.srt", "a.vtt"],
                     ["a.srt", "a.vtt", "--tolerance-ms"], ["--tolerance-ms", "1", "--tolerance-ms", "2", "a.srt", "a.vtt"], ["--bogus", "a.srt", "a.vtt"]):
            out, err = io.StringIO(), io.StringIO()
            self.assertEqual(main(argv, out, err, lambda path: b"x"), 2, argv)
            self.assertEqual((out.getvalue(), err.getvalue()), ("", usage))

    def test_too_many_differing_captions_exit_2(self) -> None:
        rows = [("%02d:%02d:00,000 --> %02d:%02d:01,000" % (i // 60, i % 60, i // 60, i % 60), "a%d" % i) for i in range(2100)]
        vrows = [("%02d:%02d:00.000 --> %02d:%02d:01.000" % (i // 60, i % 60, i // 60, i % 60), "b%d" % i) for i in range(2100)]
        code, out, err = run(srt(rows), vtt(vrows))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("too many differing captions to align", err)

    def test_text_output_is_sorted_by_file_then_line(self) -> None:
        code, out, err = run(GOOD_SRT.replace("00:00:04,000", "00:00:04.000"), GOOD_VTT.replace("00:01.200", "00:01,200"))
        rows = out.strip().split(NL)
        self.assertEqual([r.split(" ")[0] for r in rows[:-1]], ["a.srt:6", "a.vtt:6"])
        self.assertEqual(rows[-1], "a.srt and a.vtt: 3 SRT captions, 3 VTT captions, 3 matched, 2 errors, 0 warnings")

    def test_json_output_keys(self) -> None:
        code, out, err = run(GOOD_SRT, DROPPED_VTT, "--json")
        data = json.loads(out)
        self.assertEqual((code, sorted(data)), (1, ["findings", "srt", "summary", "vtt"]))
        self.assertEqual(sorted(data["findings"][0]), ["check", "file", "line", "message", "severity"])
        self.assertEqual(data["findings"][0]["file"], "a.srt")

    def test_clock_and_line_helpers(self) -> None:
        self.assertEqual(clock(3602500), "01:00:02.500")
        self.assertEqual(split_lines("a" + CR + NL + "b" + CR + "c"), (["a", "b", "c"], False))
        self.assertEqual(split_lines("a" + NL), (["a"], True))

    def test_committed_samples(self) -> None:
        wanted: Dict[str, str] = {"good.srt": GOOD_SRT, "good.vtt": GOOD_VTT, "dropped.vtt": DROPPED_VTT, "shifted.vtt": SHIFTED_VTT}
        self.assertEqual(sorted(os.listdir(SAMPLES)), sorted(wanted))
        for name, text in wanted.items():
            with open(os.path.join(SAMPLES, name), encoding="utf-8", newline="") as handle:
                self.assertEqual(handle.read(), text, name)
        paths = [os.path.join(SAMPLES, n) for n in ("good.srt", "good.vtt", "dropped.vtt", "shifted.vtt")]
        for argv, code in ((paths[:2], 0), ([paths[0], paths[2]], 1), ([paths[0], paths[3]], 1), (["--tolerance-ms", "100", paths[0], paths[3]], 0)):
            self.assertEqual(main(argv, io.StringIO(), io.StringIO()), code, argv)


if __name__ == "__main__":
    unittest.main()
