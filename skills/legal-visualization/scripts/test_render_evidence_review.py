import json
from pathlib import Path
import unittest

from scripts.render_evidence_review import render


EXAMPLE = Path(__file__).resolve().parents[1] / "assets/examples/litigation/evidence-review.json"


class EvidenceReviewTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(EXAMPLE.read_text(encoding="utf-8"))

    def test_same_fact_dates_from_both_sources_remain_visible(self):
        document = render(self.data)
        _, section = document.split('<section id="fact-timeline"', 1)
        timeline, records = section.split('<section id="fact-comparison"', 1)
        self.assertEqual(timeline.count('href="#fact-F01"'), 2)
        self.assertLess(timeline.index("2024-04"), timeline.index("2024-05"))
        self.assertIn('href="sources.html#page-1"', records)
        self.assertIn('href="sources.html#page-3"', records)
        self.assertIn('href="#fact-F01">F01', records.split('<section id="fact-review"')[1])

    def test_missing_record_has_a_follow_up_and_no_original_link(self):
        document = render(self.data, fragment=True)
        missing = document.split('<article id="fact-F03"', 1)[1].split("</article>")[0]
        self.assertIn("文号与原件待补", missing)
        self.assertIn("核对认定文号", missing)
        self.assertNotIn("href=", missing)
        self.assertNotIn("<html", document)

    def test_unknown_source_is_rejected(self):
        self.data["facts"][0]["records"][0]["source"] = "E99"
        with self.assertRaisesRegex(ValueError, "来源编号或状态无效"):
            render(self.data)

    def test_bad_link_or_impossible_date_is_rejected(self):
        self.data["sources"][0]["href"] = "https://example.com/"
        with self.assertRaisesRegex(ValueError, "本地相对链接"):
            render(self.data)
        self.data["sources"][0]["href"] = "sources.html#page-1"
        self.data["facts"][0]["records"][0]["date"] = "2024-02-31"
        with self.assertRaises(ValueError):
            render(self.data)

    def test_model_text_is_escaped(self):
        self.data["facts"][0]["title"] = "<script>unsafe</script>"
        document = render(self.data)
        self.assertNotIn("<script>", document)
        self.assertIn("&lt;script&gt;unsafe", document)

    def test_date_scope_is_visible_and_optional_for_existing_records(self):
        for fragment in (False, True):
            document = render(self.data, fragment=fragment)
            self.assertIn("状态基准日 <time>2024-05-31</time>", document)
            self.assertIn("材料截止日 <time>2024-06-12</time>", document)
        del self.data["as_of"], self.data["materials_through"]
        self.assertNotIn("状态基准日", render(self.data))

    def test_incomplete_or_reversed_date_scope_is_rejected(self):
        self.data["materials_through"] = "2024-04-01"
        with self.assertRaisesRegex(ValueError, "早于或等于"):
            render(self.data)
        self.data["materials_through"] = "2024-06"
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            render(self.data)
        del self.data["materials_through"]
        with self.assertRaisesRegex(ValueError, "同时提供"):
            render(self.data)
