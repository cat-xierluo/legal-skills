// Browser measurements for check_states. All points and boxes below use
// viewport CSS pixels. Never treat an id, element order or a cue as a link.
function measureBindings(svg, labels, spec) {
  const byId = id => document.getElementById(id);
  const find = ids => labels.filter(l => ids.includes(l.id));
  const visible = (node, paint) => {
    if (!node || node.closest('defs,clipPath,marker,mask,symbol')) return false;
    const css = getComputedStyle(node);
    const alpha = css[paint].match(/^rgba\(.+,\s*([\d.]+)\)$/);
    return css[paint] !== 'none' && (svgElementOpacity(node, svg) ?? 0) *
      Number(css[paint+'Opacity']) * (alpha ? Number(alpha[1]) : 1) > .05;
  };
  // <use> instances paint a shadow tree. Querying only the source paths
  // could turn an extra connector into a false pass for an empty pair list.
  const boundIds = (spec.anchors || []).flat().concat(
    (spec.backing || []).flatMap(b => b.ids.concat(b.markers)));
  const references = new Set();
  for (const instance of svg.querySelectorAll('use')) {
    if (instance.closest('defs,clipPath,marker,mask,symbol')) continue;
    const rect = instance.getBoundingClientRect();
    const alpha = svgElementOpacity(instance, svg);
    if ((!rect.width && !rect.height) || (alpha !== null && alpha <= .05)) continue;
    references.add(instance.href.baseVal);
  }
  // Follow nested references once, including groups inside definitions.
  for (const ref of references) {
    const source = byId(ref.slice(1));
    if (!source) continue;
    const linked = 'path,line,polyline';
    const mayDrawLine = spec.relations && !spec.relations.group &&
      (source.matches(linked) || source.querySelector(linked));
    if (mayDrawLine || boundIds.some(id => source.contains(byId(id))))
      return {unverified:'use 实例可能重复候选或引入连线，请展开实例或单独核实范围'};
    if (source.localName === 'use') references.add(source.href.baseVal);
    for (const use of source.querySelectorAll('use')) references.add(use.href.baseVal);
  }
  const result = {};
  if (spec.backing) {
    result.backing = spec.backing.map(({name, ids, markers}) => {
      const rects = [], words = find(ids);
      for (const id of markers) {
        const el = byId(id);
        if (!el) continue; // paper may omit inactive alternatives
        const rect = el.localName === 'rect' ? el : el.querySelector('rect');
        if (!visible(rect, 'fill')) continue;
        const r = rect.getBoundingClientRect();
        if (!r.width || !r.height) continue;
        // The axis-aligned screen box can include empty space after rotation.
        // Map all four corners of the text box into the actual filled shape.
        const inverse = rect.getScreenCTM().inverse();
        const covers = words.length === 1 && [-1,1].every(i => [-1,1].every(j => {
          const w = words[0];
          const corner = new DOMPoint(w.x+i*w.w/2, w.y+j*w.h/2).matrixTransform(inverse);
          return rect.isPointInFill(corner);
        }));
        rects.push({id, x:r.x, y:r.y, right:r.right, bottom:r.bottom, covers});
      }
      const bound = rects.length === 1 && rects[0].covers;
      return {name, bound, rects};
    });
  }
  if (!spec.relations) return result;

  const {anchors, gap, group} = spec.relations;
  const root = group ? byId(group) : svg;
  const frame = svg.getBoundingClientRect(), screen = svg.getScreenCTM();
  const sx = Math.hypot(screen.a, screen.b), sy = Math.hypot(screen.c, screen.d);
  const boxes = [];
  spec.anchors.forEach((ids,i) => {
    const words = find(ids);
    if (words.length !== 1) return; // compare() separately reports the text error
    const {x,y,w,h} = words[0];
    boxes.push({name:anchors[i], l:x-w/2, r:x+w/2, t:y-h/2, b:y+h/2});
  });
  // A path docking between two equally plausible anchors is ambiguous.
  const near = p => boxes.filter(r => Math.hypot(
    Math.max(0, r.l-p.x, p.x-r.r)/sx,
    Math.max(0, r.t-p.y, p.y-r.b)/sy
  ) <= gap).map(r => r.name);
  const paths = [];
  for (const el of root.querySelectorAll('path,line,polyline')) {
    const css = getComputedStyle(el);
    if (!visible(el,'stroke') || !(parseFloat(css.strokeWidth) > 0)) continue;
    const length = el.getTotalLength(), matrix = el.getScreenCTM();
    if (!length || !matrix) continue;
    const at = fraction => el.getPointAtLength(fraction * length).matrixTransform(matrix);
    const start = near(at(0)), end = near(at(1));
    // Auto-discovery ignores strokes outside the anchors or local to one label.
    if (!group && ((!start.length && !end.length) ||
        (start.length===1 && end.length===1 && start[0]===end[0]))) continue;
    const id = el.id || el.localName;
    if ([css.markerStart, css.markerMid, css.markerEnd].some(m => m && m !== 'none'))
      return {unverified: id+' 的箭头方向需对照成图核实'};
    if (((el.getAttribute('d') || '').match(/m/gi) || []).length > 1)
      return {unverified: id+' 含多段独立子路径，请拆开核对'};
    let fraction = 1;
    if (css.strokeDasharray !== 'none') {
      const pattern = css.strokeDasharray.split(/[,\s]+/);
      const offset = parseFloat(css.strokeDashoffset);
      if (el.pathLength.baseVal !== 100 || ![1,2].includes(pattern.length) ||
          !pattern.every(v => v === '100px' || v === '100') ||
          !css.strokeDashoffset.endsWith('px') || !(offset>=0 && offset<=100))
        return {unverified: id+' 非连续描线，需人工核查'};
      fraction = 1-offset/100;
    }
    if (fraction <= 0) continue;
    if (!group && (!start.length || !end.length))
      return {unverified: id+' 只有一端接近候选文字，请核对悬空线或指定独立连线组'};
    const pair = start.length===1 && end.length===1 && start[0]!==end[0] ? [start[0],end[0]] : null;
    // Sample the painted prefix, including its tip, at most one CSS pixel apart.
    const scale = Math.hypot(matrix.a,matrix.b,matrix.c,matrix.d);
    const radius = parseFloat(css.strokeWidth) / 2 *
      (css.vectorEffect === 'non-scaling-stroke' ? 1 : Math.max(Math.hypot(matrix.a,matrix.b),Math.hypot(matrix.c,matrix.d)));
    const count = Math.ceil(length * scale * fraction);
    if (!Number.isFinite(count) || count < 1 || count > 50000)
      return {unverified: id+' 连线长度或变换超出测量范围'};
    const barriers = boxes.filter(b => !pair || !pair.includes(b.name));
    const crossed = new Set();
    let outside = false;
    for (let i=0; i<=count; i++) {
      const p = at(i/count*fraction);
      if (p.x<frame.left-.5 || p.x>frame.right+.5 || p.y<frame.top-.5 || p.y>frame.bottom+.5)
        outside = true;
      for (const b of barriers) {
        if (p.x>=b.l-radius && p.x<=b.r+radius && p.y>=b.t-radius && p.y<=b.b+radius)
          crossed.add(b.name);
      }
    }
    paths.push({id, pair, start, end, partial:fraction<1, tip:near(at(fraction)),
                crossed:[...crossed], outside});
  }
  result.paths = paths;
  return result;
}
