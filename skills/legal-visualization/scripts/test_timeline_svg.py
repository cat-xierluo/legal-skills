import json
from pathlib import Path
import unicodedata
import unittest
from xml.etree import ElementTree as ET

from scripts.render_timeline_svg import REGISTRY, TimelineError, render


def conservative_width(value, size):
    total = 0.0
    for char in value:
        code = ord(char)
        if code > 0x2E7F or unicodedata.east_asian_width(char) in ("W", "F", "A"):
            factor = 1.0
        elif char.isupper():
            factor = 0.97
        elif char.islower():
            factor = 0.95
        elif char.isdigit():
            factor = 0.65
        elif char.isspace():
            factor = 0.35
        else:
            factor = 0.65
        total += factor * size
    return total


class TimelineSvgTest(unittest.TestCase):
    def setUp(self):
        self.registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
        self.examples = Path(__file__).resolve().parents[1] / "assets/examples/litigation"

    def load(self, name):
        return json.loads((self.examples / f"{name}.json").read_text(encoding="utf-8"))

    def svg(self, name, **options):
        return ET.fromstring(render(self.load(name), self.registry, **options))

    def test_same_input_renders_identically(self):
        first = render(self.load("timeline-dated"), self.registry)
        second = render(self.load("timeline-dated"), self.registry)
        self.assertEqual(first, second)

    def test_dated_events_are_date_ordered_and_spaced(self):
        svg = self.svg("timeline-dated")
        circles = [float(node.get("cx")) for node in svg.findall(".//{*}circle")]
        self.assertEqual(circles, sorted(circles))
        self.assertTrue(all(b - a > 1 for a, b in zip(circles, circles[1:])))

    def test_event_cards_do_not_overlap(self):
        svg = self.svg("timeline-dated")
        cards = [
            (
                float(node.get("x")),
                float(node.get("y")),
                float(node.get("x")) + float(node.get("width")),
                float(node.get("y")) + float(node.get("height")),
            )
            for node in svg.findall(".//{*}g[@data-role='event']/{*}rect")
        ]
        self.assertEqual(len(cards), 5)
        for index, first in enumerate(cards):
            for second in cards[index + 1 :]:
                separated = (
                    first[2] <= second[0]
                    or second[2] <= first[0]
                    or first[3] <= second[1]
                    or second[3] <= first[1]
                )
                self.assertTrue(separated, f"卡片重叠：{first} / {second}")

    def test_emphasis_is_used_once(self):
        svg = self.svg("timeline-dated")
        accent = self.registry["visual_language"]["color"]["accent"]
        emphasized = [
            node
            for node in svg.iter()
            if node.get("fill") == accent or node.get("stroke") == accent
        ]
        self.assertTrue(emphasized)
        event_groups = [
            group
            for group in svg.findall(".//{*}g[@data-role='event']")
            if any(node.get("fill") == accent for node in group.iter())
        ]
        self.assertEqual(len(event_groups), 1)
        self.assertEqual(event_groups[0].get("data-id"), "E2")

    def test_verbatim_labels_survive(self):
        text = "".join(self.svg("timeline-dated").itertext())
        for event in self.load("timeline-dated")["events"]:
            self.assertIn(event["date_text"], text)
            self.assertIn(event["text"], text)

    def test_qualified_event_dates_stay_visible_and_agree(self):
        for mode in ("dated", "gantt"):
            data = self.load("timeline-" + mode)
            event = data["events"][0]
            event.update(text="卖方称已交付", note="签收原件待核")
            for label in ("待核", "交付当日", event["date"] + "（待核）"):
                event["date_text"] = label
                root = ET.fromstring(render(data, self.registry, embedded=True))
                group = root.find(".//{*}g[@data-role='event'][@data-id='E1']")
                visible = "".join(node.text for node in group.findall("{*}text"))
                for text in (visible, root.findtext("{*}desc")):
                    self.assertIn(event["date"], text)
                    self.assertIn(label, text)
                    self.assertIn(event["note"], text)
            for label in ("2024-01-30（暂定）", "据称2024年1月30日", "2024-5-7（待核）",
                          "约 2024/5/7", "2024.5.7", "2024 年 5 月 7 日（待核）"):
                event["date_text"] = label
                with self.subTest(mode=mode, label=label), self.assertRaisesRegex(TimelineError, "date_text"):
                    render(data, self.registry)

    def test_dated_rejects_conflicting_full_display_date(self):
        for label in ("2023年3月8日", "2023-03-08"):
            with self.subTest(label=label):
                data = self.load("timeline-dated")
                data["events"][0]["date_text"] = label
                with self.assertRaisesRegex(TimelineError, "date_text.*date"):
                    render(data, self.registry)

    def test_dated_keeps_matching_and_free_form_display_labels(self):
        for label in ("2023年03月01日", "2023-03-01", "2023-3-1（待核）", "2023/3/1", "交付当日"):
            with self.subTest(label=label):
                data = self.load("timeline-dated")
                data["events"][0]["date_text"] = label
                svg = ET.fromstring(render(data, self.registry))
                self.assertIn(label, svg.find("{*}desc").text)

    def test_rejects_noncanonical_structured_dates(self):
        for mode, collection, field, value in (
            ("dated", "events", "date", "20230301"),
            ("dated", "events", "date", "2023-W09-3"),
            ("gantt", "periods", "start", "20230101"),
        ):
            with self.subTest(value=value):
                data = self.load("timeline-" + mode)
                data[collection][0][field] = value
                with self.assertRaisesRegex(TimelineError, "YYYY-MM-DD"):
                    render(data, self.registry)

    def test_gantt_bars_are_date_proportional(self):
        svg = self.svg("timeline-gantt")
        bars = {
            group.get("data-id"): float(group.find("{*}rect").get("width"))
            for group in svg.findall(".//{*}g[@data-role='period']")
        }
        self.assertAlmostEqual(bars["P2"] / bars["P1"], 366 / 184, places=2)
        self.assertAlmostEqual(bars["P3"] / bars["P1"], 92 / 184, places=2)

    def test_monochrome_keeps_geometry_and_emphasis(self):
        color_svg = self.svg("timeline-dated")
        mono_svg = self.svg("timeline-dated", monochrome=True)

        def geometry(svg):
            result = []
            for tag, keys in [
                ("rect", ("x", "y", "width", "height", "rx")),
                ("circle", ("cx", "cy", "r")),
                ("path", ("d", "stroke-dasharray")),
                ("text", ("x", "y", "font-size", "text-anchor")),
            ]:
                for node in svg.findall(f".//{{*}}{tag}"):
                    result.append((tag, node.text, *(node.get(key) for key in keys)))
            return result

        self.assertEqual(geometry(color_svg), geometry(mono_svg))
        self.assertTrue(
            all(
                value.lower() in {"#111111", "#ffffff", "none"}
                for node in mono_svg.iter()
                for key, value in node.attrib.items()
                if key in {"fill", "stroke"}
            )
        )
        emphasized = mono_svg.find(".//{*}g[@data-role='event'][@data-id='E2']")
        emphasized_rect = emphasized.find("{*}rect")
        self.assertEqual(
            (emphasized_rect.get("fill"), emphasized_rect.get("stroke"), emphasized_rect.get("stroke-width")),
            ("#111111", "#111111", "3"),
        )
        self.assertEqual(emphasized.findall("{*}text")[1].get("font-weight"), "700")
        normal = mono_svg.find(".//{*}g[@data-role='event'][@data-id='E1']/{*}rect")
        self.assertEqual((normal.get("fill"), normal.get("stroke-width")), ("#FFFFFF", "1.5"))

    def test_dated_vertical_overflow_is_rejected(self):
        events = [
            {"id": f"E{index}", "date": f"2024-01-{index + 1:02d}",
             "text": "用于验证纵向边界的较长事件描述，需要换成两行显示" * 2}
            for index in range(18)
        ]
        with self.assertRaises(TimelineError):
            render({"type": "timeline", "mode": "dated", "title": "溢出", "events": events}, self.registry)

    def test_gantt_can_emphasize_event(self):
        data = self.load("timeline-gantt")
        data["emphasis"] = "E1"
        svg = ET.fromstring(render(data, self.registry))
        accent = self.registry["visual_language"]["color"]["accent"]
        group = svg.find(".//{*}g[@data-role='event'][@data-id='E1']")
        self.assertTrue(any(node.get("fill") == accent for node in group.iter()))

    def test_gantt_event_labels_stay_inside_canvas(self):
        data = self.load("timeline-gantt")
        data["events"][0]["text"] = (
            "这是一个非常长的事件描述文字，用来验证甘特图事件标签会自动换行并且不会越出画布左右边界" * 2
        )
        svg = ET.fromstring(render(data, self.registry))
        width = float(svg.get("width"))
        for group in svg.findall(".//{*}g[@data-role='event']"):
            rect = group.find("{*}rect")
            self.assertGreaterEqual(float(rect.get("x")), 0)
            self.assertLessEqual(float(rect.get("x")) + float(rect.get("width")), width)

    def test_gantt_row_labels_stay_visible(self):
        svg = self.svg("timeline-gantt")
        for group in svg.findall(".//{*}g[@data-role='period']"):
            label = group.find("{*}text")
            self.assertNotEqual(label.get("fill"), "#FFFFFF")

    def test_gantt_period_label_appears_once(self):
        svg = self.svg("timeline-gantt")
        text = "".join(
            "".join(group.itertext())
            for group in svg.findall(".//{*}g[@data-role='period']")
        )
        for period in self.load("timeline-gantt")["periods"]:
            self.assertEqual(text.count(period["label"]), 1)

    def test_gantt_multiline_label_does_not_block_later_events(self):
        data = self.load("timeline-gantt")
        data["events"] = [
            {"id": "E1", "date": "2023-09-20", "text": "这是一个需要换成两行的较长事件描述文字，用来验证行分配"},
            {"id": "E2", "date": "2023-10-20", "text": "第二个事件"},
            {"id": "E3", "date": "2023-11-20", "text": "第三个事件"},
        ]
        svg = ET.fromstring(render(data, self.registry))
        self.assertEqual(len(svg.findall(".//{*}g[@data-role='event']")), 3)

    def test_dated_is_compact_for_two_events(self):
        data = {"type": "timeline", "mode": "dated", "title": "两事件", "events": [
            {"id": "E1", "date": "2024-01-01", "text": "第一件事"},
            {"id": "E2", "date": "2024-02-01", "text": "第二件事"},
        ]}
        svg = ET.fromstring(render(data, self.registry))
        self.assertLess(float(svg.get("height")), 500)

    def test_monochrome_canvas_is_monochrome(self):
        data = self.load("timeline-dated")
        data["canvas"] = "canvas"
        mono = ET.fromstring(render(data, self.registry, monochrome=True))
        self.assertTrue(
            all(
                value.lower() in {"#111111", "#ffffff", "none"}
                for node in mono.iter()
                for key, value in node.attrib.items()
                if key in {"fill", "stroke"}
            )
        )

    def test_gantt_long_period_label_wraps_inside_column(self):
        data = {
            "type": "timeline", "mode": "gantt", "title": "长标签",
            "periods": [{"id": "P1", "start": "2024-01-01", "end": "2024-03-01",
                         "label": "合同履行与争议解决及诉讼时效期间"}],
        }
        svg = ET.fromstring(render(data, self.registry))
        group = svg.find(".//{*}g[@data-role='period']")
        texts = group.findall("{*}text")
        self.assertGreater(len(texts), 1)
        for node in texts[:2]:
            self.assertEqual(float(node.get("x")), 56.0)
            self.assertLessEqual(56.0 + conservative_width(node.text, float(node.get("font-size"))), 246.0)

    def test_gantt_long_note_stays_inside_canvas(self):
        data = {
            "type": "timeline", "mode": "gantt", "title": "长注释",
            "periods": [
                {"id": "P1", "start": "2024-01-01", "end": "2024-12-31", "label": "期间"},
                {"id": "P2", "start": "2024-11-01", "end": "2024-12-31", "label": "尾段",
                 "note": "自知道权利受损之日起算并已提起诉讼与保全"},
            ],
        }
        svg = ET.fromstring(render(data, self.registry))
        width = float(svg.get("width"))
        for node in svg.findall(".//{*}g[@data-role='period']/{*}text"):
            x = float(node.get("x"))
            text_w = conservative_width(node.text, float(node.get("font-size")))
            left = x - text_w if node.get("text-anchor") == "end" else x
            self.assertGreaterEqual(left, 0)
            self.assertLessEqual(left + text_w, width)

    def test_fullwidth_punctuation_note_mask_covers_text(self):
        note = "本院于二〇二四年三月——正式立案受理"
        data = {
            "type": "timeline", "mode": "gantt", "title": "全角标点",
            "periods": [{"id": "P1", "start": "2023-01-01", "end": "2023-12-31",
                         "label": "期间", "note": note}],
            "events": [{"id": "E1", "date": "2023-05-06", "text": "事件"}],
        }
        svg = ET.fromstring(render(data, self.registry))
        group = svg.find(".//{*}g[@data-role='period']")
        widths = [float(node.get("width")) for node in group.findall("{*}rect")]
        self.assertTrue(any(width >= conservative_width(note, 13) for width in widths))
        note_node = next(node for node in group.findall("{*}text") if node.text == note)
        mask = list(group)[list(group).index(note_node) - 1]
        self.assertEqual(mask.get("data-role"), "note-mask")
        self.assertLessEqual(float(mask.get("x")), float(note_node.get("x")))
        self.assertGreaterEqual(float(mask.get("x")) + float(mask.get("width")),
                                float(note_node.get("x")) + conservative_width(note, 13))
        guide = svg.find(".//{*}path[@data-role='event-guide']")
        self.assertLess(list(svg.iter()).index(guide), list(svg.iter()).index(mask))
        guide_x = float(guide.get("d").split()[0][1:])
        self.assertLess(float(mask.get("x")), guide_x)
        self.assertGreater(float(mask.get("x")) + float(mask.get("width")), guide_x)

    def test_long_date_text_is_rejected(self):
        with self.assertRaisesRegex(TimelineError, "date_text"):
            render({
                "type": "timeline", "mode": "dated", "title": "长日期",
                "events": [{"id": "E1", "date": "2024-01-01",
                            "date_text": "二零二四年一月一日（这是一个非常长的自定义日期文本）",
                            "text": "事件"}],
            }, self.registry)

    def test_ascii_text_wraps_inside_card(self):
        data = {
            "type": "timeline", "mode": "dated", "title": "ASCII",
            "events": [{"id": "E1", "date": "2024-01-01",
                        "text": "WWWMMMMWWWWMMMMWW"}],
        }
        svg = ET.fromstring(render(data, self.registry))
        group = svg.find(".//{*}g[@data-role='event']")
        card = group.find("{*}rect")
        right_edge = float(card.get("x")) + float(card.get("width"))
        for node in group.findall("{*}text"):
            right = float(node.get("x")) + conservative_width(node.text, float(node.get("font-size")))
            self.assertLessEqual(right, right_edge)

    def test_long_title_and_subtitle_are_rejected(self):
        with self.assertRaisesRegex(TimelineError, "标题过长"):
            render({
                "type": "timeline", "mode": "dated", "title": "这是一个非常长的标题" * 6,
                "events": [{"id": "E1", "date": "2024-01-01", "text": "事件"}],
            }, self.registry)
        with self.assertRaisesRegex(TimelineError, "标题过长"):
            render({
                "type": "timeline", "mode": "dated", "title": "W" * 39,
                "events": [{"id": "E1", "date": "2024-01-01", "text": "事件"}],
            }, self.registry)
        with self.assertRaisesRegex(TimelineError, "副标题过长"):
            render({
                "type": "timeline", "mode": "dated", "title": "标题",
                "subtitle": "这是一个非常长的副标题" * 6,
                "events": [{"id": "E1", "date": "2024-01-01", "text": "事件"}],
            }, self.registry)

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(TimelineError):
            render({"type": "timeline", "mode": "dated", "title": "缺日期",
                    "events": [{"id": "E1", "text": "无日期"}]}, self.registry)
        with self.assertRaises(TimelineError):
            render({"type": "timeline", "mode": "dated", "title": "错强调", "emphasis": "NOPE",
                    "events": [{"id": "E1", "date": "2024-01-01", "text": "事件"}]}, self.registry)
        with self.assertRaises(TimelineError):
            render({"type": "timeline", "mode": "dated", "title": "混期间", "events": [
                {"id": "E1", "date": "2024-01-01", "text": "事件"}],
                "periods": [{"id": "P1", "start": "2024-01-01", "end": "2024-02-01", "label": "期间"}]}, self.registry)
        with self.assertRaises(TimelineError):
            render({"type": "timeline", "mode": "gantt", "title": "空期间", "periods": []}, self.registry)
        with self.assertRaises(TimelineError):
            render({"type": "timeline", "mode": "dated", "title": "坏元素", "events": ["E1"]}, self.registry)
        with self.assertRaises(TimelineError):
            render({"type": "timeline", "mode": "dated", "title": "坏副标题", "subtitle": 1,
                    "events": [{"id": "E1", "date": "2024-01-01", "text": "事件"}]}, self.registry)

    def test_gantt_shows_calendar_label_once_and_keeps_qualifications(self):
        data = self.load("timeline-gantt")
        event = data["events"][0]
        for options in ({}, {"embedded": True}, {"screen": True}, {"monochrome": True}):
            with self.subTest(options=options):
                svg = ET.fromstring(render(data, self.registry, **options))
                group = svg.find(".//{*}g[@data-role='event'][@data-id='E1']")
                visible = "".join(node.text or "" for node in group.findall("{*}text"))
                self.assertIn(event["date_text"], visible)
                self.assertNotIn(event["date"], visible)
                self.assertIn(event["note"], visible)
                self.assertIn(event["note"], svg.findtext("{*}desc"))

    def test_gantt_facts_and_accessible_description(self):
        data = {
            "type": "timeline", "mode": "gantt", "title": "合成标题", "subtitle": "副标题",
            "source": "来源 E07 待核",
            "periods": [{"id": 'P"&<', "start": "2024-01-01", "end": "2024-12-31",
                         "label": "期间", "note": "期限待核"}],
            "events": [{"id": 'E"&<', "date": "2024-05-06", "date_text": "五月初六（待核）",
                        "text": "收到通知", "note": "E07 第4页待核"}],
        }
        svg = ET.fromstring(render(data, self.registry, screen=True))
        event = svg.find(".//{*}g[@data-role='event']")
        period = svg.find(".//{*}g[@data-role='period']")
        self.assertEqual(event.get("data-id"), 'E"&<')
        self.assertEqual(period.get("data-id"), 'P"&<')
        event_text = "".join(event.itertext())
        period_text = "".join(period.itertext())
        description = svg.find("{*}desc").text
        for value in ("2024-05-06", "五月初六（待核）", "收到通知", "E07 第4页待核"):
            self.assertIn(value, event_text)
            self.assertIn(value, description)
        for value in ("2024-01-01", "2024-12-31", "期限待核"):
            self.assertIn(value, period_text)
            self.assertIn(value, description)
        self.assertIn(data["source"], description)
        self.assertIn(data["source"], "".join(svg.itertext()))
        for label in ("2024-05-07", "2024年5月7日"):
            data["events"][0]["date_text"] = label
            with self.subTest(label=label), self.assertRaisesRegex(TimelineError, "date_text.*date"):
                render(data, self.registry)

    def test_embedded_screen_and_monochrome(self):
        data = self.load("timeline-gantt")
        data["subtitle"] = "合成副标题"
        normal = ET.fromstring(render(data, self.registry, screen=True))
        embedded = ET.fromstring(render(data, self.registry, embedded=True, screen=True))
        monochrome = ET.fromstring(render(data, self.registry, screen=True, monochrome=True))
        colors = self.registry["visual_language"]["color"]
        self.assertEqual(normal.find("{*}rect").get("fill"), colors["canvas"])
        self.assertEqual(monochrome.find("{*}rect").get("fill"), "#FFFFFF")
        self.assertEqual(embedded.find("{*}title").text, data["title"])
        visible = [node.text for node in embedded.findall(".//{*}text")]
        self.assertNotIn(data["title"], visible)
        self.assertNotIn(data["subtitle"], visible)
        self.assertEqual(float(normal.get("height")) - float(embedded.get("height")), 80)
        def structure(root):
            return [(node.tag, node.text, {key: value for key, value in node.attrib.items()
                                          if key not in ("fill", "stroke")}) for node in root.iter()]
        self.assertEqual(structure(normal), structure(monochrome))
        data["source"] = "来源待核" * 200
        with self.assertRaisesRegex(TimelineError, "来源过长"):
            render(data, self.registry)

    def test_overlapping_markers_are_rejected(self):
        data = {"type": "timeline", "mode": "dated", "title": "合成标题", "events": [
            {"id": "A", "date": "2024-01-01", "text": "甲"},
            {"id": "B", "date": "2024-01-01", "text": "乙"}]}
        with self.assertRaisesRegex(TimelineError, "同日.*拆图"):
            render(data, self.registry)

    def test_registry_has_one_colour_source(self):
        self.assertNotIn("figure_style", self.registry)
        self.assertIn("ink", self.registry["visual_language"]["color"])
        self.assertIn("title", self.registry["visual_language"]["font"])


if __name__ == "__main__":
    unittest.main()
