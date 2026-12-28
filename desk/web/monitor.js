import { button, clock, input, select, toast } from './ui.js';
import { at, containingFrame } from './cue-review.js';

const range = (label, name, value, min, max) =>
  input(label, name, value, `type="range" min="${min}" max="${max}"`);

export const monitor = () => `<details id="monitor" class="stack">
 <summary>Compare frames &amp; loop ranges</summary>
 <div class="stack screen">
 <div class="grid">${select('Workspace layout', 'layout', { auto: 'Balanced', picture: 'Larger picture', text: 'Larger script', stack: 'Stacked' }, 'auto')}
 ${input('Reverse, pause and play keys', 'transport', 'jkl', 'minlength="3" maxlength="3" pattern="[A-Za-z]{3}"')}</div>
 <canvas id="comparison" aria-label="Linked source and treatment detail"></canvas>
 <div class="grid">
 ${select('Compare', 'comparison', { wipe: 'Wipe', mix: 'Opacity', delta: 'Difference ×4', source: 'Source', treatment: 'Treatment' }, 'wipe')}
 ${select('Detail', 'magnify', { 1: 'Fit', 2: '2×', 4: '4×', 8: '8×' }, 1)}
 ${range('Wipe or opacity', 'amount', 50, 0, 100)}
 ${range('Horizontal position', 'panX', 50, 0, 100)}
 ${range('Vertical position', 'panY', 50, 0, 100)}
 ${select('Treatment scope', 'scopeType', { off: 'Off', histogram: 'Luma histogram', luma: 'Luma waveform', parade: 'RGB parade', vector: 'Vectorscope' }, 'off')}
 </div>
 <canvas id="scopePlot" width="512" height="180" hidden aria-label="Selected treatment scope"></canvas>
 <small id="levels"></small>
 <small>Decoded review tiles in browser RGB. Check native files for fine detail, color and clipping.</small>
 <div class="actions">${button('Full screen', 'largePreview') + button('Detach video', 'detachVideo') + button('Open comparison window', 'secondScreen')}</div>
 <div class="actions">${button('Set range start', 'loopStart') + button('Set range end', 'loopEnd') + button('Play loop', 'playLoop') + button('Stop loop', 'stopLoop')}</div>
 <output id="bounds"></output>
 <div class="actions">${input('Marker label', 'marker', '', 'maxlength="60"') + button('Add marker', 'addMarker') + button('Save range', 'rangeMarker')}</div>
 <div id="markers" class="actions"></div>
 <small>Markers stay in this tab for this picture revision. Focus the tracks for silent reverse, pause or play. Use arrows to step one frame or Shift + arrows to move about one second. Choose three distinct letters above.</small>
 </div></details>`;

export function tile(control, width, height, zoom, x, y) {
  const w = width / 2,
    h = height / (control ? 2 : 1);
  const a = w / zoom,
    b = h / zoom;
  const left = ((w - a) * x) / 100,
    top = ((h - b) * y) / 100;
  return {
    w,
    h,
    source: [left, top, a, b],
    treatment: [left + (control ? 0 : w), top + (control ? h : 0), a, b],
  };
}

export function analyze(data, width, mode) {
  const bins = new Uint32Array(512 * 180);
  let low = 255,
    high = 0,
    peak = 1;
  const dot = (x, y) => {
    const i = (179 - Math.round((179 * y) / 255)) * 512 + Math.min(511, Math.max(0, Math.floor(x)));
    peak = Math.max(peak, ++bins[i]);
  };
  for (let j = 0; j < data.length; j += 4) {
    const r = data[j],
      g = data[j + 1],
      b = data[j + 2];
    const x = ((j / 4) % width) / width;
    const l = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    low = Math.min(low, l);
    high = Math.max(high, l);
    if (mode === 'histogram') dot(Math.round(l) * 2, 255);
    if (mode === 'luma') dot(x * 512, l);
    if (mode === 'vector') dot(256 + ((b - l) / 1.8556) * 2, 127.5 + (r - l) / 1.5748);
    if (mode === 'parade') {
      dot(x * 170, r);
      dot(171 + x * 170, g);
      dot(342 + x * 170, b);
    }
  }
  return { bins, peak, low: Math.round(low), high: Math.round(high) };
}

function scope(ctx, plot, levels, mode) {
  plot.hidden = mode === 'off';
  if (plot.hidden) {
    levels.textContent = '';
    return;
  }
  const { width, height } = ctx.canvas;
  const { bins, peak, low, high } = analyze(ctx.getImageData(0, 0, width, height).data, width, mode);
  levels.textContent = 'Visible luma range ' + low + ' – ' + high + ' / 255';
  const pen = plot.getContext('2d');
  pen.fillStyle = '#101620';
  pen.fillRect(0, 0, 512, 180);
  pen.fillStyle = '#304151';
  for (let y = 0; y <= 4; ++y) pen.fillRect(0, Math.round((y * 179) / 4), 512, 1);
  pen.fillStyle = '#9aefd5';
  bins.forEach((v, i) => {
    if (!v) return;
    const x = i % 512;
    if (mode === 'histogram') pen.fillRect(x, 180, 2, -Math.ceil((v * 180) / peak));
    else {
      if (mode === 'parade') pen.fillStyle = ['#ff8980', '#8af1a8', '#8dbfff'][Math.floor(x / 171)];
      pen.globalAlpha = Math.max(0.28, Math.log1p(v) / Math.log1p(peak));
      pen.fillRect(x, Math.floor(i / 512), 1, 1);
    }
  });
  pen.globalAlpha = 1;
}

// One decoder and one audio source. The pop-up can follow the editor or inspect
// another crop of the same decoded reference while the editor stays unchanged.
let visit;
function secondViewer(box, canvas, video, control, workspace, step, repaint) {
  const child = window.open('', '_blank', 'popup,width=960,height=720');
  if (!child) throw Error('Allow a comparison window for this site.');
  const doc = child.document;
  const toggle = box.querySelector('[data-act=secondScreen]');
  const screen = doc.createElement('canvas');
  const label = doc.createElement('div');
  const position = doc.createElement('p');
  const panel = doc.createElement('div');
  const commands = doc.createElement('div');
  const status = doc.createElement('span');
  const key = workspace + '.monitor';
  doc.title = 'Studio · Comparison';
  doc.documentElement.lang = 'en';
  doc.body.style.cssText = 'margin:0;background:#090d10;color:#fff;font:1rem system-ui;display:grid;grid-template-rows:minmax(8rem,1fr) repeat(4,auto);height:100dvh;text-align:center';
  screen.style.cssText = 'object-fit:contain;width:100%;height:100%;min-width:0';
  screen.setAttribute('aria-label', 'Comparison from the subtitle editor');
  label.style.cssText = 'white-space:pre-wrap;font-size:clamp(1rem,3vw,2rem);overflow-wrap:anywhere';
  position.style.margin = '.4rem';
  panel.style.cssText = commands.style.cssText = 'display:flex;flex-wrap:wrap;justify-content:center;align-items:center;gap:.5rem;padding:.4rem';
  panel.innerHTML =
    select('Viewer detail', 'zoom', { follow: 'Follow editor', 1: 'Fit', 2: '2×', 4: '4×', 8: '8×' }, 'follow') +
    select('Viewer image', 'image', { treatment: 'Treatment', source: 'Source' }, 'treatment') +
    range('Horizontal', 'x', 50, 0, 100) +
    range('Vertical', 'y', 50, 0, 100);
  commands.innerHTML =
    button('Previous frame', 'previous') + button('Play', 'play') + button('Next frame', 'next') +
    button('Return to editor', 'editor') + button('Close comparison', 'done');
  for (const item of panel.querySelectorAll('label')) item.style.cssText = 'display:grid;gap:.2rem';
  for (const item of [...panel.querySelectorAll('select'), ...commands.children])
    item.style.cssText = 'font:inherit;padding:.5rem';
  status.setAttribute('role', 'status');
  commands.append(status);
  doc.body.append(screen, label, position, panel, commands);
  const controls = Object.fromEntries(Array.from(panel.querySelectorAll('[name]'), (el) => [el.name, el]));
  const { zoom, image, x, y } = controls;
  let prefs = visit?.key === key ? visit.values : null;
  try { prefs ??= JSON.parse(localStorage.getItem(key) || '{}'); } catch {}
  for (const [name, field] of Object.entries(controls)) {
    const saved = prefs?.[name];
    if (field.type === 'range' ? /^\d{1,3}$/.test(saved) : [...field.options].some(o => o.value === saved))
      field.value = saved;
  }
  const context = screen.getContext('2d');
  const play = commands.querySelector('[data-act=play]');
  const playback = () => { play.textContent = video.paused ? 'Play' : 'Pause'; };
  const back = () => {
    if (!box.isConnected) return;
    window.focus();
    (box.open ? toggle : box.querySelector('summary')).focus({ preventScroll: true });
  };
  let active = true;
  function close() {
    if (!active) return;
    active = false;
    watch.disconnect();
    window.removeEventListener('pagehide', close);
    video.removeEventListener('play', playback);
    video.removeEventListener('pause', playback);
    toggle.textContent = 'Open comparison window';
    if (!child.closed && screen.isConnected && doc.defaultView === child) child.close();
  }
  const watch = new MutationObserver(() => { if (!box.isConnected) close(); });
  watch.observe(document.body, { childList: true, subtree: true });
  window.addEventListener('pagehide', close);
  child.addEventListener('pagehide', () => {
    if (!active) return;
    close();
    back();
  }, { once: true });
  video.addEventListener('play', playback);
  video.addEventListener('pause', playback);
  playback();
  toggle.textContent = 'Close comparison window';
  commands.onclick = (event) => {
    if (!active || !box.isConnected) return;
    status.textContent = '';
    switch (event.target.dataset.act) {
      case 'previous': step(-1); break;
      case 'next': step(1); break;
      case 'play':
        if (!video.paused) video.pause();
        else video.play().catch((error) => {
          if (error.name !== 'AbortError') status.textContent = 'Use Play in the editor.';
        });
        break;
      case 'done': close(); back(); break;
      case 'editor': back(); break;
    }
  };
  function adjust() {
    image.disabled = zoom.value === 'follow';
    x.disabled = y.disabled = !(+zoom.value > 1);
  }
  adjust();
  panel.oninput = () => {
    adjust();
    const values = Object.fromEntries(Object.entries(controls).map(([name, field]) => [name, field.value]));
    visit = { key, values };
    try { localStorage.setItem(key, JSON.stringify(values)); } catch {
      status.textContent = 'Layout available for this visit only.';
    }
    repaint();
  };
  play.focus();
  return {
    close,
    get active() { return active && !child.closed; },
    paint() {
      if (!this.active) return;
      if (screen.width !== canvas.width || screen.height !== canvas.height) {
        screen.width = canvas.width;
        screen.height = canvas.height;
      }
      if (zoom.value === 'follow') context.drawImage(canvas, 0, 0);
      else {
        const crop = tile(control, video.videoWidth, video.videoHeight, +zoom.value, +x.value, +y.value);
        context.drawImage(video, ...crop[image.value], 0, 0, crop.w, crop.h);
      }
      const wording = document.querySelector('#currentLine')?.textContent || '';
      if (label.textContent !== wording) label.textContent = wording;
      position.textContent = document.querySelector('#time')?.textContent || '';
    },
  };
}

export function mount(e, video, seekFrame, key) {
  const box = document.querySelector('#monitor');
  const get = (s) => box.querySelector(s);
  const value = (n) => get('[name=' + n + ']').value;
  const c = e.results.conform.clock,
    canvas = get('#comparison');
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  let first = 0,
    end = c.frames,
    loop = false,
    previous = -1,
    marks = [];
  const workspace = key.split('.marks.')[0] + '.layout';
  const layout = get('[name=layout]'),
    transport = get('[name=transport]');
  const tracks = document.querySelector('#waveform');
  function applyLayout() {
    const keys = transport.value.toLowerCase();
    if (!/^[a-z]{3}$/.test(keys) || new Set(keys).size !== 3) {
      transport.value = tracks.dataset.keys || 'jkl';
      toast('Choose three different letters.');
    }
    document.querySelector('#editorLayout').dataset.layout = layout.value;
    tracks.dataset.keys = transport.value.toLowerCase();
    const [back, pause, play] = tracks.dataset.keys.toUpperCase();
    tracks.setAttribute('aria-keyshortcuts', [back, pause, play].join(' '));
    tracks.setAttribute(
      'aria-label',
      `Timeline. Arrows step by frame. ${back} reverses silently, ${pause} pauses, ${play} plays.`,
    );
  }
  try {
    const prefs = JSON.parse(localStorage.getItem(workspace) || '{}');
    if ([...layout.options].some(o => o.value === prefs.layout)) layout.value = prefs.layout;
    if (prefs.keys) transport.value = prefs.keys;
  } catch {}
  applyLayout();
  transport.onchange = layout.onchange = () => {
    applyLayout();
    try {
      localStorage.setItem(workspace, JSON.stringify({ layout: layout.value, keys: tracks.dataset.keys }));
    } catch {
      toast('Layout available for this visit only.');
    }
  };
  const frame = () => video.seeking || video.presented == null ? containingFrame(e, video.currentTime) : video.presented;
  const info = () => {
    get('#bounds').textContent =
      (loop ? 'Looping ' : 'Range ') + clock(at(e, first)) + ' – ' + clock(at(e, end));
    get('#markers').innerHTML = marks
      .map(
        (m, i) =>
          button(
            m.label + ' · ' + clock(at(e, m.f)) + (m.end ? ' – ' + clock(at(e, m.end)) : ''),
            'goMark',
            i,
            'tight',
          ) + button('Remove ' + m.label, 'dropMark', i, 'plain tight'),
      )
      .join('');
  };
  try {
    marks = JSON.parse(sessionStorage.getItem(key) || '[]')
      .filter(
        (m) =>
          typeof m?.label === 'string' &&
          Number.isInteger(m.f) &&
          m.f >= 0 &&
          m.f < c.frames &&
          (!m.end || (Number.isInteger(m.end) && m.end > m.f && m.end <= c.frames)),
      )
      .slice(0, 100);
  } catch {
    marks = [];
  }
  info();
  let viewer;
  const paint = () => {
    if ((!box.open && !viewer?.active) || !video.videoWidth || video.readyState < 2) return;
    const a = tile(
      e.results.render.control,
      video.videoWidth,
      video.videoHeight,
      +value('magnify'),
      +value('panX'),
      +value('panY'),
    );
    if (canvas.width !== a.w || canvas.height !== a.h) {
      canvas.width = a.w;
      canvas.height = a.h;
    }
    const draw = (coords) => ctx.drawImage(video, ...coords, 0, 0, a.w, a.h);
    draw(a.treatment);
    scope(ctx, get('#scopePlot'), get('#levels'), value('scopeType'));
    const mode = value('comparison'),
      amount = +value('amount') / 100;
    ctx.save();
    if (mode === 'wipe') {
      ctx.beginPath();
      ctx.rect(0, 0, amount * a.w, a.h);
      ctx.clip();
    }
    if (mode === 'mix') ctx.globalAlpha = amount;
    if (mode === 'delta') ctx.globalCompositeOperation = 'difference';
    if (mode !== 'treatment') draw(a.source);
    ctx.restore();
    if (mode === 'delta') {
      const img = ctx.getImageData(0, 0, a.w, a.h);
      for (let i = 0; i < img.data.length; i += 4) for (let j = 0; j < 3; j++) img.data[i + j] *= 4;
      ctx.putImageData(img, 0, 0);
    }
    viewer?.paint();
  };
  box.ontoggle = () => {
    if (!box.open) loop = false;
    info();
    paint();
  };
  box.oninput = paint;
  video.addEventListener('loadeddata', paint);
  const play = () =>
    video.play().catch(() => {
      loop = false;
      info();
      toast('Playback unavailable.');
    });
  const restart = () => {
    // Seek just inside the sample. Rounding to integer milliseconds can display the previous frame.
    video.currentTime = c.lead / 1000 + (first * c.fps[1]) / c.fps[0] + 0.0001;
    play();
  };
  video.addEventListener('ended', () => {
    if (loop && box.isConnected) restart();
  });
  box.onclick = async (ev) => {
    const btn = ev.target.closest('button');
    if (!btn) return;
    const i = +btn.dataset.id;
    switch (btn.dataset.act) {
      case 'largePreview':
        try {
          if (document.fullscreenElement) await document.exitFullscreen();
          else await get('.screen').requestFullscreen();
        } catch {
          toast('Full screen unavailable.');
        }
        break;
      case 'secondScreen':
        if (viewer?.active) viewer.close();
        else {
          try {
            viewer = secondViewer(box, canvas, video, e.results.render.control, workspace,
              (delta) => seekFrame(e, frame() + delta), paint);
            paint();
          } catch {
            viewer?.close();
            toast('Allow a comparison window or use full screen.');
          }
        }
        break;
      case 'detachVideo':
        try {
          await video.requestPictureInPicture();
        } catch {
          toast('Picture-in-picture unavailable.');
        }
        break;
      case 'loopStart':
        first = frame();
        end = Math.max(end, first + 1);
        break;
      case 'loopEnd':
        end = frame() + 1;
        first = Math.min(first, end - 1);
        break;
      case 'playLoop':
        loop = true;
        restart();
        break;
      case 'stopLoop':
        loop = false;
        video.pause();
        break;
      case 'goMark':
        loop = false;
        if (marks[i].end) {
          first = marks[i].f;
          end = marks[i].end;
        }
        seekFrame(e, marks[i].f);
        break;
      case 'addMarker':
      case 'rangeMarker':
      case 'dropMark':
        if (btn.dataset.act !== 'dropMark') {
          if (!value('marker').trim() || marks.length >= 100) return toast('Name the marker. Limit 100.');
          marks.push({
            label: value('marker').trim(),
            ...(btn.dataset.act === 'rangeMarker' ? { f: first, end } : { f: frame() }),
          });
          get('[name=marker]').value = '';
        } else marks.splice(i, 1);
        try {
          sessionStorage.setItem(key, JSON.stringify(marks));
        } catch {
          toast('Markers available until navigation only.');
        }
        break;
    }
    info();
  };
  return (f) => {
    if (loop && !video.paused && !video.seeking && (f >= end || f < first)) restart();
    if ((!box.open && !viewer?.active) || previous === f) return;
    previous = f;
    paint();
  };
}
