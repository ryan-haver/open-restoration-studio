export const $ = (s) => document.querySelector(s);
export const el = (s, root = document) => Array.from(root.querySelectorAll(s));
export const state = {
  desk: null,
  ep: null,
  page: 'home',
  panel: '',
  busy: false,
  offline: false,
  pending: false,
};
export const h = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
export const modes = { manual: 'Manual', assisted: 'AI-assisted', automated: 'Automated' };
export const stages = {
  probe: 'Source analysis',
  conform: 'Program reference',
  sample: 'Comparison',
  render: 'Picture render',
  transcript: 'Transcription',
  translation: 'English draft',
  language: 'English review',
  take: 'Performance',
  mix: 'Mix and playback',
  master: 'Master and readback',
  export_screening: 'Screening · MP4 / H.264',
  export_preservation: 'Preservation · MKV / FFV1',
  export_editing: 'Editing · MOV / ProRes HQ',
  export_dnxhr: 'Editing · MOV / DNxHR HQ',
  export_mxf: 'MXF · DNxHR or PAL MPEG-2',
  export_frames: 'Image sequence · PNG',
};
export const active = (j) => ['running', 'queued', 'stopping'].includes(j.state);
export const running = () => state.ep?.jobs.find(active);
export const clock = (ms) => new Date(Math.max(0, ms)).toISOString().slice(11, 23);
export const bytes = (n) =>
  n >= 2 ** 30
    ? (n / 2 ** 30).toFixed(1) + ' GiB'
    : n >= 2 ** 20
      ? (n / 2 ** 20).toFixed(1) + ' MiB'
      : Math.ceil(n / 1024) + ' KiB';
export const field = (label, body) => `<label>${h(label)}${body}</label>`;
export const input = (label, name, value = '', attrs = '') =>
  field(label, `<input name="${h(name)}" value="${h(value)}" ${attrs}>`);
export const select = (label, name, opts, value) =>
  field(
    label,
    `<select name="${h(name)}">${Object.entries(opts)
      .map(([k, v]) => `<option value="${h(k)}" ${String(value) === k ? 'selected' : ''}>${h(v)}</option>`)
      .join('')}</select>`,
  );
export const button = (title, action, id = '', cls = '') =>
  `<button type="button" data-act="${h(action)}" data-id="${h(id)}" class="${h(cls)}">${h(title)}</button>`;
export const link = (title, href, cls = '', blank = false) =>
  `<a class="btn ${h(cls)}" href="${h(href)}" ${blank ? 'target="_blank" rel="noopener"' : ''}>${h(title)}</a>`;
export const submit = (title, cls = 'primary') =>
  `<button type="submit" class="${h(cls)}">${h(title)}</button>`;
export const check = (label, name, on = false, required = false) =>
  `<label class="check"><input type="checkbox" name="${h(name)}" ${on ? 'checked' : ''} ${required ? 'required' : ''}><span>${h(label)}</span></label>`;
export const facts = (details) =>
  `<dl>${Object.entries(details)
    .map(([k, v]) => `<div><dt>${h(k)}</dt><dd>${h(v)}</dd></div>`)
    .join('')}</dl>`;
export const chip = (v, style = '') => `<span class="chip ${h(style)}">${h(v)}</span>`;
export const form = (id, body, attrs = '') => `<form class="stack" data-form="${id}" ${attrs}>${body}</form>`;
export const file = (stage, name, ep = state.ep) => '/v1/files/' + ep.versions[stage] + '/' + name;
export const edition = (stage, ep = state.ep) => '/review/' + ep.versions[stage] + '/';
export const next = (ep, panel) => '#episode/' + ep.id + '/' + panel;
export const menu = () => $('#modal');
export const markKey = (id) => 'studio-projects.' + id;
export const pad = (n) => String(n).padStart(2, '0');
let to;
export function toast(msg) {
  clearTimeout(to);
  $('#toast').textContent = msg;
  to = setTimeout(() => ($('#toast').textContent = ''), 4100);
}
export function clearError() {
  $('#alert').hidden = true;
  $('#alert').textContent = '';
  menu().querySelector('.error')?.remove();
}
export function showError(problem) {
  const area = menu().open
    ? menu().querySelector('.error') || menu().appendChild(document.createElement('div'))
    : $('#alert');
  area.className = 'error';
  area.setAttribute('role', 'alert');
  area.hidden = false;
  area.textContent = problem.message || 'Check your local connection and try again.';
}
export async function api(path, body) {
  const options =
    body === undefined
      ? {}
      : {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Desk-Key': state.desk?.guard },
          body: JSON.stringify(body),
        };
  const r = await fetch('/v1/' + path, options);
  const data = await r.json().catch(() => null);
  if (!r.ok)
    throw Error(data?.error || 'Unable to complete this request. Check file size, disk space and connection.');
  if (!data || typeof data !== 'object' ||
      (body !== undefined && (Array.isArray(data) || !Object.keys(data).length)) ||
      (path === 'desk' && ![data.projects, data.episodes, data.jobs].every(Array.isArray))) {
    throw Error(body === undefined
      ? 'The workspace sent an incomplete reply. Check the connection and try again.'
      : 'Could not confirm the change. Check the workspace before submitting it again.');
  }
  if (body !== undefined) window.dispatchEvent(new Event('studio-change'));
  return data;
}
export function action(name, opts = {}, ep = state.ep) {
  return api('episodes/' + ep.id + '/action', { ...opts, action: name, rev: ep.rev });
}
export function openDialog(title, body, cls = '') {
  const dlg = menu();
  if (dlg.open) dlg.close();
  dlg.className = cls;
  dlg.innerHTML = `<div class="stack room"><div class="split"><h2 id="dialog-title">${h(title)}</h2>${button('Close', 'dismiss', '', 'plain tight')}</div>${body}</div>`;
  dlg.showModal();
  dlg.querySelector('[autofocus],input:not([type=hidden]),select')?.focus();
}
export function closeDialog(force = false) {
  if (!force && menu().dataset.dirty && !confirm('Discard your unfinished changes?')) return;
  if (!force) menu().dispatchEvent(new Event('discard'));
  menu().close();
  delete menu().dataset.dirty;
}
export function modeOptions(chosen = 'manual') {
  const details = {
    manual: 'Choose each step. No AI models are loaded.',
    assisted: 'Choose local suggestions and approve each treatment.',
    automated: 'Run an approved recipe across episodes. Stop for review and exceptions.',
  };
  return `<fieldset><legend class="label">Operating mode</legend>${Object.entries(modes)
    .map(
      ([id, label]) =>
        `<label class="choice"><input type="radio" name="mode" value="${id}" ${id === chosen ? 'checked' : ''}><span><strong>${label}</strong><small>${details[id]}</small></span></label>`,
    )
    .join('')}</fieldset>`;
}
export function progress(job) {
  const stateName = {
    queued: 'Queued',
    running: 'Running',
    stopping: 'Stopping',
    done: 'Verified',
    failed: 'Needs attention',
    interrupted: 'Interrupted',
    cancelled: 'Cancelled',
    superseded: 'Superseded',
  }[job.state];
  return `<div class="split"><strong>${h(stages[job.kind])}</strong>${chip(stateName, job.state === 'failed' ? 'attention' : job.state === 'done' ? '' : 'neutral')}</div>
  ${job.state === 'running' ? `<progress aria-label="Stage progress" max="100" ${job.progress == null ? '' : 'value="' + job.progress + '"'}></progress>` : ''}
  <div class="split"><span class="muted">${h(job.detail || 'Waiting for the local worker.')}</span>${['queued', 'running'].includes(job.state) ? button('Cancel job', 'cancel', job.id, 'tight') : ''}</div>`;
}
export function jobBox(j) {
  if (!j) return '';
  if (active(j)) return `<div class="panel slim stack small">${progress(j)}</div>`;
  if (['failed', 'interrupted', 'cancelled'].includes(j.state) && j.rev === state.ep.rev)
    return `<div class="panel slim stack small">${progress(j)}<div>${state.desk.hold||state.desk.fault||state.desk.backup.busy ? link('Check worker in Activity','#activity','tight'):button('Retry with same settings', 'retry', j.id, 'tight')}</div></div>`;
  return '';
}
export function pageHead(title, subtitle, actions = '') {
  return `<div class="heading"><div><h1>${h(title)}</h1>${subtitle ? `<p>${h(subtitle)}</p>` : ''}</div>${actions ? `<div class="actions">${actions}</div>` : ''}</div>`;
}
export function crumbs(rows) {
  return `<div class="crumbs">${rows.map(([text, href]) => (href ? `<a href="${h(href)}">${h(text)}</a>` : h(text))).join('<span aria-hidden="true">/</span>')}</div>`;
}
