#!/usr/bin/env python3
"""语义骨架与 VoiceAnchor 复刻门禁回归。"""

from __future__ import annotations

import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets" / "stability"
SEMANTIC_GATE = ROOT / "scripts" / "semantic_repetition_gate.py"
VOICE_GATE = ROOT / "scripts" / "voice_anchor_copy_gate.py"


class SemanticGateCase(unittest.TestCase):
    def run_case(
        self,
        fixture: str,
        maximum: int,
        expected: int,
        *,
        max_per_section: int = 2,
        max_final_section: int = 1,
        max_adjacent: int = 1,
    ) -> dict[str, object]:
        result = subprocess.run(
            [
                sys.executable, "-B", "-S",
                str(SEMANTIC_GATE),
                "--file",
                str(ASSETS / fixture),
                "--max-count",
                str(maximum),
                "--max-per-section",
                str(max_per_section),
                "--max-final-section",
                str(max_final_section),
                "--max-adjacent",
                str(max_adjacent),
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, expected, msg=result.stderr or result.stdout)
        return json.loads(result.stdout)


class SemanticRepetitionTests(SemanticGateCase):
    def test_lexically_varied_skeleton_is_blocked(self) -> None:
        output = self.run_case("semantic-capability-repeated.md", 2, 3)
        self.assertEqual(
            output["failed_constraint_ids"],
            ["NO-REPEATED-CAPABILITY-BOUNDARY-SKELETON"],
        )
        self.assertEqual(output["candidate_count"], 3)

    def test_single_functional_boundary_passes(self) -> None:
        output = self.run_case("semantic-capability-functional.md", 2, 0)
        self.assertEqual(
            output["passed_constraint_ids"],
            ["NO-REPEATED-CAPABILITY-BOUNDARY-SKELETON"],
        )

    def test_implicit_surface_task_skeleton_is_blocked(self) -> None:
        output = self.run_case("semantic-capability-implicit.md", 12, 3)
        self.assertEqual(output["candidate_count"], 3)

    def test_distributed_implicit_skeletons_are_blocked(self) -> None:
        output = self.run_case("semantic-capability-distributed.md", 5, 3)
        self.assertEqual(output["candidate_count"], 6)

    def test_evasive_boundary_phrasing_is_blocked(self) -> None:
        output = self.run_case("semantic-capability-evasion.md", 3, 3)
        self.assertEqual(output["candidate_count"], 10)

    def test_functional_navigation_candidates_are_reported_but_not_hard_counted(self) -> None:
        output = self.run_case(
            "semantic-capability-functional-navigation.md",
            1,
            0,
            max_per_section=1,
        )
        self.assertEqual(output["candidate_count"], 5)
        self.assertEqual(output["counted_candidate_count"], 0)
        self.assertEqual(output["functional_navigation_candidate_count"], 5)


class FinalSectionTests(SemanticGateCase):
    hit = "工具能起草条款，但需要律师复核。"
    other = "签收日期以回执为准。"

    def check_body(self, *paragraphs: str, reasons=()):
        with tempfile.TemporaryDirectory(dir=SEMANTIC_GATE.parent) as tmp:
            path = Path(tmp) / "body.md"
            path.write_bytes("\n\n".join(paragraphs).encode("utf-8"))
            output = self.run_case(str(path), 6, 3 if reasons else 0)
        self.assertEqual(output["failure_reasons"], list(reasons))
        return output

    def test_single_hit_and_independent_mechanism(self):
        output = self.check_body("## 结语", self.hit, self.other)
        self.assertEqual(output["final_section_count"], 1)

    def test_one_section_spaced_hits(self):
        output = self.check_body("## 结语", self.hit, self.other, self.hit,
                                 reasons=("final_section_repetition",))
        self.assertEqual(output["final_section_count"], 2)

    def test_unheaded_and_trailing_empty_heading(self):
        output = self.check_body(self.hit, self.other, self.hit, "## 空节",
                                 reasons=("final_section_repetition",))
        self.assertEqual(output["final_section"], "<document>")

    def test_unheaded_body(self):
        output = self.check_body(self.hit, self.other, self.hit, reasons=("final_section_repetition",))
        self.assertEqual(output["final_section_count"], 2)

    def test_hashtag_does_not_start_a_section(self):
        self.check_body(self.hit, "#办案笔记", self.hit, reasons=("final_section_repetition",))

    def test_repeated_heading_is_last(self):
        output = self.check_body("## 甲", self.other, "## 乙", self.other, "## 甲",
                                 self.hit, self.other, self.hit, reasons=("final_section_repetition",))
        self.assertEqual(output["final_section_count"], 2)

    def test_repeated_headings_do_not_share_limits(self):
        output = self.check_body("## 甲", self.hit, self.other, self.hit, "## 甲", self.hit)
        self.assertEqual(sorted(output["section_counts"].values()), [1, 2])
        self.assertEqual(output["final_section_count"], 1)

    def test_short_marker_preserves_final_limit(self):
        for inner in ("``", "```"):
            with self.subTest(inner=inner):
                block = f"````\n{inner}\n````"
                output = self.check_body("## 复核", self.hit, self.other, block, self.hit,
                                         reasons=("final_section_repetition",))
                self.assertEqual(output["final_section"], "## 复核")
                self.assertEqual(output["final_section_count"], 2)
                self.assertEqual([item["line"] for item in output["findings"]], [3, 11])

    def test_short_marker_preserves_repeated_final_heading(self):
        for inner in ("``", "```"):
            with self.subTest(inner=inner):
                block = f"````\n{inner}\n````"
                output = self.check_body("## 复核", self.hit, "## 存放", self.other,
                                         block, "## 复核", self.hit)
                self.assertEqual(output["final_section"], "L13 ## 复核")
                self.assertEqual(output["final_section_count"], 1)
                self.assertEqual(output["section_counts"], {"## 复核": 1, "L13 ## 复核": 1})
                self.assertEqual([item["line"] for item in output["findings"]], [3, 15])

    def test_only_valid_closer_ends_fence(self):
        for opening, invalid, closing in (
            ("   ```text", "~~~", " ```` \t"),
            ("~~~ `示例`", "```", "   ~~~"),
            ("~~~~", "~~~", "~~~~~"),
            ("```", "```` text", "```"),
            ("~~~", "~~~text", "~~~\t"),
            ("```", "    ```", "```"),
            ("~~~", "\t~~~", "~~~"),
        ):
            with self.subTest(opening=opening, invalid=invalid, closing=closing):
                block = f"{opening}\n{self.hit}\n{invalid}\n## 末节\n{self.hit}\n{closing}"
                output = self.check_body("## 开头", self.other, block, "## 末节", self.other)
                self.assertEqual(output["findings"], [])
                self.assertEqual(output["final_section"], "## 末节")

    def test_form_feed_before_fence_info_preserves_final_section(self):
        for eol in ("\n", "\r\n", "\r"):
            for sep in ("\t", "\f"):
                prefix = ["## 甲", "工具能写，但需人判断。", "", "纸盒。",
                          "````", "```", f"````{sep}示例", "````"]
                tail = ["系统能列，但需人复核。", ""]
                with self.subTest(eol=eol, sep=sep, repeated=False):
                    output = self.check_body(eol.join(prefix + tail),
                                             reasons=("final_section_repetition",))
                    self.assertEqual(output["final_section"], "## 甲")
                    self.assertEqual(output["final_section_count"], 2)
                    self.assertEqual([item["line"] for item in output["findings"]], [2, 9])
                with self.subTest(eol=eol, sep=sep, repeated=True):
                    output = self.check_body(eol.join(prefix + ["## 甲"] + tail))
                    self.assertEqual(output["final_section"], "L9 ## 甲")
                    self.assertEqual(output["final_section_count"], 1)
                    self.assertEqual([item["line"] for item in output["findings"]], [2, 10])

    def test_only_markdown_line_endings_split_lines(self):
        # 直接传原始字符串，避免文件读取时自动把 CRLF 和 CR 转成 LF。
        parse = runpy.run_path(str(SEMANTIC_GATE))["markdown_paragraphs"]
        for eol in ("\n", "\r\n", "\r"):
            for sep in ("\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"):
                with self.subTest(eol=eol, sep=sep):
                    body = f"甲{sep}乙"
                    text = eol.join(["~~~", f"~~~{sep}说明", "~~~~", body, "## 末节", "丙"])
                    self.assertEqual(parse(text), [(4, "<document>", body), (6, "## 末节", "丙")])

    def test_invalid_opener_does_not_hide_body(self):
        for line in ("    ```", "\t~~~", "```text`", "``"):
            with self.subTest(line=line):
                output = self.check_body(line, "## 末节", self.hit)
                self.assertEqual(output["final_section"], "## 末节")
                self.assertEqual(output["final_section_count"], 1)

    def test_unclosed_fence_ignores_headings_to_end(self):
        output = self.check_body("## 正文", self.other, "````", "```", "## 示例", self.hit)
        self.assertEqual(output["final_section"], "## 正文")
        self.assertEqual(output["findings"], [])

    def test_navigation_exemption_is_local(self):
        output = self.check_body("## 甲", "第一步", self.hit, "第二步", "## 甲", self.hit)
        self.assertEqual(output["functional_navigation_candidate_count"], 1)
        self.assertEqual(output["final_section_count"], 1)
        self.assertEqual(len(output["raw_section_counts"]), 2)

    def test_adjacent_limit_still_applies(self):
        self.check_body("## 甲", self.hit, self.hit, "## 乙", self.other,
                        reasons=("adjacent_repetition",))

    def test_non_final_section_limit_still_applies(self):
        self.check_body("## 甲", self.hit, self.other, self.hit, self.other, self.hit, "## 乙", self.other,
                        reasons=("section_concentration",))

    def test_document_limit_still_applies(self):
        parts = ["## 同名", self.hit] * 7
        self.check_body(*parts, reasons=("total_count",))


class VoiceAnchorCopyTests(unittest.TestCase):
    def run_case(self, source: str, final: str, expected: int) -> dict[str, object]:
        result = subprocess.run(
            [
                "python3",
                str(VOICE_GATE),
                "--source",
                str(ASSETS / source),
                "--final",
                str(ASSETS / final),
                "--sample",
                str(ASSETS / "voice-copy-sample.md"),
                "--min-chars",
                "14",
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, expected, msg=result.stderr or result.stdout)
        return json.loads(result.stdout)

    def test_new_long_overlap_is_blocked_without_echoing_phrase(self) -> None:
        output = self.run_case("voice-copy-source.md", "voice-copy-final-copied.md", 3)
        self.assertEqual(output["failed_constraint_ids"], ["NO-NEW-VOICE-ANCHOR-COPY"])
        serialized = json.dumps(output, ensure_ascii=False)
        self.assertNotIn("反复回看", serialized)

    def test_paraphrase_passes(self) -> None:
        output = self.run_case("voice-copy-source.md", "voice-copy-final-safe.md", 0)
        self.assertEqual(output["passed_constraint_ids"], ["NO-NEW-VOICE-ANCHOR-COPY"])

    def test_overlap_already_present_in_source_passes(self) -> None:
        output = self.run_case("voice-copy-source-existing.md", "voice-copy-final-existing.md", 0)
        self.assertEqual(output["passed_constraint_ids"], ["NO-NEW-VOICE-ANCHOR-COPY"])


if __name__ == "__main__":
    unittest.main()
