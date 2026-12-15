#!/usr/bin/env python3
"""Prepare separate image-only reading rounds from local SVG files, in input order."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

from svg_motion import validate, parse_svg, Invalid

QUESTIONS = {
    'shape': '各行是不同画面，列从左向右依时间排列。先看到哪里？接着什么改变了？哪些连续几幅像又看了一遍？认不出来就说认不出来。只据所见描述，标出行号，不猜未见的帧。若是同题候选，先判断两张的主形排列和视线路径是否真的不同，再说哪张更清楚。可都不用。',
    'full': '逐行看实际图。你从画面读出什么关系？哪一处误导、过挤或难追踪？点出具体对象。哪些相似之处有助于比较，哪些只是重复？只说看得见的，不要补作者意图。'
}


def prepare(path):
    source = path.read_text(encoding='utf-8')
    result = validate(source, allow_static=True)
    if not result['ok']:
        raise ValueError(f"{path.name}: " + ', '.join(result['errors']))
    node = parse_svg(source)
    dims = list(map(float, node.get('viewBox', '').replace(',', ' ').split()))
    if len(dims) != 4 or not all(map(math.isfinite, dims)) or min(dims[2:]) <= 0:
        raise ValueError('需要有效的 viewBox')
    if not 0.08 <= dims[3] / dims[2] <= 4:
        raise ValueError('超长画幅请分段预览')
    sec = float(result['duration'][:-1]) if result['animations'] else 0
    return dict(svg=ET.tostring(node, encoding='unicode'), duration=sec,
                sha256=hashlib.sha256(source.encode()).hexdigest())


LAYOUT = """async ({rows, points, start, width}) => {
  document.body.replaceChildren();
  const grid=document.createElement('main');
  grid.style.cssText='display:grid;align-items:center;gap:10px;padding:8px;width:max-content;background:white;font:15px sans-serif;color:#466666;grid-template-columns:28px repeat('+points.length+','+width+'px)';
  document.body.append(grid);
  const states=[];
  for (const [i, row] of rows.entries()) {
    const number=document.createElement('span');
    number.textContent=String(start+i).padStart(2,'0');
    grid.append(number);
    for(const [j,f] of points.entries()){
      const box=document.createElement('div');
      const xml=new DOMParser().parseFromString(row.svg,'image/svg+xml');
      if(xml.querySelector('parsererror'))throw Error('SVG parse error');
      const s=document.importNode(xml.documentElement,true);
      const prefix='p'+(start+i)+'c'+j+'-';
      for (const el of [s,...s.querySelectorAll('*')]) {
        if(el.id)el.id=prefix+el.id;
        for(const a of [...el.attributes]){
          if(a.localName==='href' && a.value.startsWith('#'))a.value='#'+prefix+a.value.slice(1);
          if(a.name==='aria-labelledby'||a.name==='aria-describedby')a.value=a.value.split(/ +/).map(k=>prefix+k).join(' ');
          a.value=a.value.replace(/url\\(\\s*['"]?#([^)'"]+)['"]?\\s*\\)/g,(_,id)=>'url(#'+prefix+id.trim()+')');
        }
      }
      for (const [key,val] of Object.entries({width:'100%',height:'auto',display:'block','max-width':'none'}))
        s.style.setProperty(key,val,'important');
      box.append(s);grid.append(box);states.push([s,row.duration*f]);
    }
  }
  await document.fonts.ready;
  for(const [s,t] of states){s.pauseAnimations();s.setCurrentTime(t)}
  await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
  for (const [s,t] of states){
    const a=s.getBoundingClientRect();
    if (Math.abs(a.width-width)>.6 || Math.abs(a.height-a.width*s.viewBox.baseVal.height/s.viewBox.baseVal.width)>1 ||
        Math.abs(s.getCurrentTime()-t)>.01) throw Error('unexpected size or time');
  }
}"""


def render(rows, dest, phases, width):
    from playwright.sync_api import sync_playwright, Error
    try:
        with sync_playwright() as p:
            engine = p.chromium
            opts = dict(headless=True, chromium_sandbox=True)
            if not Path(engine.executable_path).is_file():
                opts['channel'] = 'chrome'
            browser = engine.launch(**opts)
            page = browser.new_page(viewport={'width': 1800, 'height': 1100})
            page.route('**/*', lambda route: route.abort())
            page.set_content('<!doctype html><html><head><meta charset="utf-8"></head>'
                             '<body style="margin:0"></body></html>')
            for name, question in QUESTIONS.items():
                (dest/name).mkdir()
                (dest/name/'question.txt').write_text(question+'\n', encoding='utf-8')
            for start in range(0, len(rows), 3):
                page.evaluate(LAYOUT, {'rows': rows[start:start+3], 'points': phases,
                                       'start': start+1, 'width': width})
                filename = f'{start//3+1:02d}.png'
                for mode in ('shape','full'):
                    if mode == 'shape':
                        page.evaluate("""()=>{for(const e of document.querySelectorAll('text,tspan,textPath')){
                          e.style.setProperty('visibility','hidden','important')
                        }}""")
                    else:
                        page.evaluate(LAYOUT, {'rows': rows[start:start+3], 'points': phases,
                                               'start': start+1, 'width': width})
                    page.locator('main').screenshot(path=dest/mode/filename)
            browser.close()
    except Error as exc:
        raise RuntimeError(str(exc).splitlines()[0]) from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('svg', type=Path, nargs='+')
    parser.add_argument('-o', '--output', type=Path, required=True, help='新目录')
    parser.add_argument('--width', type=int, default=375, choices=(180, 330, 375))
    parser.add_argument('--phases', type=float, nargs='+', help='0 到 1 之间的取样位置，不含 1，放在输入文件后')
    args = parser.parse_args()
    try:
        if args.output.exists():
            raise ValueError('请选择未使用的目录')
        rows = [prepare(f) for f in args.svg]
        phases = args.phases or ([0, .43, .84] if any(r['duration'] for r in rows) else [0])
        if not (1 <= len(phases) <= 4 and all(0 <= v < 1 for v in phases)
                and phases == sorted(set(phases))):
            raise ValueError('抽样位置应为 1 至 4 个递增的 [0,1) 数')
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
            dest = Path(tmp)/'board'
            dest.mkdir()
            render(rows, dest, phases, args.width)
            manifest = dict(width=args.width, phases=phases, rows=[
                dict(index=i, sha256=row['sha256'], seconds=row['duration']) for i,row in enumerate(rows,1)])
            (dest/'index.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
            if args.output.exists():
                raise FileExistsError(args.output)
            dest.rename(args.output)
        print('先交 shape，保存读法后再交 full。仅生成材料，审阅未完成。')
        return 0
    except (ImportError, RuntimeError) as exc:
        print('NOT_VERIFIED', exc, file=sys.stderr)
        return 2
    except (ValueError, OSError, Invalid, RecursionError, OverflowError) as exc:
        print('生成失败', exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
