#!/usr/bin/env python3
"""Compile seconds to SMIL, validate a conservative SVG profile, build offline preview, strip authoring metadata for local handoff.
Python standard library only. See references/timeline-tools.md for the contract.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

SVG = 'http://www.w3.org/2000/svg'
XLINK = 'http://www.w3.org/1999/xlink'
ET.register_namespace('', SVG)
ET.register_namespace('xlink', XLINK)
ANIM = {'animate', 'animateTransform'}
MOTION_MIN_DURATION = 3
MOTION_MAX_DURATION = 5
DRAW = {'rect', 'circle', 'ellipse', 'line', 'polyline', 'polygon', 'path', 'text', 'use'}
TAGS = DRAW | ANIM | {'svg', 'g', 'defs', 'title', 'desc', 'tspan', 'textPath', 'clipPath', 'mask', 'marker', 'linearGradient', 'radialGradient', 'stop', 'symbol'}
ATTRS = set('pointer-events id viewBox width height x y x1 y1 x2 y2 cx cy r rx ry dx dy d points transform fill fill-opacity fill-rule stroke stroke-width stroke-opacity stroke-linecap stroke-linejoin stroke-dasharray stroke-dashoffset stroke-miterlimit opacity font-family font-size font-weight font-style text-anchor dominant-baseline alignment-baseline letter-spacing word-spacing textLength lengthAdjust pathLength preserveAspectRatio vector-effect clip-path clip-rule mask marker-start marker-mid marker-end markerWidth markerHeight markerUnits refX refY orient gradientUnits gradientTransform spreadMethod offset stop-color stop-opacity fx fy fr href role focusable style display visibility color overflow clipPathUnits maskUnits maskContentUnits startOffset attributeName values keyTimes keySplines calcMode begin dur repeatCount fill type additive'.split())
CSS = set('pointer-events display width height max-width overflow fill fill-opacity stroke stroke-width stroke-opacity stroke-linecap stroke-linejoin stroke-dasharray stroke-dashoffset opacity font-family font-size font-weight font-style text-anchor dominant-baseline letter-spacing word-spacing visibility color'.split())
ID = re.compile(r'^[A-Za-z_][A-Za-z0-9_.:-]*$')
NUM = re.compile(r'^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$')
URL = re.compile(r'url\(\s*([\'\"]?)(#[A-Za-z_][A-Za-z0-9_.:-]*)\1\s*\)', re.I)

class Invalid(ValueError):
    pass

def require(ok, msg):
    if not ok:
        raise Invalid(msg)

def number(v):
    require(not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v), f'Expected finite number, got {v!r}')
    return float(v)

def nums(v):
    require(isinstance(v, str), 'Expected numeric string')
    p = re.split(r'[\s,]+', v.strip())
    require(p and all(NUM.fullmatch(x) for x in p), f'Invalid numeric list: {v!r}')
    return [number(float(x)) for x in p]

def fmt(n):
    return format(n, '.15g')

def tag(e):
    return e.tag.rsplit('}', 1)[-1]

def parse_svg(source):
    require(not re.search(r'<!DOCTYPE|<!ENTITY|<\?xml-stylesheet', source, re.I), 'DTD, entities and stylesheet processing instructions are unsupported')
    try:
        root = ET.fromstring(source)
    except ET.ParseError as e:
        raise Invalid(f'XML: {e}') from e
    require(root.tag == f'{{{SVG}}}svg', 'Root must be <svg xmlns="http://www.w3.org/2000/svg">')
    return root

def visible_content(e):
    if tag(e) in DRAW:
        return tag(e) != 'text' or bool(''.join(e.itertext()).strip())
    if tag(e) in {'defs', 'clipPath', 'mask', 'marker', 'symbol'}:
        return False
    return any(visible_content(c) for c in e if tag(c) not in ANIM)

def number_attr(element, name, default=None):
    """Read a presentation attribute for reveal validation; missing means default."""
    value = element.get(name, default)
    if value is None or not str(value).strip():
        return None
    try:
        return number_text(str(value))
    except Invalid as exc:
        raise Invalid(f'Reveal needs numeric {name} (got {value!r})') from exc


def validate_reveal(path, values):
    shape = tag(path)
    require(shape in {'path', 'line', 'rect'},
            f'Reveal needs a nonempty <path>, <line>, or <rect>; target is <{shape}>')
    if shape == 'path':
        require(path.get('d', '').strip(), 'Reveal needs a nonempty <path>')
    elif shape == 'line':
        coordinates = [number_attr(path, name, '0') for name in ('x1', 'y1', 'x2', 'y2')]
        require(None not in coordinates and coordinates[:2] != coordinates[2:],
                'Reveal needs a nonzero line')
    else:
        for name in ('x', 'y'):
            require(number_attr(path, name, '0') is not None, f'Reveal needs numeric {name}')
        for name in ('width', 'height'):
            require((number_attr(path, name) or 0) > 0, f'Reveal needs {name} > 0')
        for name in ('rx', 'ry'):
            if name in path.attrib:
                radius = number_attr(path, name)
                require(radius is not None and radius >= 0, f'Reveal needs {name} >= 0')
    require(not path.get('style'), 'Reveal needs presentation attributes on the target, not style=""')
    require(path.get('stroke', '').strip().lower() not in {'', 'none', 'transparent'},
            'Reveal needs a visible stroke, e.g. stroke="#263230"')
    require((number_attr(path, 'stroke-width', '1') or 0) > 0, 'Reveal needs stroke-width > 0')
    opacity = number_attr(path, 'stroke-opacity', '1')
    require(opacity is not None and 0 < opacity <= 1, 'Reveal needs 0 < stroke-opacity <= 1')
    require(number_attr(path, 'pathLength') == 100, 'Reveal needs pathLength="100"')
    dasharray = (path.get('stroke-dasharray') or '').strip()
    try:
        dash = nums(dasharray)
    except Invalid as exc:
        raise Invalid('Reveal needs stroke-dasharray="100 100"') from exc
    require(dash in ([100], [100, 100]), 'Reveal needs stroke-dasharray="100 100"')
    require(all(0 <= value <= 100 for value in values), 'stroke-dashoffset outside [0,100]')


def validate(source, *, allow_static=False):
    errors, warnings = [], []
    try:
        root = parse_svg(source)
    except Invalid as e:
        return {'ok': False, 'errors': [str(e)], 'warnings': [], 'bytes': len(source.encode()), 'sha256': hashlib.sha256(source.encode()).hexdigest(), 'animations': 0, 'delivery_mode': 'dynamic_required', 'scope': 'conservative SVG/SMIL profile; no layout or platform certification'}
    ids, cues, refs, animations = {}, {}, [], []
    parents = {c: p for p in root.iter() for c in p}
    for e in root.iter():
        name = tag(e)
        label = e.get('data-cue') or e.get('id') or name
        try:
            require(e.tag.startswith('{'+SVG+'}') and name in TAGS, f'Unsupported element: {e.tag}')
            for a, value in e.attrib.items():
                local = a.rsplit('}', 1)[-1]
                require(not a.startswith('{') or a == f'{{{XLINK}}}href' or a == '{http://www.w3.org/XML/1998/namespace}space', f'Unsupported namespaced attribute: {a}')
                require(local in ATTRS or local == 'space' or local.startswith(('data-', 'aria-')), f'Unsupported attribute: {local}')
                require(not local.lower().startswith('on'), 'Event handler attributes forbidden')
                if local.startswith(('data-', 'aria-')):
                    continue
                require('\\' not in value, 'Escaped attribute/CSS values unsupported; use literal values and local #id references')
                if local == 'style':
                    require(not any(x in value for x in ('\\', '@', '/*', '*/', '<', '>')), 'Unsupported CSS syntax')
                    for declaration in value.split(';'):
                        if declaration.strip():
                            key, sep, val = declaration.partition(':')
                            require(sep and key.strip().lower() in CSS and val.strip(), f'Unsupported CSS declaration: {declaration}')
                if local == 'href':
                    require(re.fullmatch(r'#[A-Za-z_][A-Za-z0-9_.:-]*', value) is not None, 'Only local #id references allowed; external/data/file resources forbidden')
                    require(name not in ANIM, 'Animation href targeting unsupported; nest animation in its target')
                    refs.append((label, value[1:]))
                if 'url' in value.lower():
                    matches = list(URL.finditer(value))
                    require(matches and 'url' not in URL.sub('', value).lower(), f'Unsupported/external URL in {local}')
                    refs.extend((label, m.group(2)[1:]) for m in matches)
            for attr, collection in [('id', ids), ('data-cue', cues)]:
                if attr in e.attrib:
                    val = e.get(attr)
                    require(bool(val.strip()) and (attr == 'data-cue' or ID.fullmatch(val) is not None) and val not in collection, f'Invalid or duplicate {attr}: {val}')
                    collection[val] = e
            if name in ANIM:
                animations.append(e)
                p = parents.get(e)
                require(p is not None and visible_content(p), 'Empty/non-rendering animation target')
                require(not any(tag(a) in {'defs', 'clipPath', 'mask', 'marker', 'symbol'} for a in ancestors(p, parents)), 'Animation inside definitions unsupported')
                allowed = {'id', 'attributeName', 'values', 'keyTimes', 'keySplines', 'calcMode', 'begin', 'dur', 'repeatCount', 'fill', 'type', 'additive'}
                require(set(e.attrib) <= allowed, 'Unsupported animation attribute')
                require(e.get('begin') == '0s', 'Only begin="0s" supported')
                require(e.get('repeatCount') in {'1', 'indefinite'}, 'repeatCount must be 1 or indefinite')
                require(e.get('fill', 'freeze') == 'freeze', 'Only fill="freeze" supported')
                dur = e.get('dur', '')
                require(dur.endswith('s'), 'dur must use seconds')
                seconds = number_text(dur[:-1])
                require(MOTION_MIN_DURATION <= seconds <= MOTION_MAX_DURATION, f'dur must be {MOTION_MIN_DURATION}-{MOTION_MAX_DURATION} seconds for article SVG')
                mode = e.get('calcMode', 'linear')
                require(mode in {'linear', 'discrete', 'spline'}, 'Unsupported calcMode')
                values = e.get('values', '').split(';')
                times = [number_text(v) for v in e.get('keyTimes', '').split(';')]
                require(len(values) >= 2 and len(values) == len(times), 'values/keyTimes count mismatch')
                require(times[0] == 0 and times[-1] == 1 and all(0 <= x <= 1 for x in times) and all(a < b for a, b in zip(times, times[1:])), 'keyTimes must strictly increase from 0 to 1 in this profile')
                if mode == 'spline':
                    splines = e.get('keySplines', '').split(';')
                    require(len(splines) == len(values)-1, 'keySplines count mismatch')
                    for s in splines:
                        ns = nums(s)
                        require(len(ns) == 4 and all(0 <= v <= 1 for v in ns), 'keySplines must be four numbers in [0,1]')
                else:
                    require('keySplines' not in e.attrib, 'keySplines requires spline mode')
                if name == 'animate':
                    attribute = e.get('attributeName')
                    require(attribute in {'opacity', 'stroke-dashoffset'} and 'type' not in e.attrib
                            and 'additive' not in e.attrib, 'Unsupported attribute animation')
                    if attribute == 'stroke-dashoffset':
                        validate_reveal(p, [number_text(value) for value in values])
                    else:
                        require(all(0 <= number_text(v) <= 1 for v in values), 'opacity outside [0,1]')
                else:
                    typ = e.get('type')
                    require(e.get('attributeName') == 'transform' and typ in {'translate', 'scale'}, 'Only translate/scale transform supported')
                    require(tag(p) == 'g' and not p.get('transform'), 'Use separate <g> layers for static transform and animation')
                    require(e.get('additive', 'replace') == 'replace', 'Additive transforms unsupported; use nested layers')
                    vectors = [nums(v) for v in values]
                    require(all(len(v) == 2 if typ == 'translate' else len(v) in {1, 2} for v in vectors), 'Invalid transform vector dimensions')
                    require(len({len(v) for v in vectors}) == 1, 'Transform dimensions must agree')
                    if typ == 'scale':
                        require(all(x > 0 for v in vectors for x in v), 'Scale must stay positive')
                if values[0].strip() != values[-1].strip() and e.get('repeatCount') == 'indefinite':
                    warnings.append(f'{label}: loop seam differs; observe reset or hide the jump intentionally')
        except (Invalid, ValueError) as exc:
            errors.append(f'{label}: {exc}')
    for origin, ref in refs:
        if ref not in ids:
            errors.append(f'{origin}: missing reference #{ref}')
    # Local <use> recursion is unsafe for a preview and invalid as an illustration.
    def walk_use(e, stack):
        require(e not in stack, 'Recursive local <use> reference')
        stack = stack | {e}
        for c in e:
            if tag(c) not in ANIM:
                walk_use(c, stack)
        if tag(e) == 'use':
            target = ids.get((e.get('href') or e.get(f'{{{XLINK}}}href') or '')[1:])
            if target is not None:
                walk_use(target, stack)
    try:
        walk_use(root, set())
        vb = nums(root.get('viewBox', ''))
        require(len(vb) == 4 and vb[2] > 0 and vb[3] > 0, 'viewBox must have four finite numbers with positive width/height')
        for p in root.iter():
            attrs = [c.get('attributeName') for c in p if tag(c) in ANIM]
            require(len(attrs) == len(set(attrs)), 'Competing animations on one target/attribute; separate layers')
        require(len({a.get('dur') for a in animations}) <= 1 and len({a.get('repeatCount') for a in animations}) <= 1, 'All animation tracks must share duration/repeatCount')
    except (Invalid, RecursionError) as e:
        errors.append(str(e))
    if not animations and not allow_static:
        errors.append('Article SVG delivery requires at least one native SMIL animate/animateTransform track; use --allow-static only for a documented static exception')
    # Only classify cases that are provably ineffective in this supported profile.
    # Unknown CSS/layout, clipping and platform behavior remain outside this check.
    if animations and not errors:
        effective = 0
        for animation in animations:
            parent = parents[animation]
            values = animation.get('values').split(';')
            parsed = [tuple(nums(v)) for v in values]
            constant = len(set(parsed)) == 1
            hidden = False
            for node in ancestors(parent, parents):
                declarations = {}
                for part in node.get('style', '').split(';'):
                    key, sep, value = part.partition(':')
                    if sep:
                        declarations[key.strip().lower()] = value.strip().lower()
                display = declarations.get('display', node.get('display', '').strip().lower())
                if display == 'none':
                    hidden = True
                    break
                opacity = declarations.get('opacity', node.get('opacity', '').strip())
                opacity_tracks = [c for c in node if tag(c) == 'animate' and c.get('attributeName') == 'opacity']
                if opacity_tracks and 'opacity' not in declarations and all(
                        all(number_text(v) == 0 for v in c.get('values').split(';')) for c in opacity_tracks):
                    hidden = True
                    break
                if opacity and not opacity_tracks:
                    try:
                        if number_text(opacity) == 0:
                            hidden = True
                            break
                    except Invalid:
                        pass  # Unrecognized CSS value: do not infer visibility.
            reasons = (['constant values'] if constant else []) + (['permanently hidden by display/opacity'] if hidden else [])
            if reasons:
                warnings.append(f"{tag(animation)}: ineffective track ({', '.join(reasons)})")
            else:
                effective += 1
        if not effective:
            errors.append('Article SVG requires at least one potentially visible changing animation track')
    durations = sorted({e.get('dur') for e in animations if e.get('dur') is not None})
    return {'ok': not errors, 'errors': errors, 'warnings': warnings, 'bytes': len(source.encode()), 'sha256': hashlib.sha256(source.encode()).hexdigest(), 'animations': len(animations), 'duration': durations[0] if len(durations) == 1 else durations, 'delivery_mode': 'static_exception' if allow_static and not animations else 'dynamic', 'scope': 'conservative SVG/SMIL profile; layout, fonts, clipping and WeChat NOT_VERIFIED'}

def ancestors(e, parents):
    while e is not None:
        yield e
        e = parents.get(e)

def number_text(v):
    require(isinstance(v, str) and NUM.fullmatch(v.strip()) is not None, f'Invalid number: {v!r}')
    return number(float(v))

def checked(source, *, allow_static=False):
    report = validate(source, allow_static=allow_static)
    require(report['ok'], '\n'.join(report['errors']))
    return parse_svg(source)

def load_plan(path):
    """Read the same timeline format for single-step and normal builds."""
    def unique(items):
        result = {}
        for key, value in items:
            require(key not in result, f'Duplicate JSON key: {key}')
            result[key] = value
        return result

    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique)


def compile_svg(source, plan):
    root = checked(source, allow_static=True)
    require(not any(tag(e) in ANIM for e in root.iter()), 'Compiler expects a static skeleton; use the original skeleton, not prior output')
    require(isinstance(plan, dict) and set(plan) <= {'duration', 'loop', 'tracks'}, 'Unknown timeline fields')
    duration = number(plan.get('duration'))
    require(MOTION_MIN_DURATION <= duration <= MOTION_MAX_DURATION, f'duration must be {MOTION_MIN_DURATION}-{MOTION_MAX_DURATION} seconds for article SVG')
    loop = plan.get('loop', True)
    require(isinstance(loop, bool), 'loop must be boolean')
    tracks = plan.get('tracks')
    require(isinstance(tracks, list) and tracks, 'tracks must be nonempty')
    targets = {e.get('data-cue'): e for e in root.iter() if e.get('data-cue')}
    seen, inner = set(), {}
    # Validate each track before emitting the final document. Output is written only after validation.
    for track in tracks:
        require(isinstance(track, dict) and set(track) <= {'target', 'attribute', 'type', 'keyframes', 'calcMode', 'keySplines'}, 'Unknown track fields')
        cue, attr, typ = track.get('target'), track.get('attribute'), track.get('type')
        require(isinstance(cue, str) and cue in targets, f'Unknown target: {cue!r}. Match target to data-cue, not id.')
        target = targets[cue]
        require(visible_content(target), f'Empty target: {cue}. 补上实际图形或文字。若为空占位，删掉它及其轨道，保留主体动作。')
        require(attr in ('opacity', 'stroke-dashoffset') and typ is None
                or attr == 'transform' and typ in ('translate', 'scale'),
                'Supported: opacity, stroke-dashoffset, transform/translate, transform/scale')
        identity = (cue, attr, typ)
        require(identity not in seen, f'Duplicate track: {identity}')
        seen.add(identity)
        frames = track.get('keyframes')
        require(isinstance(frames, list) and len(frames) >= 2 and all(isinstance(p, list) and len(p) == 2 for p in frames), 'keyframes must contain at least two [seconds,value] pairs')
        times = [number(p[0]) for p in frames]
        require(times[0] == 0 and times[-1] == duration and all(a < b for a, b in zip(times, times[1:])), 'keyframe seconds must strictly increase from 0 to duration')
        mode = track.get('calcMode', 'linear')
        require(mode in {'linear', 'discrete', 'spline'}, 'Unsupported calcMode')
        values, scalars = [], []
        for _, value in frames:
            if attr in ('opacity', 'stroke-dashoffset'):
                scalar = number(value)
                maximum = 1 if attr == 'opacity' else 100
                require(0 <= scalar <= maximum, f'{attr} outside [0,{maximum}]')
                values.append(fmt(scalar))
                scalars.append(scalar)
            else:
                vs = nums(value) if isinstance(value, str) else [number(v) for v in value] if isinstance(value, list) else [number(value)]
                require(len(vs) == 2 if typ == 'translate' else len(vs) in {1, 2}, 'Invalid transform value dimensions')
                require(typ != 'scale' or all(v > 0 for v in vs), 'scale must be positive')
                values.append(' '.join(fmt(v) for v in vs))
        if attr == 'stroke-dashoffset':
            validate_reveal(target, scalars)
        attrs = {'attributeName': attr, 'begin': '0s', 'dur': fmt(duration)+'s', 'repeatCount': 'indefinite' if loop else '1', 'fill': 'freeze', 'calcMode': mode, 'values': ';'.join(values), 'keyTimes': ';'.join(fmt(t/duration) for t in times)}
        if mode == 'spline':
            splines = track.get('keySplines')
            require(isinstance(splines, list) and len(splines) == len(frames)-1,
                    f'{cue}: Supply one keySplines entry per interval ({len(frames)-1} required), '
                    'or omit both calcMode and keySplines for linear motion')
            attrs['keySplines'] = ';'.join(s if isinstance(s, str) else ' '.join(fmt(number(v)) for v in s) for s in splines)
        else:
            require('keySplines' not in track, 'keySplines requires spline mode')
        if attr == 'transform':
            require(tag(target) == 'g', 'Transform target must be a nonempty <g>')
            host = inner.get(cue, target)
            layer = ET.Element('{'+SVG+'}g', {'data-motion-layer': typ})
            for child in list(host):
                if tag(child) not in ANIM:
                    host.remove(child)
                    layer.append(child)
            host.append(layer)
            inner[cue] = layer
            host = layer
            attrs['type'] = typ
        else:
            host = target
            target.set(attr, values[0])
        ET.SubElement(host, '{'+SVG+'}'+('animateTransform' if attr == 'transform' else 'animate'), attrs)
        if attr == 'transform':
            host.set('data-initial-transform', f'{typ}({values[0]})')
    out = ET.tostring(root, encoding='unicode')+'\n'
    checked(out)
    return out

def publish_svg(source, *, allow_static=False):
    """Create a validated standalone SVG; local serialization only, no platform write."""
    root = checked(source, allow_static=allow_static)
    for element in root.iter():
        for attribute in list(element.attrib):
            if attribute.startswith('data-'):
                del element.attrib[attribute]
    output = ET.tostring(root, encoding='unicode')+'\n'
    checked(output, allow_static=allow_static)
    return output

def write_new(path, content, force=False):
    with Path(path).open('w' if force else 'x', encoding='utf-8') as f:
        f.write(content)

def preview(source, *, allow_static=False):
    root = checked(source, allow_static=allow_static)
    duration = max((number_text(e.get('dur')[:-1]) for e in root.iter() if tag(e) in ANIM), default=1)
    script = Path(__file__).with_name('measure_layout.js').read_text(encoding='utf-8')
    template = Path(__file__).parent.parent.joinpath('assets', 'preview.html').read_text(encoding='utf-8')
    return template.replace('<!-- SVG -->', ET.tostring(root, encoding='unicode')).replace('/* MEASURE */', script).replace('/* DURATION */ 1', fmt(duration))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='cmd', required=True)
    for cmd in ('compile', 'validate', 'preview', 'publish'):
        p = subs.add_parser(cmd)
        p.add_argument('svg', type=Path)
        if cmd == 'compile':
            p.add_argument('timeline', type=Path)
        if cmd != 'validate':
            p.add_argument('-o', '--output', type=Path, required=True)
            p.add_argument('--force', action='store_true', help='Explicitly allow replacing output')
        if cmd != 'compile':
            p.add_argument('--allow-static', action='store_true', help='Permit a documented static SVG exception')
    args = parser.parse_args()
    try:
        source = args.svg.read_text(encoding='utf-8')
        if args.cmd == 'validate':
            report = validate(source, allow_static=args.allow_static)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report['ok'] else 1
        require(args.output.resolve() != args.svg.resolve(), 'Output must differ from input SVG')
        if args.cmd == 'compile':
            require(args.output.resolve() != args.timeline.resolve(), 'Output must differ from timeline')
            output = compile_svg(source, load_plan(args.timeline))
        elif args.cmd == 'publish':
            output = publish_svg(source, allow_static=args.allow_static)
        else:
            output = preview(source, allow_static=args.allow_static)
        write_new(args.output, output, args.force)
        print(json.dumps({'ok': True, 'output': str(args.output), 'bytes': len(output.encode())}, ensure_ascii=False))
        return 0
    except (Invalid, OSError, ValueError, TypeError, OverflowError, RecursionError) as e:
        print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False), file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
