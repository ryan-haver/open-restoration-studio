import { regionAt, verticesAt, polygonInput, polygonError, readPatch, trackForward, usedKeys } from './tracking.js';
import { checklist, complete, initInspection } from './inspection.js';
import {
  $,
  state,
  h,
  button,
  link,
  file,
  edition,
  next,
  form,
  input,
  select,
  submit,
  check,
  facts,
  chip,
  bytes,
  clock,
  openDialog,
  closeDialog,
  menu,
  toast,
} from './ui.js';
const methods = {
  scale: 'Conventional resize',
  clean: 'Subtle line definition',
  soft: 'Mild spatial cleanup',
};
const models = { anime6b: 'Anime6B · protected', animevideo: 'AnimeVideo · protected' };
function options(shot = false) {
  const labels = {deblock:'Light deblocking',deband:'Gentle debanding',deflicker:'Deflicker · whole shot only',
    dering:'Light ringing reduction',grain:'Fine fixed grain',dust:'Isolated luma specks',
    scratch:'Scratch repair · marked areas only',grade:'Adjust shot color'};
  const available = Object.fromEntries((state.desk.features?.repairs || []).map(k=>[k,labels[k]]));
  if (!shot) {
    delete available.scratch;
    delete available.grade;
  }
  if (state.ep.draft.mode !== 'manual')
    for (const [k, name] of Object.entries(models))
      if (state.desk.providers[k]?.available) available[k] = name;
  return { ...methods, ...available };
}
const ranges = (e) =>
  e.draft.ranges.length
    ? e.draft.ranges
    : [{ first: 0, end: e.results.conform.clock.frames, use: 'default', areas: [] }];
const frame = (job, i) => '/v1/frames/' + job + '/' + i + '.png';
const num = (label, name, value, max, min = 0) =>
  input(label, name, value, `type="number" min="${min}" max="${max}" required`);
export function sourceOptions(r) {
  const choices = {
    progressive: 'Progressive source',
    paired: 'Reviewed paired fields',
    bob: 'Bob · one frame per field',
    single: 'Deinterlace at source rate',
    telecine: 'Reviewed 3∶2 film cycle',
  };
  if (r.interlaced) {
    delete choices.progressive;
  }
  const preview = r.fieldPreview
    ? `<details><summary>Compare field order</summary><p>Top first on the left. Bottom first on the right. Check for backward motion or combing on pans. Review mixed material separately.</p><video controls muted preload="none" src="${file('probe', 'fields.mp4')}" aria-label="Field order comparison"></video></details>`
    : '';
  return (
    preview +
    select(
      'Field treatment',
      'fields',
      r.interlaced ? { '': 'Choose after review', ...choices } : choices,
      r.interlaced ? '' : 'progressive',
    ) +
    `<div id="field-order" hidden>${select('Field order', 'order', { '': 'Check a moving shot', tff: 'Top field first', bff: 'Bottom field first' }, '')}</div>
 <div id="cycle" hidden>${select('Repeated frame in each five', 'phase', { '': 'Verify the repeated position', 0: 'First', 1: 'Second', 2: 'Third', 3: 'Fourth', 4: 'Fifth' }, '')}<small>Only for a continuous reviewed cadence. Stop at mixed cycles.</small></div>`
  );
}
export function clockMore(c) {
  return `<details><summary>Frame and sample map</summary>${facts({ Method: c.fieldDecision, 'Source frames': c.source.frames, 'Reference rate': c.clock.fps.join('/'), 'Audio treatment': c.audioMethod, 'Tail change': (c.audioDeltaSamples > 0 ? '+' : '') + c.audioDeltaSamples + ' samples', 'Audio lead': c.clock.audioStart.join('/') + ' s', Timebase: c.clock.timebase.join('/') })}<div class="actions">${link('Source ticks', file('conform', 'source.pts'), '', true)}${link('Reference ticks', file('conform', 'reference.pts'), '', true)}</div></details>`;
}
function sampleForm(e) {
  const d = e.draft,
    c = e.results.conform.clock,
    opts = options();
  const missing = Object.keys(d.models).some(
    (k) => d.models[k] !== state.desk.providers[k]?.identity || !state.desk.providers[k]?.available,
  );
  const known = { ...opts, archive: 'Copy reference · FFV1' };
  if (!known[d.treatment]) known[d.treatment] = (models[d.treatment] || d.treatment) + ' (unavailable)';
  const help = missing
    ? 'A chosen provider is missing or changed. Verify it or change your selection.'
    : d.mode === 'manual'
      ? 'All processing is local and model-free.'
      : Object.keys(opts).some(k=>k in models)
        ? 'New detail is blended with a conventional resize. Inspect faces at full resolution.'
        : 'No local picture models configured. Conventional options are available.';
  return form(
    'recipe',
    select('Treatment', 'treatment', known, d.treatment) +
      select(
        'Active height',
        'size',
        {
          0: 'Source height',
          480: '480p',
          576: '576p',
          720: '720p',
          1080: '1080p',
          1440: '1440p',
          2160: '2160p',
        },
        d.size,
      ) +
      `<small>${help} Compare every repair against the original. Deflicker needs complete shots of 5–1200 frames within the sample. Avoid flashes, intentional holds and fades.</small><div id="influence" ${d.treatment in models || d.ranges.some((r) => r.use in models) ? '' : 'hidden'}>${num('Model contribution (%)', 'strength', d.strength, 75, 10)}<small>Protected regions restore the selected percentage of the conventionally resized image.</small></div>
 <div class="grid keep">${num('Start frame', 'sampleStart', d.sampleStart, c.frames - 1)}${num('Seconds', 'sampleLength', d.sampleLength, 45, 5)}</div>
 <small id="estimate"></small>` +
      (e.draft.mode === 'automated'
        ? '<button type="submit" value="saveOnly">Save picture settings</button>'
        : '') +
      submit(
        e.versions.sample ? 'Create another sample' : 'Create sample',
        e.versions.sample ? '' : 'primary',
      ),
  );
}
function decision(e, kind) {
  const stage = kind === 'sample' ? 'sample' : 'picture',
    signed = e.signatures[stage];
  if (signed)
    return `<p>${chip('Approved')} ${h(signed.name)} · ${h(new Date(signed.when).toLocaleDateString())}</p>`;
  return form(
    'signPicture',
    `<input type="hidden" name="stage" value="${stage}">` +
      (complete(e) ? '<fieldset>' : '<fieldset disabled>') +
      input('Reviewed by', 'name', '', 'maxlength="64" required') +
      input('Overall inspection notes', 'note', '', 'maxlength="400"') +
      check(
        kind === 'sample'
          ? 'I checked this sample and the selected recipe.'
          : 'I checked the full render, cuts, action and small features.',
        'checked',
        false,
        true,
      ) +
      '<button type="submit" class="primary" ' + (complete(e) ? '' : 'disabled') + '>' +
      (kind === 'sample' ? 'Approve sample' : 'Approve picture') + '</button></fieldset>',
  );
}
function assessment(e, kind) {
  const r = e.results[kind];
  return `<section class="panel stack"><div class="split"><h2>${kind === 'render' ? 'Full render' : 'Sample review'}</h2>${chip(r.size.join(' × '), 'neutral')}</div>
 <div class="actions">${link('Compare pictures', edition(kind), '', true)}${button('Inspect at 100%', 'inspect', r.range[0])}</div>
 <p>Frames ${r.range[0]}–${r.range[1] - 1} · ${r.clock.fps.join('/')} fps · ${r.processed} new, ${r.reused} reused</p>
 ${checklist(e)}
 ${decision(e, kind)}
 ${kind === 'sample' && e.signatures.sample ? button('Render picture', 'run', 'render', 'primary') : kind === 'render' && e.signatures.picture ? (e.goal === 'picture' ? link('Continue to delivery', next(e, 'delivery'), 'primary') : link('Continue to English', next(e, 'english'), 'primary')) : ''}
 <div class="actions">${link('Picture record', file(kind, 'picture.json'), 'plain tight', true)}</div></section>`;
}
export function picture(e) {
  const c = e.results.conform;
  if (!c) return `<div class="panel">${link('Set the source clock first', next(e, 'media'))}</div>`;
  const kind = e.versions.render ? 'render' : e.versions.sample ? 'sample' : null;
  const rows = ranges(e),
    protect = rows.reduce((n, r) => n + (r.use === 'scratch' ? 0 : r.areas.length), 0),
    scratches = rows.reduce((n, r) => n + (r.use === 'scratch' ? r.areas.length : 0), 0);
  return `<div class="cols"><div class="stack">
 ${kind ? assessment(e, kind) : `<section class="panel stack"><h2>Source picture</h2><video controls preload="metadata" src="${file('probe', 'sample.mp4')}" aria-label="Original sample"></video><p>Start with an important face or action. Compare a short section before rendering the episode.</p></section>`}
 <section class="panel stack"><div class="split"><h2>Shots &amp; detail</h2>${button('Edit shots', 'shots')}</div><p>${e.draft.ranges.length ? rows.length + ' saved ' + (rows.length === 1 ? 'shot' : 'shots') : 'No cuts saved'} · ${protect} protected ${protect === 1 ? 'region' : 'regions'}${scratches ? ' · ' + scratches + ' scratch masks' : ''} · ${c.suggested.length} suggested ${c.suggested.length === 1 ? 'cut' : 'cuts'}</p>
 <details><summary>Use a corrected shot</summary><p>Import one full progressive shot with matching aspect, cadence and duration. Audio always comes from the original. Keep a note of who approved the drawing.</p>
 ${e.draft.mode !== 'manual' ? '<p>For a creative redraw, use the separate local lab with reviewed references and structural guides. Bring back a checked result here. This step never starts the lab.</p>' : ''}
 <label>Correction file<input type="file" id="correction" accept=".mp4,.mkv,.mov,.avi,.webm"></label><div id="transfer" role="status"></div><small>${e.assets.filter((x) => x.role === 'correction').length} uploaded. Assign a correction in Edit shots.</small></details></section>
 </div><div class="panel stack"><h2>Picture settings</h2>${sampleForm(e)}</div></div>`;
}
// Match Python round(Fraction) on half frames and even output dimensions.
function nearest(num, den) {
  const whole = Math.floor(num / den);
  const twice = 2 * (num - whole * den);
  return whole + Number(twice > den || (twice === den && whole % 2 === 1));
}
export function previewRange(c, localSize, treatment, size, seconds) {
  const archive = treatment === 'archive';
  const height = archive ? localSize[1] : size || localSize[1];
  const width = archive ? localSize[0] : nearest(height * c.aspect[0], 2 * c.aspect[1]) * 2;
  const n = Math.min(c.frames, nearest(seconds * c.fps[0], c.fps[1]));
  return {width, height, n};
}
function estimate() {
  const form = $('[data-form=recipe]');
  if (!form) return;
  const { clock: c, localSize } = state.ep.results.conform;
  const { width, height, n } = previewRange(c, localSize, form.elements.treatment.value,
    Number(form.elements.size.value), Number(form.elements.sampleLength.value));
  const start = Math.max(0, Math.min(c.frames - n, Number(form.elements.sampleStart.value)));
  $('#estimate').textContent =
    `Frames ${start}–${start + n - 1} · ${width} × ${height} active · ${bytes((0.95 * width * height + 18000) * c.frames + 144 * 1048576)} estimated workspace for full render.`;
  $('#influence').hidden = !(
    form.elements.treatment.value in models || state.ep.draft.ranges.some((r) => r.use in models)
  );
}
let draft,
  initialShots,
  idx = 0,
  pos = 0;
const shot = () => draft[idx];
// Keep an uncommitted box distinct from a saved region. Every action that
// would redraw the editor stays unavailable until the operator decides.
function edited() {
  const dialog = menu();
  const pending = dialog.querySelector('[data-form=region]').hasAttribute('data-pending');
  const changed = JSON.stringify(draft) !== initialShots;
  if (pending || changed) dialog.dataset.dirty = 'yes';
  else delete dialog.dataset.dirty;
  const save = dialog.querySelector('[data-act=saveShots]');
  save.disabled = !changed || pending;
  save.hidden = pending;
  dialog.querySelector('[data-form=region] button').hidden = pending;
  dialog.querySelector('#pendingBox').hidden = !pending;
  for (const node of dialog.querySelectorAll(
    '[name=use],[data-act=detect],[data-act=oneShot],[name=currentShot],[data-act=stepFrame],[data-act=joinShot],[data-act=splitShot],[data-act=unprotect],[data-act=trackRegion],[data-form=jumpFrame] input,[data-form=jumpFrame] button',
  ))
    node.disabled = pending;
}
function shapeSvg(region, box, preview = false) {
  const { x, y, w, h } = box;
  if (box.polygon) region = box;
  const style = preview
    ? 'fill="#ffbc6a33" stroke="#f7c384"'
    : 'fill="#27ae7c40" stroke="#8cffe3"';
  const attrs = style + ' stroke-width="1.5" vector-effect="non-scaling-stroke"';
  if (region.polygon) {
    const mx = Math.max(1, ...region.polygon.map(([a]) => a));
    const my = Math.max(1, ...region.polygon.map(([, b]) => b));
    const points = region.polygon.map(([a,b]) =>
      [x + 0.5 + a * (w - 1) / mx, y + 0.5 + b * (h - 1) / my].join(','));
    return `<polygon ${attrs} points="${points.join(' ')}"/>` + (preview ? points.map(p => {
      const [a, b] = p.split(',');
      return `<circle cx="${a}" cy="${b}" r="3" fill="#f7c384"/>`;
    }).join('') : '');
  }
  if (region.ellipse)
    return `<ellipse ${attrs} cx="${x+w/2}" cy="${y+h/2}" rx="${w/2}" ry="${h/2}"/>`;
  return `<rect x="${x}" y="${y}" width="${w}" height="${h}"/>`;
}

function draftShape(f) {
  const adding = f.targetRegion.value === 'new';
  const region = adding ? null : shot().areas[Number(f.targetRegion.value.slice(1))];
  $('#keyShape').hidden = !region?.polygon;
  f.deform.disabled = !region?.polygon;
  const polygon = adding ? f.shape.value === 'polygon' : !!region?.polygon && f.deform.checked;
  $('#outlineFields').hidden = !polygon;
  f.shape.disabled = !adding;
  f.vertices.disabled = !polygon;
  const fields = ['x', 'y', 'w', 'h'];
  for (const k of fields) f[k].readOnly = polygon;
  if (polygon) {
    const points = polygonInput(f.vertices.value, ...state.ep.results.conform.localSize);
    if (points) for (const k of fields) f[k].value = points[k];
    return points;
  }
  const dims = Object.fromEntries(fields.map(k => [k, Math.max(0, Number(f[k].value) || 0)]));
  if (region?.polygon) dims.polygon = regionAt(region, pos).polygon || region.polygon;
  if (region ? region.ellipse : f.shape.value === 'ellipse') dims.ellipse = true;
  return dims;
}

function proposeBox() {
  const form = $('[data-form=region]');
  const rect = $('#rubber');
  const preview = $('#shapeDraft');
  const hint = $('#polygonHint');
  rect.setAttribute('width', 0);
  preview.replaceChildren();
  try {
    const box = draftShape(form.elements);
    hint.textContent = polygonError(box?.polygon);
    if (box?.polygon || box?.ellipse) preview.innerHTML = shapeSvg(box, box, true);
    else if (box) {
      for (const [s, k] of Object.entries({ x: 'x', y: 'y', width: 'w', height: 'h' }))
        rect.setAttribute(s, box[k]);
    }
  } catch (err) {
    hint.textContent = err.message;
  }
  if (!form.hasAttribute('data-pending')) {
    form.setAttribute('data-pending', '');
    edited();
  }
}
// Keep proposals out of the draft until the operator chooses a reviewed prefix.
function trackPreview(index) {
  const item = shot();
  const region = item.areas[index];
  const episode = state.ep;
  const job = episode.versions.conform;
  const { localSize: [width, height], suggested } = episode.results.conform;
  const controller = new AbortController();
  const dialog = menu();
  openDialog(
    'Review motion · ' + region.label,
    `<div role="status" id="trackStatus">Finding matching detail…</div>
     <div class="cols" id="trackPreview" hidden>
       <div class="artboard"><img alt="Reference with proposed protection" draggable="false">
       <svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" style="cursor:default">
       <g id="trackShape"/></svg></div>
       <div class="stack">
         <strong id="trackPosition" aria-live="polite"></strong>
         <form id="trackFields" class="grid keep">
           ${num('X', 'x', 0, width - 1)}${num('Y', 'y', 0, height - 1)}
         </form>
         <div class="actions"><button type="button" id="trackBack">Previous estimate</button>
         <button type="button" id="trackNext">Next estimate</button></div>
         <small>Check each frame. Corrections affect only the displayed key. Adding through this frame discards later estimates. The mask holds at its last key until the shot ends.</small>
         <button type="button" class="primary" id="trackAdd" disabled>Add reviewed keys</button>
       </div>
     </div>
     <div class="actions"><button type="button" id="trackCancel">Return without adding keys</button></div>`,
    'wide',
  );
  const status = $('#trackStatus');
  const active = () => dialog.open && status.isConnected && !controller.signal.aborted;
  const cancel = () => controller.abort();
  dialog.addEventListener('discard', cancel, { signal: controller.signal });
  $('#trackCancel').onclick = () => {
    cancel();
    editor(pos);
  };
  $('#trackCancel').focus();
  const read = (at, box) => {
    if (!active()) throw Error('Tracking cancelled.');
    status.textContent = 'Checking reference frame ' + at + '…';
    return readPatch(frame(job, at), box, width, height, controller.signal);
  };
  trackForward(region, item, suggested, read).then(({ previous, keys, scores, stop }) => {
    if (!active()) return;
    status.textContent = stop;
    if (!keys.length) return;
    dialog.dataset.dirty = 'yes';
    const fields = $('#trackFields');
    const { x, y } = fields.elements;
    const rect = $('#trackShape');
    const add = $('#trackAdd');
    const back = $('#trackBack');
    const nextKey = $('#trackNext');
    const preview = $('#trackPreview');
    preview.hidden = false;
    let current;
    function move() {
      if (!fields.checkValidity()) return;
      const key = keys[current];
      key.x = x.valueAsNumber;
      key.y = y.valueAsNumber;
      rect.innerHTML = shapeSvg(region, key, true);
    }
    function show(i) {
      if (current !== undefined && !fields.reportValidity()) return;
      current = i;
      const key = keys[i];
      back.disabled = !i;
      nextKey.disabled = true;
      add.disabled = true;
      add.textContent = 'Add through frame ' + key.frame;
      $('#trackPosition').textContent = `Frame ${key.frame} · ${i + 1} of ${keys.length} · Initial match ${scores[i]}/100`;
      x.max = width - key.w;
      y.max = height - key.h;
      x.value = key.x;
      y.value = key.y;
      move();
      const image = new Image();
      image.alt = 'Reference frame ' + key.frame + ' with proposed protection';
      image.draggable = false;
      image.onload = () => {
        if (image.isConnected) {
          nextKey.disabled = i === keys.length - 1;
          add.disabled = false;
        }
      };
      image.onerror = () => {
        if (image.isConnected) status.textContent = 'The preview could not load. Return to check the reference.';
      };
      preview.querySelector('img').replaceWith(image);
      image.src = frame(job, key.frame);
    }
    fields.oninput = move;
    back.onclick = () => show(current - 1);
    nextKey.onclick = () => show(current + 1);
    add.onclick = () => {
      if (!active() || !fields.reportValidity()) return;
      if (state.ep.id !== episode.id || state.ep.rev !== episode.rev || state.ep.versions.conform !== job) {
        status.textContent = 'The reference changed. Reopen this episode before tracking.';
        return;
      }
      move();
      region.keys = previous.concat(keys.slice(0, current + 1));
      cancel();
      editor(keys[current].frame);
    };
    show(0);
    x.focus();
  }).catch(() => {
    if (active()) status.textContent = 'Could not track this reference. Return and check the frames manually.';
  });
}

const gradeDefaults = {brightness: 0, contrast: 102, saturation: 100, gamma: 100};

function colorControls(values) {
  const slider = (label, name, min, max) =>
    `<label>${label} <output for="color-${name}">${values[name]}</output>
     <input type="range" id="color-${name}" data-grade="${name}" min="${min}" max="${max}" value="${values[name]}"></label>`;
  return `<div class="stack small" id="shotGrade">
    ${slider('Brightness offset (%)','brightness',-20,20)}
    ${slider('Contrast (%)','contrast',50,150)}
    ${slider('Saturation (%)','saturation',0,160)}
    ${slider('Gamma (%)','gamma',60,160)}
    <small>Applied before resizing. Neutral is 0 brightness and 100 on the other controls.
    Compare a sample and check clipping in the scopes. Choose another treatment to remove these adjustments.</small></div>`;
}

function editor(at, initial = false, useSuggestions = false) {
  const e = state.ep,
    c = e.results.conform,
    ext = e.assets.filter((x) => x.role === 'correction');
  if (initial) {
    draft = structuredClone(ranges(e));
    initialShots = JSON.stringify(draft);
    if (useSuggestions && !e.draft.ranges.length && c.suggested.length) {
      const edges = [0, ...c.suggested, c.clock.frames];
      draft = edges.slice(1).map((end, i) => ({ first: edges[i], end, use: 'default', areas: [] }));
    }
  }
  pos = Math.min(c.clock.frames - 1, Math.max(0, Math.trunc(Number(at) || 0)));
  idx = draft.findIndex((r) => r.first <= pos && r.end > pos);
  const item = shot(),
    [w, h0] = c.localSize;
  const scratch = item.use === 'scratch';
  const action = scratch ? 'Mark scratch' : 'Protect region';
  const methods = { default: 'Use picture settings', ...options(true) };
  if (ext.length) {
    methods.artist = 'Artist correction';
    if (e.draft.mode !== 'manual') methods.lab = 'Reviewed lab redraw';
  }
  if (!(item.use in methods)) methods[item.use] = 'Unavailable · choose again';
  const corrections = Object.fromEntries(ext.map((a) => [a.id, a.name]));
  const tags = item.areas
    .map(
      (z, i) =>
        `<div class="split"><small>${h(z.label)} · ${z.x}, ${z.y} · ${z.w} × ${z.h} · ${z.polygon ? 'Polygon' : z.ellipse ? 'Ellipse' : 'Box'} · ${z.retain ?? 100}% ${scratch ? 'repair' : 'source'} ${z.keys ? '· keys ' + z.keys.map(k=>k.frame).join(', ') : ''}</small><div class="actions">
          ${button('Track from ' + (z.keys?.at(-1)?.frame ?? item.first), 'trackRegion', i, 'tight')}
          ${button('Remove', 'unprotect', i, 'tight')}</div></div>`,
    )
    .join('');
  const areas = item.areas.map(r => shapeSvg(r, regionAt(r, pos))).join('');
  const summary = Object.fromEntries(
    draft.map((r, i) => [i, 'Shot ' + (i + 1) + ' · ' + r.first + '–' + (r.end - 1)]),
  );
  openDialog(
    'Edit shots',
    `<div class="cols"><div class="stack">
 <div class="actions">${button('Use suggested cuts (' + c.suggested.length + ')', 'detect')}${button('One shot', 'oneShot')}</div>
 ${c.truncated ? '<p>The suggestion list reached its limit. Review the remaining footage manually.</p>' : ''}
 ${select('Shot list', 'currentShot', summary, idx)}
 <div class="artboard"><img alt="Reference frame" draggable="false" src="${frame(e.versions.conform, pos)}"><svg id="boxmark" viewBox="0 0 ${w} ${h0}" preserveAspectRatio="none">${areas}<g id="shapeDraft"/><rect id="rubber" width="0" height="0"/></svg></div>
 <div class="actions">${button('−1 frame', 'stepFrame', -1)}${button('+1 frame', 'stepFrame', 1)}${button('Split here', 'splitShot')}${idx < draft.length - 1 ? button('Merge next', 'joinShot') : ''}</div>
 ${form('jumpFrame', num('Go to frame', 'at', pos, c.clock.frames - 1) + submit('Show frame', ''))}
 </div><div class="stack">
 ${select('Shot treatment', 'use', methods, item.use)}
 ${item.use === 'grade' ? colorControls(item.grade) : ''}
 <div id="fixShot" class="stack" ${['artist', 'lab'].includes(item.use) ? '' : 'hidden'}>${select('Correction', 'replacement', { '': 'Choose a checked file', ...corrections }, item.replacement)}${input('Provenance and review', 'provenance', item.provenance || '', 'maxlength="180"')}${check('I checked this full shot and its drawing references.', 'verified', !!item.checked)}</div>
 <div><h3>${scratch ? 'Repair marked scratches' : 'Keep original detail'}</h3>
 ${scratch ? '<p>Only marked areas receive the median filter. Keep the mask narrow and check nearby fine lines.</p>' : ''}<p>Drag over a face or lettering, or enter source pixel coordinates. Add a region at the start, then move to another frame and select that region to key its next position. Check interpolated motion between keys. Split at cuts first. Track from the last key to preview up to 15 forward steps. Review every estimate before saving.</p></div>
 ${form('region', select('Shape', 'shape', {box:'Rectangle', ellipse:'Ellipse', polygon:'Polygon'}, 'box') +
 `<div id="keyShape" hidden>${check('Adjust corners at this frame', 'deform')}<small>Keep the same number and order of corners. Inspect the frames between keys.</small></div><div id="outlineFields" hidden><p>Tap 3–24 corners on the image or enter X,Y pairs like 20,8 36,14 25,28. Edit the list to move or remove a corner.</p>
 ${input('Vertices in source pixels','vertices','','maxlength="360" disabled')}
 <small id="polygonHint" role="status"></small></div><div class="grid keep">${num('X', 'x', 0, w - 1)}${num('Y', 'y', 0, h0 - 1)}${num('Width', 'w', Math.min(36, w), w, 1)}${num('Height', 'h', Math.min(36, h0), h0, 1)}</div>` + input('Region name', 'area', scratch ? 'Scratch' : 'Face', 'maxlength="64" required') +
 select('Motion key target', 'targetRegion', {'new':'New region', ...Object.fromEntries(item.areas.map((a,i) => ['r'+i, 'Key ' + (i+1) + ' · ' + a.label]))}, 'new') +
 num(scratch ? 'Repair contribution (%)' : 'Source contribution (%)', 'retain', 100, 100, 1) +
 num('Outside feather (source pixels)', 'feather', 2, 24) + submit(action, ''), 'id="boxForm"')}
 ${tags}
 </div></div><div class="dialog-foot">
 <div class="actions" id="pendingBox" hidden><small role="status">Finish the box before leaving this shot.</small>
 ${button('Clear box', 'clearBox', '', 'tight')}<button type="submit" form="boxForm" class="primary">${action}</button></div>
 ${button('Save shot decisions', 'saveShots', '', 'primary')}</div>`,
    'wide',
  );
  const svg = $('#boxmark'),
    f = $('[data-form=region]').elements;
  edited();
  let start;
  function point(ev) {
    const b = svg.getBoundingClientRect();
    return [
      Math.max(0, Math.min(w - 1, Math.round((w * (ev.clientX - b.left)) / b.width))),
      Math.max(0, Math.min(h0 - 1, Math.round((h0 * (ev.clientY - b.top)) / b.height))),
    ];
  }
  svg.onpointerdown = (ev) => {
    if (!svg.previousElementSibling.naturalWidth || !ev.isPrimary || ev.button !== 0) return;
    if (!f.vertices.disabled && f.shape.value === 'polygon') {
      if (f.vertices.value.trim().split(/\s+/).length >= 24) return;
      f.vertices.value = (f.vertices.value + ' ' + point(ev).join(',')).trim();
      proposeBox();
      return;
    }
    start = point(ev);
    svg.setPointerCapture(ev.pointerId);
  };
  svg.onpointerup = svg.onpointercancel = () => {
    start = undefined;
  };
  svg.onpointermove = (ev) => {
    if (!start) return;
    const [x, y] = point(ev);
    f.x.value = Math.min(x, start[0]);
    f.y.value = Math.min(y, start[1]);
    f.w.value = 1 + Math.abs(start[0] - x);
    f.h.value = 1 + Math.abs(start[1] - y);
    proposeBox();
  };
}
function rebuild(cuts) {
  if (
    (menu().dataset.dirty || state.ep.draft.ranges.length) &&
    !confirm('Replace all cuts, overrides and protected regions in this draft?')
  )
    return;
  const starts = [0, ...cuts],
    end = state.ep.results.conform.clock.frames;
  draft = starts.map((v, i) => ({ first: v, end: starts[i + 1] ?? end, use: 'default', areas: [] }));
  editor(pos);
}
export function initPicture({ handlers, forms, render, save, run, upload, wrap }) {
  initInspection({ handlers, forms, render, save });
  Object.assign(handlers, {
    detect: () => rebuild(state.ep.results.conform.suggested),
    oneShot: () => rebuild([]),
    shots: (i) => editor(Number(i), true),
    editFromReview: (i) => editor(Number(i), true, true),
    clearBox: () => editor(pos),
    splitShot: () => {
      const s = shot();
      if (s.areas.some(r => r.keys?.length > 1)) throw Error('Remove motion tracks before splitting this shot.');
      if (pos <= s.first) throw Error('Choose a frame inside this shot.');
      if (['lab', 'artist'].includes(s.use)) throw Error('Remove the correction before splitting its range.');
      if (draft.length >= 2000) throw Error('A cut list can hold at most 2,000 shots.');
      for (const region of s.areas) {
        const only = region.keys?.[0];
        if (only) {
          const {x,y,w,h} = only;
          Object.assign(region,{x,y,w,h});
          if (only.polygon) region.polygon = only.polygon;
        }
        delete region.keys;
      }
      draft.splice(idx + 1, 0, { ...structuredClone(s), first: pos });
      s.end = pos;
      editor(pos);
    },
    joinShot: () => {
      if (
        !confirm('Merge using this shot’s treatment and regions? The next shot’s settings will be removed.')
      )
        return;
      if (['lab', 'artist'].includes(shot().use))
        throw Error('Remove the correction before changing its range.');
      if (shot().areas.some(r => r.keys?.length > 1)) throw Error('Remove motion tracks before extending the shot.');
      shot().end = draft[idx + 1].end;
      draft.splice(idx + 1, 1);
      editor(pos);
    },
    trackRegion: (i) => trackPreview(Number(i)),
    unprotect: (i) => {
      shot().areas.splice(Number(i), 1);
      editor(pos);
    },
    stepFrame: (i) => editor(pos + Number(i)),
    saveShots: async () => {
      if ($('[data-form=region][data-pending]') || JSON.stringify(draft) === initialShots) return;
      if (
        state.ep.versions.sample &&
        !confirm('Save a new shot version and review another sample? Earlier versions stay in History.')
      )
        return;
      const form = $('[data-form=recipe][data-edited]');
      const fields = form && new FormData(form);
      const saved = await save('shots', { ranges: draft });
      closeDialog(true);
      await render();
      const nextForm = $('[data-form=recipe]');
      if (fields && nextForm && state.ep?.id === saved.id) {
        for (const [name, value] of fields) nextForm.elements[name].value = value;
        nextForm.dataset.edited = 'true';
        estimate();
        toast('Shot decisions saved. Your picture settings are still unsaved.');
      } else toast('Shot decisions saved. Create a sample to check them.');
    },
  });
  Object.assign(forms, {
    recipe: async (p, f, submitter) => {
      const updated = await save('recipe', {
        treatment: p.treatment,
        size: Number(p.size),
        strength: Number(p.strength),
        sampleStart: Number(p.sampleStart),
        sampleLength: Number(p.sampleLength),
      });
      if (submitter?.value === 'saveOnly') {
        await render();
        toast('Settings saved. Review automation to continue.');
      } else await run('sample', updated);
    },
    signPicture: async (p) => {
      const kind = p.stage === 'sample' ? 'sample' : 'render';
      await save('signPicture', { ...p, checked: !!p.checked, job: state.ep.versions[kind] });
      await render();
    },
    jumpFrame: (p) => editor(p.at),
    region: (p) => {
      const r = { label: p.area, x: Number(p.x), y: Number(p.y), w: Number(p.w), h: Number(p.h) };
      const [w, h] = state.ep.results.conform.localSize;
      if (p.targetRegion === 'new') {
        if (p.shape === 'polygon') {
          const box = polygonInput(p.vertices, w, h);
          const error = polygonError(box?.polygon);
          if (error) throw Error(error);
          Object.assign(r, box);
        }
        if (p.shape === 'ellipse') r.ellipse = true;
      }
      if (r.x + r.w > w || r.y + r.h > h) throw Error('Keep the region inside this frame.');
      const item = shot();
      if (p.targetRegion === 'new') {
        if (item.areas.length >= 16) throw Error('Use up to 16 regions in each shot.');
        if (usedKeys(item) >= 48) throw Error('Use up to 48 motion keys across one shot.');
        item.areas.push({...r, retain: +p.retain, feather: +p.feather, keys: [{frame:pos,x:r.x,y:r.y,w:r.w,h:r.h}]});
      } else {
        const region = item.areas[Number(p.targetRegion.slice(1))];
        if (region.polygon && Math.min(r.w, r.h) < 2)
          throw Error('A polygon needs at least two pixels on both axes.');
        const first = {frame:item.first,x:region.x,y:region.y,w:region.w,h:region.h};
        const keys = (region.keys || [first]).filter(k => k.frame !== pos);
        if (keys.length >= 16) throw Error('Use up to 16 motion keys per region.');
        if (usedKeys(item, region) + keys.length >= 48) throw Error('Use up to 48 motion keys across one shot.');
        const key = {frame:pos,x:r.x,y:r.y,w:r.w,h:r.h};
        if (region.polygon && p.deform) {
          const shape = polygonInput(p.vertices, w, h);
          const error = polygonError(shape?.polygon);
          if (error) throw Error(error);
          if (shape.polygon.length !== region.polygon.length)
            throw Error('Keep all ' + region.polygon.length + ' corners in the same order.');
          Object.assign(key, shape);
        } else if (region.polygon) {
          const previous = regionAt(region, pos);
          if (previous.polygon) key.polygon = previous.polygon;
        }
        keys.push(key);
        region.keys = keys.sort((a,b) => a.frame-b.frame);
        const { x,y,w:width,h:height } = region.keys[0];
        Object.assign(region,{x,y,w:width,h:height,retain:+p.retain,feather:+p.feather});
      }
      editor(pos);
    },
  });
  document.addEventListener('input', (ev) => {
    const t = ev.target;
    if (t.closest('[data-form=recipe]')) estimate();
    if (t.name === 'fields') {
      $('#field-order').hidden = !['bob', 'single', 'telecine'].includes(t.value);
      $('#cycle').hidden = t.value !== 'telecine';
    }
    if (!draft || !t.closest('dialog.wide') || !$('#boxmark')) return;
    if (t.name === 'targetRegion' && t.value !== 'new') {
      const region = shot().areas[Number(t.value.slice(1))];
      const fields = t.form.elements;
      fields.deform.checked = false;
      if (region.polygon) fields.vertices.value = verticesAt(region,regionAt(region,pos)).map(p=>p.join(',')).join(' ');
      fields.retain.value = region.retain ?? 100;
      fields.feather.value = region.feather ?? 0;
      fields.shape.value = region.polygon ? 'polygon' : region.ellipse ? 'ellipse' : 'box';
      if (!t.form.hasAttribute('data-pending')) {
        const box = regionAt(region, pos);
        for (const k of ['x','y','w','h']) fields[k].value = box[k];
      }
    }
    if (t.closest('[data-form=region]')) proposeBox();
    if (t.name === 'currentShot') editor(draft[Number(t.value)].first);
    if (t.dataset.grade) {
      shot().grade[t.dataset.grade] = Number(t.value);
      t.previousElementSibling.value = t.value;
      edited();
    }
    if (t.name === 'use') {
      const before = shot().use;
      if (shot().areas.length && (before === 'scratch') !== (t.value === 'scratch') &&
          !confirm(t.value === 'scratch'
            ? 'Use every protected area as a scratch repair mask instead?'
            : 'Convert scratch masks to protected source regions?')) {
        t.value = before;
        return;
      }
      shot().use = t.value;
      if (t.value === 'grade') shot().grade = {...gradeDefaults};
      else delete shot().grade;
      if (['scratch','grade'].includes(before) || ['scratch','grade'].includes(t.value)) {
        shot().checked = false;
        editor(pos);
        $('[name=use]').focus();
        return;
      }
      $('#fixShot').hidden = !['lab', 'artist'].includes(t.value);
      shot().checked = false;
      $('[name=verified]').checked = false;
      edited();
    }
    if (['replacement', 'provenance', 'verified'].includes(t.name)) {
      if (t.name === 'verified') shot().checked = t.checked;
      else {
        shot()[t.name] = t.value;
        if (t.name === 'replacement') {
          shot().checked = false;
          $('[name=verified]').checked = false;
        }
      }
      edited();
    }
  });
  document.addEventListener('change', (e) => {
    if (e.target.id === 'correction') wrap(() => upload(e.target.files[0], 'correction'));
  });
}
export function refreshPicture() {
  estimate();
}
