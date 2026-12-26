const paths = {
  play: 'M7 4 20 12 7 20Z',
  pause: 'M6 5h4v14H6zM14 5h4v14h-4z',
  back: 'M5 5v14M19 5 9 12l10 7z',
  next: 'M19 5v14M5 5l10 7-10 7z',
  volume: 'M3 9v6h4l5 4V5L7 9zM16 8q4 4 0 8m3-11q7 7 0 14',
  mute: 'M3 9v6h4l5 4V5L7 9zM16 9l6 6m-6 0 6-6',
  cc: 'M5 4H19Q22 4 22 7V17Q22 20 19 20H5Q2 20 2 17V7Q2 4 5 4ZM10 9H8Q6 9 6 11V13Q6 15 8 15H10M18 9H16Q14 9 14 11V13Q14 15 16 15H18',
  expand: 'M9 4H4v5m16 0V4h-5M9 20H4v-5m16 0v5h-5',
  shrink: 'M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5',
  down: 'm6 9 6 6 6-6',
  right: 'm9 6 6 6-6 6',
  close: 'M6 6l12 12M6 18 18 6',
  compare: 'M12 2v20M9 5H5Q3 5 3 7v10q0 2 2 2h4m6-14h4q2 0 2 2v10q0 2-2 2h-4',
  wipe: 'm8 8-4 4 4 4m8-8 4 4-4 4',
  swap: 'M3 8h17l-4-4M21 16H4l4 4',
  plus: 'M5 12h14M12 5v14',
  check: 'M4 12l5 5L20 6',
  export: 'M4 15v4q0 2 2 2h12q2 0 2-2v-4M12 3v12m-5-5 5 5 5-5',
  import: 'M4 15v4q0 2 2 2h12q2 0 2-2v-4M12 15V3m-5 5 5-5 5 5',
  help: 'M22 12a10 10 0 1 0-20 0 10 10 0 0 0 20 0ZM9 9a3 3 0 1 1 4.5 2.6Q12 12.5 12 14M12 17h.01',
  track: 'M19 12a7 7 0 1 1-14 0 7 7 0 0 1 14 0ZM12 2v4m0 12v4M2 12h4m12 0h4M12 12h.1',
  search: 'M17 10a7 7 0 1 0-14 0 7 7 0 0 0 14 0Zm-2 5 6 6',
  filter: 'M4 7h7m4 0h5M4 17h3m4 0h9M15 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM11 17a2 2 0 1 1-4 0 2 2 0 0 1 4 0Z',
  pen: 'm16 5 3-3 3 3-3 3-3-3ZM16 5 4 17l-1 4 4-1L19 8',
  book: 'M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14',
  person: 'M16 8a4 4 0 1 0-8 0 4 4 0 0 0 8 0ZM4 21q0-6 8-6t8 6',
  zoomOut: 'M17 10a7 7 0 1 0-14 0 7 7 0 0 0 14 0Zm-2 5 6 6M7 10h6',
  note: 'M5 3h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-6 4v-4a2 2 0 0 1-1-2V5a2 2 0 0 1 2-2ZM7 8h10M7 12h7',
  mic: 'M9 5a3 3 0 1 1 6 0v7a3 3 0 1 1-6 0ZM5 11v1a7 7 0 1 0 14 0v-1M12 19v3m-4 0h8',
  wave: 'M3 9v6m4-9v12m5-16v20m5-16v12m4-9v6',
  loop: 'M3 11V8q0-3 3-3h14l-3-3M21 13v3q0 3-3 3H4l3 3',
  stop: 'M6 6h12v12H6Z',
};
export const $ = (id) => document.getElementById(id);
export const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
export const E = (tag, cls = '', text = '') => {
  const e = document.createElement(tag);
  e.className = cls;
  e.textContent = text;
  return e;
};
export function icon(name) {
  const ns = 'http://www.w3.org/2000/svg',
    svg = document.createElementNS(ns, 'svg'),
    path = document.createElementNS(ns, 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  path.setAttribute('d', paths[name]);
  if (['play', 'pause', 'stop'].includes(name)) path.setAttribute('fill', 'currentColor');
  svg.append(path);
  return svg;
}
export function glyph(e, name) {
  e.querySelector('svg')?.remove();
  e.prepend(icon(name));
}
export function btn(label, action, cls = 'control', name = '') {
  const b = E('button', cls, label);
  if (name) glyph(b, name);
  b.onclick = action;
  return b;
}
export const el = (id, fn) => ($(id).onclick = fn);
export const pressed = (el, on) => el.setAttribute('aria-pressed', String(Boolean(on)));
export const pad = (n, m = 2) => String(n).padStart(m, '0');
export function clock(ms, full = true) {
  const t = Math.max(0, Math.round(ms));
  return (
    pad(Math.floor(t / 60000)) + ':' + pad(Math.floor(t / 1000) % 60) + (full ? '.' + pad(t % 1000, 3) : '')
  );
}
export function parseClock(s) {
  const m = /^(\d{1,4}):([0-5]\d)(?:\.(\d{1,3}))?$/.exec(s.trim());
  return m ? (Number(m[1]) * 60 + Number(m[2])) * 1000 + Number((m[3] || '').padEnd(3, '0')) : NaN;
}
export function section(title, ...children) {
  const block = E('div', 'section');
  if (title) block.append(E('h3', '', title));
  block.append(...children);
  return block;
}
export function field(title, input) {
  const l = E('label', 'field');
  l.append(E('span', '', title), input);
  return l;
}
export function select(choices, current, action) {
  const e = E('select');
  for (const [key, label] of Object.entries(choices)) e.add(new Option(label, key));
  e.value = current;
  e.onchange = () => action?.(e.value);
  return e;
}
export function input(value = '', type = 'text') {
  const x = E('input');
  x.type = type;
  x.value = value;
  return x;
}
export function row(...children) {
  const r = E('div', 'row');
  for (const c of children) if (c) r.append(c);
  return r;
}
export function line(...children) {
  const r = E('div', 'stack');
  r.append(...children);
  return r;
}
let dirty = false,
  saving = false;
export function busy(value) {
  saving = value;
  $('close').disabled = value;
  $('modal').setAttribute('aria-busy', String(value));
}
export function protectDraft(on = true) {
  dirty = on;
}
export function dialog(name, ...items) {
  dirty = false;
  $('menu').hidePopover();
  $('content').replaceChildren(...items);
  $('heading').textContent = name;
  if (!$('modal').open) $('modal').showModal();
  $('content').scrollTop = 0;
}
export const close = () => {
  dirty = false;
  $('modal').close();
};
export function dismiss() {
  if (saving) {
    toast('Wait for the save to finish.');
    return false;
  }
  if (dirty && !confirm('Discard the unsaved changes in this window?')) return false;
  close();
  return true;
}
export function pop(anchor, ...items) {
  const m = $('menu');
  if (m.matches(':popover-open')) m.hidePopover();
  (document.fullscreenElement || document.body).append(m);
  m.replaceChildren(...items);
  m.showPopover();
  m.addEventListener('beforetoggle', () => anchor.focus({ preventScroll: true }), { once: true });
  m.querySelector('button:not([disabled]),input')?.focus({ preventScroll: true });
  const b = anchor.getBoundingClientRect(),
    s = m.getBoundingClientRect();
  m.style.left = clamp(b.left, 8, innerWidth - s.width - 8) + 'px';
  m.style.top =
    clamp(
      b.bottom + s.height + 14 <= innerHeight ? b.bottom + 6 : b.top - s.height - 6,
      8,
      innerHeight - s.height - 8,
    ) + 'px';
}
export function option(label, fn, on = false) {
  const b = btn(
    label,
    () => {
      $('menu').hidePopover();
      fn();
    },
    'option',
  );
  if (on) b.append(icon('check'));
  return b;
}
let timer;
export function toast(text) {
  const t = $('toast');
  (document.fullscreenElement || document.body).append(t);
  clearTimeout(timer);
  t.textContent = text;
  t.hidden = false;
  timer = setTimeout(() => (t.hidden = true), 3500);
}
export const saveFile = (name, blob) => {
  const a = E('a'),
    url = URL.createObjectURL(blob);
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
};
export const saveJSON = (name, data) =>
  saveFile(name, new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
export const clean = (s) =>
  String(s || '')
    .toLocaleLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f'’]/g, '')
    .trim();
export const hint = (t) => E('p', 'muted', t);
export function initUI() {
  document.querySelectorAll('[data-icon]').forEach((e) => glyph(e, e.dataset.icon));
  el('close', dismiss);
  $('modal').addEventListener('cancel', (event) => {
    event.preventDefault();
    dismiss();
  });
  $('content').addEventListener('input', (event) => {
    if (event.target.closest('textarea,[data-draft]')) protectDraft();
  });
  window.addEventListener('beforeunload', (event) => {
    if ((dirty || saving) && $('modal').open) {
      event.preventDefault();
      event.returnValue = true;
    }
  });
  $('menu').addEventListener('keydown', (event) => {
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key) || event.target.matches('input')) return;
    const all = [...$('menu').querySelectorAll('button:not([disabled])')];
    if (!all.length) return;
    event.preventDefault();
    const idx = all.indexOf(document.activeElement);
    const pos = { ArrowDown: idx + 1, ArrowUp: idx - 1, Home: 0, End: all.length - 1 }[event.key];
    all[(pos + all.length) % all.length].focus();
  });
  $('modal').addEventListener('click', (e) => {
    if (!saving && !dirty && e.target === $('modal')) {
      const b = e.target.getBoundingClientRect();
      if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) close();
    }
  });
}
