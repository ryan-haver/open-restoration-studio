import { file, clock } from './ui.js';

import { at } from './cue-review.js';

// A moving window of the reference track. The clock also works without the envelope.
export function overview(e, v, seek) {
  const node = document.querySelector('#waveform'),
    meta = e.results.conform.waveform;
  if (!node || !meta) return () => {};
  const ctx = node.getContext('2d'),
    c = e.results.conform.clock,
    rows = e.draft.cues,
    shots = (e.draft.ranges.length ? e.draft.ranges : [{first:0, end:c.frames}])
      .map(r => [at(e,r.first), at(e,r.end)]),
    choices = Object.values(e.draft.selected);
  const zoom = document.querySelector('[name=trackSpan]');
  zoom.onchange = () => { span = Math.min(c.end, +zoom.value); repaint(); };
  let data,
    position = c.lead,
    start = 0,
    span = Math.min(c.end, 12000),
    drawId;
  const fromX = (x) => start + Math.round((span * x) / node.clientWidth);
  const repaint = () => {
    if (!data || !node.isConnected) return;
    const width = node.clientWidth;
    if (!width) return;
    const height = node.clientHeight,
      scale = window.devicePixelRatio || 1;
    if (node.width !== Math.round(width * scale) || node.height !== Math.round(height * scale)) {
      node.width = Math.round(width * scale);
      node.height = Math.round(height * scale);
    }
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, width, height);
    start = Math.max(0, Math.min(c.end - span, position - span / 2));
    const x = (t) => Math.round(((t - start) * width) / span);
    const band = (a,b,y,color) => {
      if (b <= start || a >= start+span) return;
      ctx.fillStyle = color;
      ctx.fillRect(x(a),y,Math.max(1,x(b)-x(a)-1),12);
    };
    for (const [a,b] of shots) band(a,b,16,'#658bbe');
    for (const take of choices) band(take.start/48,(take.start+take.samples)/48,height-14,'#ff9f83');
    for (const row of rows) {
      if (row.out <= start) continue;
      if (row.in >= start + span) break;
      band(row.in,row.out,height-30,position >= row.in && position < row.out ? '#fff0a3' : '#b4884f');
    }
    ctx.font = '10px system-ui';
    const step = width > 400 ? 2000 : 4000;
    for (let tick = Math.ceil(start / step) * step; tick < start + span; tick += step) {
      ctx.fillStyle = '#a3adbc';
      ctx.fillText(clock(tick).slice(tick >= 3600000 ? 0 : 3, 8), x(tick) + 3, 10);
      ctx.fillStyle = '#50616b';
      ctx.fillRect(x(tick), 14, 1, height - 14);
    }
    const h = (height - 64) / 2,
      center = 30 + h;
    ctx.fillStyle = '#91e4c8';
    for (let px = 0; px < width; px++) {
      const first = Math.max(0, Math.floor((fromX(px) - meta.offsetMs) / meta.stepMs));
      const end = Math.min(data.length, Math.ceil((fromX(px + 1) - meta.offsetMs) / meta.stepMs));
      let val = 0;
      for (let k = first; k < end; k++) val = Math.max(val, data[k]);
      const half = Math.max(0.5, Math.round((h * val) / 255));
      ctx.fillRect(px, center - half, 1, 2 * half);
    }
    ctx.fillStyle = '#ffe2a7';
    ctx.fillRect(Math.min(width - 2, x(position)), 12, 2, height - 12);
    node.setAttribute('aria-valuenow', position);
    node.setAttribute('aria-valuetext', clock(position));
  };
  const update = (ms) => {
    position = Math.max(0, Math.min(c.end, ms));
    if (!data) return;
    cancelAnimationFrame(drawId);
    drawId = requestAnimationFrame(repaint);
  };
  node.addEventListener('click', (ev) => seek(fromX(ev.offsetX)));
  node.addEventListener('keydown', (ev) => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const [jog,pause,play] = node.dataset.keys || 'jkl';
    if (ev.key === pause) v.pause();
    if (ev.key === play) v.play().catch(() => v.pause());
    let target;
    if (ev.key === jog) target = position - (1000 * c.fps[1]) / c.fps[0];
    if (['ArrowRight', 'ArrowLeft'].includes(ev.key))
      target =
        position + (ev.key === 'ArrowRight' ? 1 : -1) * (ev.shiftKey ? 1000 : (1000 * c.fps[1]) / c.fps[0]);
    if (ev.key === 'Home') target = c.lead;
    if (ev.key === 'End') target = c.end - (1000 * c.fps[1]) / c.fps[0];
    if (target !== undefined) {
      ev.preventDefault();
      seek(target);
    }
  });
  fetch(file('conform', 'envelope.bin', e))
    .then(async (r) => {
      if (!r.ok || !node.isConnected) return;
      const raw = new Uint8Array(await r.arrayBuffer());
      if (raw.length !== meta.count || !node.isConnected) return;
      data = raw;
      node.hidden = false;
      const resize = new ResizeObserver(() => {
        if (!node.isConnected) resize.disconnect();
        else repaint();
      });
      resize.observe(node);
      update(Math.round(v.currentTime * 1000));
    })
    .catch(() => {
      node.hidden = true;
    });
  return update;
}
