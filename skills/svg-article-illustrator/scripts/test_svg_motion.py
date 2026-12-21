#!/usr/bin/env python3
"""Standard-library regression tests; --browser-fixture DIR builds actual DOM checks."""
import copy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from svg_motion import SVG, Invalid, compile_svg, preview, publish_svg, validate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SKELETON = ROOT.joinpath('assets/demo.skeleton.svg').read_text()
PLAN = json.loads(ROOT.joinpath('assets/demo.timeline.json').read_text())

class MotionTests(unittest.TestCase):
    def test_review_rebuild_and_feedback_sequence(self):
        assets = ROOT / 'assets'
        plan = json.loads((assets / 'review.timeline.json').read_text(encoding='utf-8'))
        output = compile_svg((assets / 'review.skeleton.svg').read_text(encoding='utf-8'), plan)
        self.assertEqual(publish_svg(output).encode(), (assets / 'visual-baseline-review.svg').read_bytes())
        stages = {track['target']: track['keyframes'] for track in plan['tracks']}
        switch = stages['changes'][1][0]
        self.assertEqual(stages['conversation'][1], [switch, 0])
        self.assertEqual(stages['files-tab'][1], [switch, 1])
        self.assertLess(stages['control'][-2][0], switch)
        self.assertLess(switch, stages['removed'][1][0])
        self.assertLess(stages['removed'][1][0], stages['added'][1][0])

    def test_published_examples_stay_playable(self):
        assets = ROOT / 'assets'
        expected = {'review', 'cadence', 'gate', 'speech', 'alignment', 'outline', 'reference', 'routing'}
        for name in expected:
            with self.subTest(name=name):
                source = (assets / f'visual-baseline-{name}.svg').read_text()
                report = validate(source)
                self.assertTrue(report['ok'], report['errors'])
                root = ET.fromstring(source)
                self.assertEqual(root.find('{*}rect').get('fill').upper(), '#F3F4F4')
                self.assertGreater(report['animations'], 0)
                if name == 'outline':
                    implied = root.find(".//{*}path[@stroke-dasharray='8 8']")
                    self.assertIsNotNone(implied.find("{*}animate[@attributeName='opacity']"))
                elif name == 'cadence':
                    self.assertIsNotNone(root.find(".//{*}animate[@attributeName='stroke-dashoffset']"))
                else:
                    self.assertTrue(root.findall('.//{*}animateTransform'))

    def test_reveal_preserves_geometry_and_static_opacity(self):
        skeleton = ROOT.joinpath('assets/cadence.skeleton.svg').read_text()
        plan = json.loads(ROOT.joinpath('assets/cadence.timeline.json').read_text())
        output = compile_svg(skeleton, plan)
        source = ET.fromstring(skeleton).find(".//{*}path[@data-cue='intervals']")
        target = ET.fromstring(output).find(".//{*}path[@data-cue='intervals']")
        self.assertEqual(target.get('d'), source.get('d'))
        self.assertEqual(target.get('opacity'), source.get('opacity'))
        self.assertEqual(target.get('stroke-dashoffset'), '100')
        clean = ET.fromstring(publish_svg(output))
        self.assertEqual(publish_svg(output).strip(), ROOT.joinpath('assets/visual-baseline-cadence.svg').read_text().strip())
        track = clean.find(".//{*}animate[@attributeName='stroke-dashoffset']")
        self.assertEqual([float(value) for value in track.get('values').split(';')],
                         [100, 100, 87.5, 75, 25, 12.5, 0, 0])
        self.assertTrue(validate(output)['ok'])

    def test_reveal_rejects_invalid_or_ineffective_tracks(self):
        path = '<path data-cue="line" d="M0 5H10" stroke="#263230" pathLength="100" stroke-dasharray="100 100"/>'
        def compile_one(shape, first=100, last=0, attribute='stroke-dashoffset'):
            skeleton = f'<svg xmlns="{SVG}" viewBox="0 0 10 10">{shape}</svg>'
            return compile_svg(skeleton, {'duration': 4, 'tracks': [
                {'target': 'line', 'attribute': attribute, 'keyframes': [[0, first], [4, last]]}]})
        output = compile_one(path)
        self.assertTrue(validate(output)['ok'])
        for bad, message in [
                (path.replace('pathLength="100"', ''), 'pathLength="100"'),
                (path.replace('pathLength="100"', 'pathLength="abc"'), 'numeric pathLength'),
                (path.replace('100 100', '1 2'), 'stroke-dasharray="100 100"'),
                (path.replace('100 100', 'abc'), 'stroke-dasharray="100 100"'),
                (path.replace('#263230', 'none'), 'visible stroke'),
                (path.replace('d="M0 5H10"', 'stroke-width="0"'), 'nonempty <path>'),
                (path.replace('/>', ' stroke-width="0"/>'), 'stroke-width > 0'),
                (path.replace('/>', ' stroke-width="2px"/>'), 'numeric stroke-width'),
                (path.replace('/>', ' stroke-opacity="0"/>'), 'stroke-opacity'),
                (path.replace('/>', ' stroke-opacity="50%"/>'), 'numeric stroke-opacity'),
                (path.replace('/>', ' style="stroke:none"/>'), 'presentation attributes'),
                ('<g data-cue="line"><path d="M0 5H10"/></g>', 'nonempty <path>')]:
            with self.subTest(shape=bad), self.assertRaisesRegex(Invalid, re.escape(message)):
                compile_one(bad)
        for bad in [-1, 101, float('inf'), True, '50%', 0]:
            with self.subTest(value=bad), self.assertRaises(Invalid):
                compile_one(path, first=bad)
        with self.assertRaises(Invalid):
            compile_one(path, attribute='stroke-width')
        for bad in ['101;0', '1;-1', '2;NaN', '50;50']:
            self.assertFalse(validate(output.replace('values="100;0"', f'values="{bad}"'))['ok'])

    def test_simple_shape_reveal_and_native_length_mapping(self):
        for shape, geometry, native_length in [
                ('line', 'x1="10" y1="20" x2="90" y2="20"', 80),
                ('rect', 'x="10" y="10" width="30" height="10"', 80)]:
            with self.subTest(shape=shape):
                source = f'<svg xmlns="{SVG}" viewBox="0 0 100 100"><{shape} data-cue="line" {geometry} fill="none" stroke="#123456" pathLength="100" stroke-dasharray="100 100"/></svg>'
                native_offsets = [native_length, native_length / 2, 0]
                normalized = [offset * 100 / native_length for offset in native_offsets]
                plan = {'duration': 4, 'tracks': [{'target': 'line', 'attribute': 'stroke-dashoffset',
                        'keyframes': [[second, offset] for second, offset in zip([0, 2, 4], normalized)]}]}
                output = compile_svg(source, plan)
                element = next(element for element in ET.fromstring(output).iter() if element.get('data-cue') == 'line')
                self.assertEqual(element.tag, f'{{{SVG}}}{shape}')
                original = next(element for element in ET.fromstring(source).iter() if element.get('data-cue') == 'line')
                self.assertEqual({key: value for key, value in element.attrib.items() if key != 'stroke-dashoffset'}, original.attrib)
                self.assertEqual(element.find(f'{{{SVG}}}animate').get('values'), '100;50;0')
                self.assertTrue(validate(output)['ok'])
                invalid_output = output.replace('pathLength="100"', 'pathLength="80"')
                self.assertFalse(validate(invalid_output)['ok'])

    def test_simple_shape_reveal_rejects_invalid_geometry(self):
        for shape in [
                '<line x1="1" y1="2" x2="1" y2="2"',
                '<line x1="10%" x2="20"',
                '<line x1="" x2="20"',
                '<rect width="0" height="10"',
                '<rect width="10" height="-1"',
                '<rect width="10px" height="10"',
                '<rect width="10" height="10" rx="-1"',
                '<rect width="10" height="10" ry=""']:
            with self.subTest(shape=shape):
                source = f'<svg xmlns="{SVG}" viewBox="0 0 100 100">{shape} data-cue="line" stroke="#123456" pathLength="100" stroke-dasharray="100 100"/></svg>'
                plan = {'duration': 4, 'tracks': [{'target': 'line', 'attribute': 'stroke-dashoffset', 'keyframes': [[0, 100], [4, 0]]}]}
                with self.assertRaises(Invalid):
                    compile_svg(source, plan)

    def test_compile_tracks_seconds_and_layers(self):
        output = compile_svg(SKELETON, PLAN)
        root = ET.fromstring(output)
        animations = [e for e in root.iter() if e.tag.endswith(('}animate', '}animateTransform'))]
        self.assertEqual(len(animations),4)
        self.assertEqual({e.get('dur') for e in animations},{'5s'})
        for actual, expected in zip([float(v) for v in animations[0].get('keyTimes').split(';')],[0,.4,.88,1]): self.assertAlmostEqual(actual,expected,places=12)
        target = next(e for e in root.iter() if e.get('data-cue')=='cursor')
        self.assertEqual(target.get('transform'),'translate(350 220)')
        self.assertEqual(target[0].get('data-motion-layer'),'translate')
        self.assertEqual(target[0].find('{'+SVG+'}g').get('data-motion-layer'),'scale')
        self.assertEqual(validate(output)['errors'],[])

    def test_bad_keytimes_and_splines(self):
        good = compile_svg(SKELETON, PLAN)
        for value in ['0;0.9;0.8;1','0;0.5;1','0;NaN;0.8;1','0;0;0.8;1','0;0.4;0.8;0.9']:
            root=ET.fromstring(good)
            a=next(e for e in root.iter() if e.tag.endswith('}animate'))
            a.set('keyTimes',value)
            self.assertFalse(validate(ET.tostring(root,encoding='unicode'))['ok'],value)
        p=copy.deepcopy(PLAN);p['tracks'][0]['calcMode']='spline';p['tracks'][0]['keySplines']=[[.4,0,.2,1]]*3
        good=compile_svg(SKELETON,p);self.assertTrue(validate(good)['ok'])
        self.assertFalse(validate(good.replace('.4 0 .2 1','2 0 0 1').replace('0.4 0 0.2 1','2 0 0 1'))['ok'])

    def test_empty_sibling_animation_and_same_layer_transform(self):
        animation='<animateTransform attributeName="transform" type="scale" values="1;2;1" keyTimes="0;.5;1" begin="0s" dur="4s" repeatCount="indefinite"/>'
        for body in [f'<text x="20" y="30">label</text><g>{animation}</g>',f'<g transform="translate(30 40)"><circle r="10"/>{animation}</g>']:
            self.assertFalse(validate(f'<svg xmlns="{SVG}" viewBox="0 0 100 100">{body}</svg>')['ok'])
        skeleton=f'<svg xmlns="{SVG}" viewBox="0 0 100 100"><g data-cue="empty"/></svg>'
        with self.assertRaises(Invalid):compile_svg(skeleton,{'duration':4,'tracks':[{'target':'empty','attribute':'opacity','keyframes':[[0,0],[4,1]]}]})

    def test_input_contract_faults(self):
        for mutate in [lambda p:p.update(typo=True),lambda p:p.update(duration=True),lambda p:p.update(duration=float('nan')),lambda p:p.update(duration=2.9),lambda p:p.update(duration=5.1),lambda p:p['tracks'][0].update(target='missing'),lambda p:p['tracks'][0].update(calcMode='linar'),lambda p:p['tracks'][0].update(keyframes=[[0,0],[2,1],[1,0],[5,0]]),lambda p:p['tracks'].append(copy.deepcopy(p['tracks'][0]))]:
            p=copy.deepcopy(PLAN);mutate(p)
            with self.assertRaises(Invalid):compile_svg(SKELETON,p)
        bad=SKELETON.replace('data-cue="busy"','data-cue="idle"')
        with self.assertRaises(Invalid):compile_svg(bad,PLAN)

    def test_resource_reference_and_xml_faults(self):
        for body in ['<image href="https://example.test/image.png"/>','<use href="data:image/svg+xml,x"/>','<rect fill="url(https://example.test/p)"/>','<rect fill="url(#missing)"/>','<g id="x"/><g id="x"/>','<use id="a" href="#a"/>','<g style="opacity:1;animation:spin 2s"/>','<script>alert(1)</script>','<rect onclick="x()"/>','<g xmlns="urn:unsupported"/>']:
            self.assertFalse(validate(f'<svg xmlns="{SVG}" viewBox="0 0 100 100">{body}</svg>')['ok'],body)
        self.assertFalse(validate('<!DOCTYPE svg [<!ENTITY x "x">]>'+SKELETON)['ok'])
        self.assertFalse(validate('<svg>')['ok'])
        self.assertFalse(validate(ROOT.joinpath('assets/layouts.svg').read_text())['ok'])
        self.assertTrue(validate(ROOT.joinpath('assets/layouts.svg').read_text(), allow_static=True)['ok'])
        self.assertTrue(validate(ROOT.joinpath('assets/animations.smil').read_text())['ok'])

    def test_css_escaped_presentation_resources(self):
        for attribute in ['fill', 'stroke']:
            for value in [r'u\72l(#missing)', r'u\72l(https://example.invalid/p.svg#paint)', r'\75rl(#missing)']:
                with self.subTest(attribute=attribute, value=value):
                    source = f'<svg xmlns="{SVG}" viewBox="0 0 100 100"><rect width="10" height="10" {attribute}="{value}"/></svg>'
                    self.assertFalse(validate(source)['ok'])
        source = f'<svg xmlns="{SVG}" viewBox="0 0 100 100"><defs><linearGradient id="paint"><stop offset="0" stop-color="#123456"/></linearGradient></defs><rect width="10" height="10" fill="url(#paint)" stroke="#123456"/></svg>'
        self.assertTrue(validate(source, allow_static=True)['ok'])

    def test_unicode_cues_and_single_run(self):
        p={'duration':4,'loop':False,'tracks':[{'target':'提示','attribute':'opacity','keyframes':[[0,1],[4,0]]}]}
        s=f'<svg xmlns="{SVG}" viewBox="0 0 100 100"><text data-cue="提示" x="10" y="30">中文 and English</text></svg>'
        out=compile_svg(s,p)
        self.assertTrue(validate(out)['ok']);self.assertIn('repeatCount="1"',out)

    def test_cli_never_clobbers_inputs_or_existing_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);(d/'s.svg').write_text(SKELETON);(d/'t.json').write_text(json.dumps(PLAN));(d/'out.svg').write_text('keep')
            command=[sys.executable,str(HERE/'svg_motion.py'),'compile',str(d/'s.svg'),str(d/'t.json'),'-o',str(d/'out.svg')]
            r=subprocess.run(command,capture_output=True,text=True);self.assertEqual(r.returncode,1);self.assertEqual((d/'out.svg').read_text(),'keep')
            r=subprocess.run(command+['--force'],capture_output=True,text=True);self.assertEqual(r.returncode,0);self.assertTrue(validate((d/'out.svg').read_text())['ok'])
            command[-1]=str(d/'s.svg');r=subprocess.run(command+['--force'],capture_output=True,text=True);self.assertEqual(r.returncode,1);self.assertEqual((d/'s.svg').read_text(),SKELETON)
            (d/'t.json').write_text('{"duration":6,"duration":7,"tracks":[]}');command[-1]=str(d/'bad.svg');r=subprocess.run(command,capture_output=True,text=True);self.assertEqual(r.returncode,1);self.assertFalse((d/'bad.svg').exists())

    def test_publish_preserves_native_svg_and_removes_only_metadata(self):
        # Add a real reference to exercise ID preservation in animated output.
        root = ET.fromstring(SKELETON)
        background = root.find(f"{{{SVG}}}rect")
        defs = ET.Element(f"{{{SVG}}}defs")
        gradient = ET.SubElement(defs, f"{{{SVG}}}linearGradient", id="publish-paint")
        ET.SubElement(gradient, f"{{{SVG}}}stop", {"offset": "0", "stop-color": "#123456"})
        root.insert(0, defs)
        background.set("fill", "url(#publish-paint)")
        skeleton = ET.tostring(root, encoding="unicode")
        compiled = compile_svg(skeleton, PLAN)
        output = publish_svg(compiled)
        before, after = ET.fromstring(compiled), ET.fromstring(output)
        def semantic_tree(root, strip_metadata=False):
            return [(e.tag, {k:v for k,v in e.attrib.items() if not (strip_metadata and k.startswith('data-'))}, e.text, e.tail) for e in root.iter()]
        self.assertEqual(semantic_tree(before, True), semantic_tree(after))
        self.assertFalse(any(k.startswith('data-') for e in after.iter() for k in e.attrib))
        animations = lambda root: [(e.tag, dict(e.attrib)) for e in root.iter() if e.tag in {f'{{{SVG}}}animate', f'{{{SVG}}}animateTransform'}]
        self.assertEqual(animations(before), animations(after))
        self.assertEqual(len(animations(after)), 4)
        self.assertEqual(after.get('viewBox'), before.get('viewBox'))
        self.assertTrue(any(e.get('id') == 'publish-paint' for e in after.iter()))
        self.assertTrue(validate(output)['ok'])
        self.assertEqual(publish_svg(output), output)
        static = ROOT.joinpath('assets/layouts.svg').read_text()
        self.assertTrue(validate(publish_svg(static, allow_static=True), allow_static=True)['ok'])

    def test_publish_cli_protection_and_invalid_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp); source = d/'compiled.svg'; target = d/'published.svg'
            compiled = compile_svg(SKELETON, PLAN); source.write_text(compiled)
            command = [sys.executable, str(HERE/'svg_motion.py'), 'publish', str(source), '-o', str(target)]
            run = lambda args: subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(run(command).returncode, 0)
            expected = target.read_text(); self.assertTrue(validate(expected)['ok'])
            target.write_text('keep'); self.assertEqual(run(command).returncode, 1); self.assertEqual(target.read_text(), 'keep')
            self.assertEqual(run(command+['--force']).returncode, 0); self.assertEqual(target.read_text(), expected)
            same_input = command[:-1]+[str(source),'--force']
            self.assertEqual(run(same_input).returncode, 1); self.assertEqual(source.read_text(), compiled)
            for invalid in [compiled.replace('keyTimes="0;', 'keyTimes="0.9;', 1), '<svg>', compiled.replace('<title', '<script', 1).replace('</title>', '</script>', 1), compiled.replace('fill="#fff"', 'fill="url(https://example.invalid/paint)"', 1), compiled.replace('fill="#fff"', r'fill="u\72l(#missing)"', 1)]:
                source.write_text(invalid); target.unlink()
                self.assertEqual(run(command).returncode, 1)
                self.assertFalse(target.exists())
                target.write_text('protected'); self.assertEqual(run(command+['--force']).returncode, 1); self.assertEqual(target.read_text(), 'protected')
            source.write_text(compiled); self.assertEqual(source.read_text(), compiled)

    def test_preview_contains_controls_but_svg_has_no_script(self):
        out=compile_svg(SKELETON,PLAN)
        self.assertFalse(any(e.tag.endswith('}script') for e in ET.fromstring(out).iter()))
        html=preview(out)
        for control in ['scrub','play','pause','reset','width','measure']:
            self.assertIn(f'id="{control}"',html)
        self.assertNotIn('<!-- SVG -->',html)
        self.assertNotIn('/* MEASURE */',html)
        self.assertIn('duration=5',html)

    def test_duration_contract_accepts_three_to_five_and_rejects_outside(self):
        skeleton=f'<svg xmlns="{SVG}" viewBox="0 0 100 100"><g data-cue="state"><rect width="20" height="20"/></g></svg>'
        for duration in (3,4,5):
            p={'duration':duration,'tracks':[{'target':'state','attribute':'opacity','keyframes':[[0,0],[duration/2,1],[duration,0]]}]}
            out=compile_svg(skeleton,p)
            self.assertEqual(validate(out)['duration'],f'{duration}s')
        for duration in (2.9,5.1):
            p={'duration':duration,'tracks':[{'target':'state','attribute':'opacity','keyframes':[[0,0],[duration/2,1],[duration,0]]}]}
            with self.assertRaises(Invalid):compile_svg(skeleton,p)
            manual=f'<svg xmlns="{SVG}" viewBox="0 0 100 100"><g><rect width="20" height="20"/><animate attributeName="opacity" values="0;1;0" keyTimes="0;.5;1" begin="0s" dur="{duration}s" repeatCount="indefinite"/></g></svg>'
            self.assertFalse(validate(manual)['ok'])

    def test_missing_duration_has_structured_validate_report(self):
        good = compile_svg(SKELETON, PLAN)
        root = ET.fromstring(good)
        animations = [e for e in root.iter() if e.tag in {f'{{{SVG}}}animate', f'{{{SVG}}}animateTransform'}]
        del animations[0].attrib['dur']
        broken = ET.tostring(root, encoding='unicode')
        report = validate(broken)
        self.assertFalse(report['ok'])
        self.assertTrue(any('dur must use seconds' in e for e in report['errors']))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'missing.svg'; path.write_text(broken)
            result = subprocess.run([sys.executable, str(HERE/'svg_motion.py'), 'validate', str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(json.loads(result.stdout)['ok'])
            self.assertEqual(result.stderr, '')

    def test_effective_animation_requires_possible_visibility_and_change(self):
        def svg(body): return f'<svg xmlns="{SVG}" viewBox="0 0 100 100">{body}</svg>'
        def anim(values='0;1;0', kind='animate', extra='attributeName="opacity"'):
            return f'<{kind} {extra} values="{values}" keyTimes="0;.5;1" begin="0s" dur="4s" repeatCount="indefinite"/>'
        def rect(animation, attrs=''):
            return f'<rect width="10" height="10" {attrs}>{animation}</rect>'
        scale = anim("1 1;1.0 1e0;1 1", "animateTransform", 'attributeName="transform" type="scale"')
        translation = anim("0 0;10 0;0 0", "animateTransform", 'attributeName="transform" type="translate"')
        for body in [rect(anim('1;1.0;1e0')), rect(anim(), 'display="none"'),
                     f'<g opacity="0">{rect(anim())}</g>', f'<g style="display:none">{rect(anim())}</g>',
                     f'<g><rect width="10" height="10"/>{scale}</g>']:
            with self.subTest(body=body):
                report = validate(svg(body))
                self.assertFalse(report['ok'], report)
                self.assertTrue(any('ineffective track' in w for w in report['warnings']))
        # A zero initial opacity animated later is not permanently hidden.
        visible = rect(anim(), 'opacity="0"')
        self.assertTrue(validate(svg(visible))['ok'])
        parent = f'<g opacity="0">{anim()}<g><rect width="10" height="10"/>{translation}</g></g>'
        self.assertTrue(validate(svg(parent))['ok'])
        hidden_parent = f'<g opacity="0">{anim("0;0.0;0e0")}<g><rect width="10" height="10"/>{translation}</g></g>'
        self.assertFalse(validate(svg(hidden_parent))['ok'])
        mixed = validate(svg(visible + rect(anim('1;1.0;1e0'), 'x="20"')))
        self.assertTrue(mixed['ok'], mixed)
        self.assertTrue(any('constant values' in w for w in mixed['warnings']))
        # A value we cannot establish as zero must not be called hidden.
        self.assertTrue(validate(svg(rect(anim(), 'style="opacity:var(--unknown)"')))['ok'])

    def test_dynamic_is_the_default_and_static_requires_explicit_exception(self):
        static=ROOT.joinpath('assets/layouts.svg').read_text()
        rejected=validate(static)
        self.assertFalse(rejected['ok'])
        self.assertTrue(any('requires at least one native SMIL' in e for e in rejected['errors']))
        allowed=validate(static,allow_static=True)
        self.assertTrue(allowed['ok'])
        self.assertEqual(allowed['delivery_mode'],'static_exception')
        dynamic=compile_svg(SKELETON,PLAN)
        self.assertTrue(validate(dynamic)['ok'])
        self.assertEqual(validate(dynamic)['delivery_mode'],'dynamic')
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'static.svg';source.write_text(static)
            command=[sys.executable,str(HERE/'svg_motion.py'),'validate',str(source)]
            self.assertEqual(subprocess.run(command,capture_output=True,text=True).returncode,1)
            self.assertEqual(subprocess.run(command+['--allow-static'],capture_output=True,text=True).returncode,0)


def browser_fixture(directory):
    directory.mkdir(parents=True,exist_ok=False)
    s=f'''<svg xmlns="{SVG}" viewBox="0 0 600 360">
    <rect width="600" height="360" fill="#F3F4F4" data-layout-id="bg" data-layout-role="background"/>
    <g data-cue="relative" transform="translate(100 120)"><rect width="16" height="16" fill="#17609a"/></g>
    <g data-cue="absolute"><rect width="16" height="16" fill="#3a8a60"/></g>
    <g data-cue="double" transform="translate(100 120)"><rect width="16" height="16" fill="#b33a38"/></g>
    <text x="24" y="40" font-size="24">蓝：相对位移；绿：绝对坐标；红：重复定位反例</text>
    </svg>'''
    p={'duration':4,'tracks':[
    {'target':'relative','attribute':'transform','type':'translate','keyframes':[[0,'0 0'],[2,'10 20'],[4,'0 0']]},
    {'target':'absolute','attribute':'transform','type':'translate','keyframes':[[0,'100 120'],[2,'110 140'],[4,'100 120']]},
    {'target':'double','attribute':'transform','type':'translate','keyframes':[[0,'100 120'],[2,'110 140'],[4,'100 120']]}]}
    out=compile_svg(s,p)
    (directory/'skeleton.svg').write_text(s);(directory/'timeline.json').write_text(json.dumps(p));(directory/'compiled.svg').write_text(out)
    checks=HERE.joinpath('browser_checks.js').read_text()
    (directory/'preview.html').write_text(preview(out).replace('</html>','<script>'+checks+'</script></html>'))
    print(json.dumps({'fixture':str(directory/'preview.html')}))

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--browser-fixture':browser_fixture(Path(sys.argv[2]))
    else:unittest.main()
