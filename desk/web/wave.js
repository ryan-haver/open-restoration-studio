import { file, clock, toast } from './ui.js';

import { at, containingFrame } from './cue-review.js';

// Negative playback rates are unavailable in some browsers. Keep the decoder paused,
// queue one seek at a time and catch up to the rational clock after a slow decode.
export function bindTransport(e, node, video, seek) {
  const c = e.results.conform.clock;
  const cursor = () =>
    !video.seeking && video.presented != null ? video.presented : containingFrame(e, video.currentTime);
  const go = (frame) => seek(at(e, Math.max(0, Math.min(c.frames - 1, frame))));
  let pending;
  function stop() {
    document.removeEventListener('visibilitychange', stop);
    if (pending !== undefined) cancelAnimationFrame(pending);
    pending = undefined;
  }
  function reverse() {
    video.pause();
    const beginning = performance.now(),
      origin = cursor();
    let last = origin;
    document.addEventListener('visibilitychange', stop);
    function tick(now) {
      pending = undefined;
      if (!node.isConnected || !video.paused || video.error || document.hidden) return stop();
      const elapsed = Math.max(0, now - beginning);
      const target = Math.max(0, origin - 1 - Math.floor((elapsed * c.fps[0]) / (1000 * c.fps[1])));
      if (!video.seeking && target < last) {
        go(target);
        last = target;
      }
      if (last > 0) pending = requestAnimationFrame(tick);
      else stop();
    }
    tick(beginning);
  }
  for (const name of ['blur', 'click']) node.addEventListener(name, stop);
  for (const name of ['emptied', 'error']) video.addEventListener(name, stop);
  // A queued play event can arrive after the operator has already reversed.
  video.addEventListener('play', () => {
    if (!video.paused) stop();
  });
  node.addEventListener('keydown', (ev) => {
    if (ev.defaultPrevented || ev.isComposing || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const [back, pause, play] = node.dataset.keys || 'jkl';
    const key = ev.key.toLowerCase();
    const shuttle = [back, pause, play].includes(key);
    if (!shuttle && !['home', 'end', 'arrowleft', 'arrowright', 'arrowup', 'arrowdown'].includes(key)) return;
    ev.preventDefault();
    if (shuttle && ev.repeat) return;
    stop();
    if (key === pause) video.pause();
    else if (key === play) {
      video.play().catch((error) => {
        if (error.name !== 'AbortError' && node.isConnected && video.paused && pending === undefined)
          toast('Playback unavailable.');
      });
    } else if (key === back) reverse();
    else if (key === 'home') go(0);
    else if (key === 'end') go(c.frames - 1);
    else {
      const direction = key === 'arrowleft' || key === 'arrowdown' ? -1 : 1;
      go(cursor() + direction * (ev.shiftKey ? Math.round(c.fps[0] / c.fps[1]) : 1));
    }
  });
}

// A moving window of the reference track. The clock also works without the envelope.
export function overview(e, v, seek) {
  const node = document.querySelector('#waveform'),
    meta = e.results.conform.waveform;
  if (!node) return () => {};
  const ctx = node.getContext('2d'),
    c = e.results.conform.clock,
    rows = e.draft.cues,
    shots = (e.draft.ranges.length ? e.draft.ranges : [{ first: 0, end: c.frames }]).map((r) => [
      at(e, r.first),
      at(e, r.end),
    ]),
    choices = Object.values(e.draft.selected),
    held = Object.values(e.draft.pendingTiming?.selected || {});
  const zoom = document.querySelector('[name=trackSpan]');
  zoom.onchange = () => {
    span = Math.min(c.end, +zoom.value);
    repaint();
  };
  let data,
    position = c.lead,
    start = 0,
    span = Math.min(c.end, 12000),
    drawId;
  const fromX = (x) => start + Math.round((span * x) / node.clientWidth);
  const repaint = () => {
    if (!node.isConnected) return;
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
    const band = (a, b, y, color) => {
      if (b <= start || a >= start + span) return;
      ctx.fillStyle = color;
      ctx.fillRect(x(a), y, Math.max(1, x(b) - x(a) - 1), 12);
    };
    for (const [a, b] of shots) band(a, b, 16, '#658bbe');
    for (const take of held)
      if (!choices.length) band(take.start / 48, (take.start + take.samples) / 48, height - 14, '#be9ddd');
    for (const take of choices)
      band(take.start / 48, (take.start + take.samples) / 48, height - 14, '#ff9f83');
    for (const row of rows) {
      if (row.out <= start) continue;
      if (row.in >= start + span) break;
      band(row.in, row.out, height - 30, position >= row.in && position < row.out ? '#fff0a3' : '#b4884f');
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
    if (!data) {
      ctx.fillStyle = '#a3adbc';
      ctx.fillText('No waveform', 4, center);
    }
    for (let px = 0; data && px < width; px++) {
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
    position = Math.max(c.lead, Math.min(at(e, c.frames - 1), ms));
    cancelAnimationFrame(drawId);
    drawId = requestAnimationFrame(repaint);
  };
  bindTransport(e, node, v, seek);
  node.addEventListener('click', (ev) => seek(fromX(ev.offsetX)));
  node.hidden = false;
  node.setAttribute('aria-valuemin', c.lead);
  node.setAttribute('aria-valuemax', at(e, c.frames - 1));
  const resize = new ResizeObserver(() => {
    if (!node.isConnected) resize.disconnect();
    else repaint();
  });
  resize.observe(node);
  repaint();
  if (meta) {
    fetch(file('conform', 'envelope.bin', e))
      .then(async (r) => {
        if (!r.ok || !node.isConnected) return;
        const raw = new Uint8Array(await r.arrayBuffer());
        if (raw.length !== meta.count || !node.isConnected) return;
        data = raw;
        repaint();
      })
      .catch(() => {
        // A missing audio envelope should leave the shot, caption and take tracks usable.
      });
  }
  return update;
}
