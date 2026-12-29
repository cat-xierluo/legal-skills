"""Exercise the small workflow through its real input and output files."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import check_figure
from browser_helpers import browser_available
from svg_motion import compile_svg, preview, validate


class CheckFigureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        sample = Path(__file__).resolve().parents[1] / 'assets'
        self.svg = sample / 'demo.skeleton.svg'
        self.config = directory / 'timeline.json'
        self.config.write_bytes((sample / 'demo.timeline.json').read_bytes())
        self.out = directory / 'pass1'

    def invoke(self, *args):
        argv = ['check_figure', str(self.svg), str(self.config), '-o', str(self.out), *args]
        with patch.object(sys, 'argv', argv), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return check_figure.main()

    def test_missing_browser_keeps_publishable_file_but_marks_missing_evidence(self):
        with patch.object(check_figure, 'inspect', side_effect=RuntimeError('offline')):
            self.assertEqual(self.invoke(), 2)
        report = json.loads((self.out/'frames.json').read_text())
        self.assertEqual(report['status'], 'NOT_VERIFIED')
        final = (self.out/'figure.svg').read_bytes()
        self.assertTrue(validate(final.decode())['ok'])
        self.assertNotIn(b'data-cue', final)
        self.assertEqual(sha256(final).hexdigest(), report['svg_sha256'])
        self.assertIn('data-cue', (self.out/'preview.html').read_text())
        self.assertEqual(self.invoke(), 1)
        self.assertEqual(final, (self.out/'figure.svg').read_bytes())

    def test_numbered_objects_can_be_checked_against_a_source_count(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
               '<circle data-cue="item-1"/><g data-cue="item-2"><path/></g><rect data-cue="other-1"/></svg>')
        check_figure.check_counts(svg, ['item=2', 'other=1'])
        with self.assertRaisesRegex(ValueError, "图中已有.*item.*无需改画"):
            check_figure.check_counts(svg, ['wrong=2'])
        for count in ['item=1', 'item=3', 'item=', 'wrong=2']:
            with self.assertRaises(ValueError):
                check_figure.check_counts(svg, [count])
        with self.assertRaises(ValueError):
            check_figure.check_counts(svg.replace("item-2","item-3"), ['item=2'])

        with self.assertRaises(ValueError):
            check_figure.check_counts(svg.replace('<path/>',''), ['item=2'])
        with self.assertRaises(ValueError):
            check_figure.check_counts(svg.replace('<circle data-cue="item-1"/>',
                                                   '<defs><circle data-cue="item-1"/></defs>'), ['item=2'])

    def fixed_scene(self, content, transform=False):
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">{content}</svg>'
        track = {"target": "change", "attribute": "opacity", "keyframes": [[0, 0], [4, 1]]}
        if transform:
            track.update(attribute="transform", type="translate", keyframes=[[0, [25, 0]], [4, [0, 0]]])
        return compile_svg(svg, {"duration": 4, "tracks": [track], "loop": False})

    def test_fixed_checks_whole_reference_and_carrier_but_not_neighbours(self):
        scene = self.fixed_scene(
            '<g data-cue="whole"><g data-cue="change"><text data-cue="quote">Q</text></g>'
            '<text data-cue="source">S</text></g>', transform=True)
        check_figure.check_fixed(scene, ["source"])
        for cue in ("change", "whole", "quote"):
            with self.subTest(cue=cue), self.assertRaisesRegex(ValueError, "change.*transform"):
                check_figure.check_fixed(scene, [cue])

    def test_fixed_rejects_unknown_empty_definition_and_inherited_motion(self):
        scene = self.fixed_scene(
            '<defs><rect data-cue="hidden" width="20" height="20"/></defs>'
            '<g data-cue="empty"/><g data-cue="change"><rect data-cue="axis" width="5" height="50"/></g>')
        for cue in ("missing", "empty", "hidden", ""):
            with self.subTest(cue=cue), self.assertRaisesRegex(ValueError, "找不到"):
                check_figure.check_fixed(scene, [cue])
        with self.assertRaisesRegex(ValueError, "axis.*opacity"):
            check_figure.check_fixed(scene, ["axis"])

    def test_fixed_follows_nested_reuse_without_freezing_the_source_of_a_moving_copy(self):
        scene = self.fixed_scene(
            '<text id="q" data-cue="original">Q</text>'
            '<g id="copy" data-cue="change"><use href="#q"/></g>'
            '<use href="#copy" id="next"/><use href="#next" data-cue="mirror"/>')
        check_figure.check_fixed(scene, ["original"])
        with self.assertRaisesRegex(ValueError, "mirror.*change"):
            check_figure.check_fixed(scene, ["mirror"])

    def test_fixed_checks_parent_mask_with_animated_local_source(self):
        scene = self.fixed_scene(
            '<rect id="shape" data-cue="change" width="20" height="20" fill="white"/>'
            '<defs><mask id="m"><use xmlns:xlink="http://www.w3.org/1999/xlink" '
            'xlink:href="#shape"/></mask></defs>'
            '<g mask="url(#m)"><text data-cue="covered">Q</text></g>'
            '<text data-cue="independent">S</text>')
        check_figure.check_fixed(scene, ["independent"])
        with self.assertRaisesRegex(ValueError, "covered.*change.*opacity"):
            check_figure.check_fixed(scene, ["covered"])

    def test_fixed_cli_fails_before_output_and_records_valid_references(self):
        base = self.svg.read_text(encoding="utf-8")
        self.svg = self.out.parent / "state.svg"
        self.svg.write_text(base.replace('data-layout-id="background"', 'data-cue="paper"')
                            .replace('data-layout-id="panel"', 'data-cue="panel"'), encoding="utf-8")
        with patch.object(check_figure, "inspect", side_effect=RuntimeError("offline")) as probe:
            self.assertEqual(self.invoke("--fixed", "paper", "--fixed", "cursor"), 1)
            self.assertFalse(self.out.exists())
            probe.assert_not_called()
            self.assertEqual(self.invoke("--fixed", "paper", "--fixed", "panel"), 2)
            self.assertEqual(json.loads((self.out/"frames.json").read_text())["fixed_cues"],
                             ["paper", "panel"])

    def test_repair_note_keeps_different_problems_without_repeating_long_logs(self):
        frames = [{'width':375, 'time':t, 'errors':[{'kind':'small-text', 'id':'tiny', 'minimum':12}]}
                  for t in [0, 1.2, 2.7]]
        frames[-1]['errors'].append({'kind':'cue-outside-canvas', 'id':'last'})
        note = check_figure.repair_note({'frames':frames})
        self.assertEqual(note.count('small-text'), 1)
        self.assertIn('2.70s  cue-outside-canvas  last', note)
        self.assertFalse(check_figure.repair_note({'frames':[{'errors':[]}]}))

    def test_feedback_uses_source_labels_and_canvas_offsets(self):
        sample = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="-10 -25 150 100">'
                  '<rect data-layout-id="outer"/><text>刻度</text><text id="a">单位</text></svg>')
        labels, canvas = check_figure.source_hints(sample)
        self.assertEqual(labels, {'text-1':'刻度', 'a':'单位'})
        frame = {'width':375, 'time':1, 'cues':[{'name':'mark', 'bounds':[-30,76,5,5]}],
                 'errors':[{'kind':'overlap-candidate', 'a':'text-1','b':'a::run-1'},
                           {'kind':'cue-outside-canvas','id':'mark'}]}
        note = check_figure.repair_note({'frames':[frame]}, sample)
        for phrase in ['刻度', '单位', '向右至少 20', '向上至少 6']:
            self.assertIn(phrase, note)
        self.assertFalse(check_figure.outside_note(frame, 'missing', canvas))

    def test_suggest_translation_only_on_measured_axes(self):
        mark = {'name':'piece','bounds':[-30,10,100,20],'translate':[-45,0]}
        f = {'time':1.2,'cues':[mark]}
        note = check_figure.outside_note(f, 'piece', [0,0,300,100])
        self.assertIn("x 平移值 -45", note)
        self.assertIn("[-15, 185]", note)
        self.assertNotIn("y 平移值", note)
        del mark['translate']
        self.assertNotIn("平移值", check_figure.outside_note(f, 'piece', [0,0,300,100]))

    def test_empty_placeholder_points_to_both_source_and_track(self):
        source = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450"><text data-cue="tag"/></svg>'
        plan = {'duration': 4, 'tracks':[{'target':'tag','attribute':'opacity','keyframes':[[0,0],[4,1]]}]}
        with self.assertRaisesRegex(check_figure.Invalid, 'Empty target: tag.*轨道'):
            check_figure.compile_svg(source, plan)

    def test_same_box_counts_only_declared_visible_instances_in_the_same_group(self):
        cues = [{'name':name, 'bounds':[x,30,10,12], 'opacity':opacity}
                for name,x,opacity in [('a-1',10,1),('a-2',10,1),('a-3',10,0),
                                       ('b-1',10,1),('a-4',12,1)]]
        frame = {'time':0,'width':375,'cues':cues,'errors':[]}
        report = {'frames':[frame], 'count_checks':['a=4','b=1']}
        check_figure.check_instances(report)
        self.assertEqual([e['id'] for e in frame['errors']], ['a-1 / a-2'])
        self.assertIn('完全重合', check_figure.repair_note(report))

    def test_visual_review_includes_moving_state_not_hidden_result(self):
        frame = {'width':375, 'image':'375-01.png', 'time':1.4, 'cues':[
            {'name':'active','bounds':[8,7,3,4], 'opacity':1},
            {'name':'concealed','bounds':[1,1,2,3], 'opacity':0}]}
        note = check_figure.visual_check({'frames':[frame]})
        self.assertIn('1.40s', note)
        self.assertIn('active [8, 7, 3, 4]', note)
        self.assertNotIn('concealed', note)

    def test_bad_spline_reports_target_and_required_intervals(self):
        config = json.loads(self.config.read_text())
        track = config['tracks'][0]
        track.update(calcMode='spline', keySplines=[[0, 0, 1, 1]])
        with self.assertRaisesRegex(check_figure.Invalid, track['target'] + '.*3 required'):
            check_figure.compile_svg(self.svg.read_text(), config)

    def test_bad_frames_and_timeline_never_create_output(self):
        for second in ['-1','nan','5']:
            self.assertEqual(self.invoke('--at', second), 1)
            self.assertFalse(self.out.exists())
        self.config.write_text('{"duration":4,"duration":5,"tracks":[]}')
        self.assertEqual(self.invoke(), 1)
        self.assertFalse(self.out.exists())

    def test_automatic_frames_cover_holds_switches_changes_and_final_state(self):
        tracks = [
            {'attribute':'transform', 'keyframes':[[0,0],[1,0],[1.2,1],[1.3,1],[1.4,0],[5,0]]},
            {'attribute':'opacity', 'calcMode':'discrete', 'keyframes':[[0,1],[1.5,0],[5,0]]},
            {'attribute':'transform', 'keyframes':[[0,0],[2,0],[2.4,1],[5,1]]},
        ]
        shots = check_figure.review_times(5, None, tracks)
        self.assertIn(0, shots)
        self.assertTrue(any(1.2 <= moment <= 1.3 for moment in shots))
        self.assertTrue(any(1.45 < moment < 1.5 for moment in shots))
        self.assertTrue(any(1.5 < moment < 1.55 for moment in shots))
        self.assertTrue(any(2 < moment < 2.4 for moment in shots))
        self.assertTrue(any(2.4 < moment < 5 for moment in shots))

    def test_automatic_frames_are_bounded_and_manual_frames_are_preserved(self):
        tracks = [{'attribute':'opacity', 'keyframes':[[0,0],[moment / 100,1],[5,1]]}
                  for moment in range(1, 300)]
        shots = check_figure.review_times(5, None, tracks)
        self.assertLessEqual(len(shots), 16)
        self.assertEqual(shots[0], 0)
        self.assertTrue(any(moment > 2.99 for moment in shots))
        self.assertEqual(check_figure.review_times(5, [3.2, 0.1, 3.2], tracks), [0, 0.1, 3.2])
        self.assertEqual(check_figure.review_times(5, None, []), [0, 2.5])

    def test_uninterrupted_motion_has_a_late_frame(self):
        tracks = [{'attribute': 'opacity', 'keyframes': [[0, 0], [4, 1]]}]
        self.assertEqual(check_figure.review_times(4, None, tracks), [0, 2, 3.95])

    def test_reference_shots_follow_the_actual_action(self):
        assets = Path(__file__).resolve().parents[1] / 'assets'
        def samples(name):
            plan = check_figure.load_plan(assets / f'{name}.timeline.json')
            return check_figure.review_times(plan['duration'], None, plan['tracks'])

        review = samples('review')
        for start, end in [(1.55, 1.65), (1.74, 1.78), (1.78, 1.96), (2.05, 2.45), (2.45, 2.8), (2.8, 5)]:
            with self.subTest(start=start, end=end):
                self.assertTrue(any(start <= moment < end for moment in review))
        self.assertTrue(any(3.93 < moment < 5 for moment in samples('cadence')))

    def test_layout_findings_are_not_hidden_by_successful_compilation(self):
        frames = [{'time':1.5,'width':375,'errors':[{'kind':'small-text'}],'warnings':[]}]
        with patch.object(check_figure, 'inspect', return_value={'frames':frames}):
            self.assertEqual(self.invoke(), 2)
        report = json.loads((self.out/'frames.json').read_text())
        self.assertEqual(report['status'], 'REVIEW')
        self.assertEqual(report['frames'], frames)
        self.assertEqual((self.out/'review.txt').read_text(), report['repair_note'])


class CheckFigureBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not browser_available():
            raise unittest.SkipTest('本机无可用浏览器，实拍回归标为 NOT_VERIFIED')

    def test_fixed_hidden_on_screen_is_reported_but_axis_is_allowed(self):
        sample = Path(__file__).resolve().parents[1] / 'assets'
        plan = json.loads((sample / 'demo.timeline.json').read_text())
        source = (sample / 'demo.skeleton.svg').read_text().replace('</svg>', (
            '<rect display="none" width="50" height="10" data-cue="missing"/>'
            '<g style="opacity:0"><circle r="5" data-cue="transparent"/></g>'
            '<line x1="40" y1="330" x2="200" y2="330" stroke="black" data-cue="axis"/></svg>'))
        with tempfile.TemporaryDirectory() as tmp:
            report = check_figure.inspect(Path(tmp), preview(compile_svg(source, plan)),
                                          plan['duration'], [0])
            report["fixed_cues"] = ["missing", "transparent", "axis"]
            check_figure.check_fixed_frames(report)
            self.assertEqual({frame["width"] for frame in report["frames"]}, {375, 800})
            for frame in report["frames"]:
                self.assertEqual([e["id"] for e in frame["errors"] if e["kind"] == "fixed-cue-hidden"],
                                 ["missing", "transparent"])
            self.assertIn("固定参照", check_figure.repair_note(report))

    def test_read_frame_measures_canvas_and_time(self):
        sample = Path(__file__).resolve().parents[1] / 'assets'
        plan = json.loads((sample / 'demo.timeline.json').read_text())
        compiled = compile_svg((sample / 'demo.skeleton.svg').read_text(), plan)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            report = check_figure.inspect(folder, preview(compiled), plan['duration'], [plan['duration']])
            self.assertEqual({round(frame['width']) for frame in report['frames']}, {375, 800})
            for frame in report['frames']:
                self.assertAlmostEqual(frame['time'], plan['duration'], delta=0.06)
            self.assertEqual(len(list(folder.glob('375-*.png'))), 1)
            self.assertEqual(len(list(folder.glob('800-*.png'))), 1)


if __name__ == '__main__':
    unittest.main()
