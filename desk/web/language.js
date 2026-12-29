import {
  $,
  action,
  el,
  state,
  h,
  button,
  submit,
  link,
  form,
  field,
  select,
  check,
  input,
  chip,
  edition,
  next,
  menu,
  openDialog,
  closeDialog,
  file,
  clock,
  toast,
} from './ui.js';

import { captionTools, initCaptions } from './captions.js';
import { cutTools, initCutMap } from './cut-map.js';
import { compareDraft, resolveDraft } from './draft-compare.js';
import { cueGuide, initContinuity } from './continuity.js';
import { bindPreview } from './cue-preview.js';
import { at, fc, containingFrame, adjacentBoundary, feedback, normalize, reviewIndex, scopes } from './cue-review.js';
import { initTracks, trackTools } from './parallel.js';
import { initTiming, timingTools } from './timing.js';
import { monitor, mount } from './monitor.js';
import { overview } from './wave.js';

export { at, fc };

const kinds = {
  dialogue: 'Dialogue',
  narration: 'Narration',
  sign: 'Sign',
  song: 'Song',
};
let resume,
  filter = '',
  scope = 'all',
  review,
  lastEpisode,
  proposals = [],
  lastMark;
const provider = (name) => state.desk.providers?.[name]?.available;
const hidden = (name, value) => `<input type="hidden" name="${h(name)}" value="${h(value)}">`;
const multi = (label, name, v, max = 500) =>
  field(label, `<textarea rows="2" name="${name}" maxlength="${max}">${h(v)}</textarea>`);
function cursor(e) {
  const v = $('#timeline');
  if (!v) return 0;
  if (v.seeking || v.presented == null) return containingFrame(e, v.currentTime);
  return v.presented;
}
function now(e) {
  return $('#timeline')
    ? Math.max(e.results.conform.clock.lead, Math.round($('#timeline').currentTime * 1000))
    : e.results.conform.clock.lead;
}
function remember() {
  if ($('#timeline') && state.ep) resume = { id: state.ep.id, position: now(state.ep) };
}
function seek(ms) {
  const v = $('#timeline');
  if (!v) return;
  v.pause();
  v.presented = null;
  v.currentTime = Math.max(0, ms) / 1000;
}
function seekFrame(e, k) {
  const c = e.results.conform.clock;
  const target = Math.max(0, Math.min(c.frames - 1, k));
  // Seek just inside the displayed sample instead of landing a fraction of
  // a millisecond before it on 24000/1001 and 30000/1001 tracks.
  seek(c.lead + (1000 * target * c.fps[1]) / c.fps[0] + 0.1);
}
const jump = (a, title = clock(a)) => button(title, 'jump', a, 'plain tight');
function suggestions(e) {
  const d = e.draft;
  if (d.mode === 'manual' || e.signatures.language) return '';
  const asr = provider('whisper'),
    mt = provider('qwen');
  const names = e.choices.languages,
    lang = Object.keys(names).find((k) => [names[k].toLowerCase(), k].includes(e.language.toLowerCase()));
  const parts = [];
  for (const t of ['transcript', 'translation']) {
    const r = e.results[t];
    if (!r || d.originDraft === e.versions[t] || (t === 'transcript' && d.transcriptUsed === e.versions[t]))
      continue;
    const tt = t === 'translation';
    parts.push(`<details open class="stack small"><summary>${tt ? 'Suggested English' : 'Recognized speech'} · ${r.rows.length}</summary>
   <small>${h((r.review || []).length)} flagged ranges. Every suggested line needs review.</small>
   <div class="cues">${(r.review || []).map(([a, b, why]) => `<div>${jump(a)} ${h(why)}</div>`).join('')}${r.rows.map((c, i) => `<article>${jump(c.in)} ${h(c.source)}${tt ? `${d.cues[i]?.en ? `<p class="muted">Previous · ${h(d.cues[i].en)}</p>` : ''}<p>${h(c.en)}</p>` : ''}</article>`).join('')}</div>
   ${button('Use as working draft', 'adopt', t)}</details>`);
  }
  return `<details ${parts.length ? 'open' : ''} class="stack"><summary>Local drafts</summary>
 <small>Listen to the selected track. A track label can be wrong. Suggestions stay separate until you choose them.</small>
 ${asr ? form('listen', select('Spoken language', 'language', { '': 'Choose a language', ...names }, d.asrLanguage || lang || '') + submit('Transcribe locally', '')) : '<small>Speech recognition unavailable. Type the source or register Whisper.</small>'}
 ${mt ? `<div>${button('Suggest English', 'translate')}</div><small>Uses the current source wording and glossary.</small>` : '<small>Translation unavailable. Enter English by hand or register Qwen.</small>'}
 ${parts.join('')}</details>`;
}
function decision(e) {
  const d = e.draft,
    s = e.signatures.language,
    r = e.results.language;
  if (!d.cues.length)
    return `<small>Add a line or import an SRT. To deliver without English, open Delivery.</small>`;
  const prepare = button('Prepare English review', 'run', 'language', 'primary');
  if (!e.results.render) return link('Render the picture', next(e, 'picture'));
  if (!r) return `<div>${prepare}</div>`;
  const unresolved = review.counts.required;
  return `<div class="stack small">
 <div class="actions">${link('Review with picture', edition('language'), '', true)}${button('Read proposals', 'notes', '', 'tight')}</div>
 <div class="actions">${link('English SRT', file('language', 'english.srt'), 'plain tight', true)}${r.assAvailable === false ? `<small>Only SRT matches these cue times. Check cue ${h(r.firstUnsupportedASS)} first. See Checks for all affected cues.</small>` : link('Styled ASS', file('language', 'english.ass'), 'plain tight', true)}${link('Checks', file('language', 'checks.json'), 'plain tight', true)}</div>
 ${
   s
     ? `<p>English approved by ${h(s.name)}.</p><div class="actions">${link('Add voices', next(e, 'voice'), e.goal === 'dub' ? 'primary' : '')}${link('Continue to delivery', next(e, 'delivery'), e.goal === 'dub' ? '' : 'primary')}${button('Start revision', 'reviseLanguage', '', 'plain tight')}</div>`
     : !e.signatures.picture
       ? link('Approve the picture', next(e, 'picture'))
       : unresolved
         ? `<p>${unresolved} blocking approval. Check missing English, uncertain wording and cues shorter than a frame. ${button('Show blocking cues', 'blockingCues', '', 'tight')}</p>`
         : form(
             'signLanguage',
             input('Bilingual reviewer', 'name', '', 'maxlength="64" required') +
               input(
                 'Review note or timing exceptions',
                 'note',
                 '',
                 'maxlength="500" ' + (r.checks.length ? 'required' : ''),
               ) +
               check(
                 'I checked all speech, signs, meaning, names and timing against this performance.',
                 'checked',
                 false,
                 true,
               ) +
               submit('Approve English'),
           )
 }
 </div>`;
}
export function english(e) {
  if (!e.results.conform)
    return `<div class="panel">${link('Confirm the source first', next(e, 'media'))}</div>`;
  if (lastEpisode !== e.id) {
    scope = 'all';
    filter = '';
    lastEpisode = e.id;
    lastMark = null;
  }
  const d = e.draft,
    cues = d.cues,
    c = e.results.conform.clock,
    files = e.assets.filter((x) => x.role === 'english');
  if (!cues.length) {
    scope = 'all';
    filter = '';
  }
  review = reviewIndex(cues, c, e.languageChecks);
  const options = Object.entries(scopes)
    .map(
      ([key, label]) =>
        `<option value="${key}" ${key === scope ? 'selected' : ''}>${h(label)} (${review.counts[key]})</option>`,
    )
    .join('');
  const practice = e.practice && e.practice.source === d.source && !cues.length;
  const flags = new Map(e.languageChecks.map((r) => [r.id, r.warnings]));
  return `<div class="cols" id="editorLayout">
 <div class="stack">
 <section class="panel stack">
 <div class="split"><h2>English subtitles</h2>${chip(e.signatures.language ? 'Approved' : e.results.language ? 'In review' : 'Working draft', e.signatures.language ? '' : 'neutral')}</div>
 ${
   e.versions.render
     ? `<video id="timeline" controls src="${file('render', 'review.mp4')}" preload="metadata" aria-label="Source and restored picture for timing"></video>
 <div class="live-sub" id="currentLine" aria-live="off"></div>
 <canvas id="waveform" hidden role="slider" tabindex="0" aria-label="Original audio · use arrows to step by frame" aria-valuemin="0" aria-valuemax="${c.end}" aria-valuenow="${c.lead}"></canvas>
 <div class="split small"><output id="time">${clock(c.lead)}</output>
 <div class="actions">${button('−1 frame', 'nudge', '-1', 'tight')}${button('+1 frame', 'nudge', 1, 'tight')}${button('Mark in', 'mark', 'in', 'tight')}${button('Mark out', 'mark', 'out', 'tight')}</div></div>
 <small id="marks"></small>
 <div class="actions"><small>Shots · original audio · subtitles · takes</small>${select('Track span', 'trackSpan', { 3000: '3 s', 12000: '12 s', 60000: '1 min', 300000: '5 min' }, 12000)}</div>
 ${monitor()}
 <details><summary>Picture edit list</summary><small>Reference picture cuts only. Relink reference.mkv at the exact episode frame rate. Inspect in your editor.</small><div class="actions">${button('EDL','cuts','edl')+button('OpenTimelineIO','cuts','otio')}</div></details>`
     : `<small>Enter milliseconds on the program clock. Render a picture for live spotting.</small>`
 }
 ${e.results.conform.embedded ? `<details><summary>Embedded track · ${e.results.conform.embedded.count} cues</summary>
 <p>Check plain text and timing first. Conversion may lose formatting. Loading this track replaces the current draft and marks each cue for review.</p>
 ${link('Extracted SRT',file('conform','embedded.srt'))}
 ${button('Load source text','useEmbedded','source')+button('Load English text','useEmbedded','en')}</details>` : ''}
 ${captionTools(e)}
 ${cues.length ? timingTools() : ''}
 ${e.signatures.language ? '' : trackTools(e)}
 <details><summary>Draft recovery</summary><small>On a private device you can keep unfinished subtitle text in this browser after closing the tab. Clear it before sharing the device.</small><div>${button(persist() ? 'Use tab only' : 'Keep on this device', 'persistCue')}</div></details>
 <div class="actions" id="recoveredCue" hidden></div><div class="actions">${practice ? button('Load practice subtitles', 'openSrt', e.practice.english, 'primary') : ''}${button('Add subtitle', 'cue', '', cues.length || practice ? '' : 'primary')}${button('Import SRT', 'pickSrt')}${cutTools(e)}<input hidden id="subtitleFile" type="file" accept=".srt">
 ${d.imported && d.originDraft === d.imported && !e.signatures.language && cues.length ? button('Add speaker notes', 'selectReview') + '<input hidden id="reviewReference" type="file" accept=".json">' : ''}</div>
 ${d.imported && d.originDraft === d.imported && !e.signatures.language && cues.length ? '<small>Have the matching review library? Choose its catalog.json to preview source text and speaker labels before editing.</small>' : ''}
 ${d.originDraft?.startsWith('review-') ? '<small>Speaker notes came from a review catalog. Confirm the source, labels and placement in context.</small>' : ''}
 ${files.length ? `<details id="originalSubs"><summary>Original files · ${files.length}</summary>${files.map((a) => `<div class="split"><p>${h(a.name)}</p><div class="actions">${link('Original', '/v1/original/' + a.id, 'plain tight')}${button('Use SRT', 'openSrt', a.id, 'tight')}</div></div>`).join('')}</details>` : ''}
 ${decision(e)}
 </section>
 ${suggestions(e)}
 <div class="actions">${button('Series bible','bible') + (cues.length || e.results.transcript ? button('Check wording and speech','checkContinuity') : '')}</div>
 <details><summary>Names & translation notes</summary>${form('terms', multi('Source spelling, agreed English and context', 'terms', d.glossary, 2400) + submit('Save glossary', ''))}</details>
 </div>
 <section class="panel stack">
 <div class="split"><h2>Subtitle cues</h2><small id="cueCount" role="status"></small></div>
 ${
   cues.length
     ? `<div id="cueTools">
 <input type="search" id="query" aria-label="Find cues" placeholder="Find text or speaker" maxlength="150" value="${h(filter)}">
 <select id="cueScope" aria-label="Filter cues by check">${options}</select>
 </div>
 <div id="cueResults" class="split" hidden><small id="cueHint"></small>${button('Clear filters', 'clearCues', '', 'plain tight')}</div>`
     : ''
 }
 <div class="cues" id="cueList">${
   cues
     .map((row, i) => {
       const messages = flags.get(row.id) || [];
       return `<div class="cue-row" data-n="${i}"><div class="split">${jump(row.in, clock(row.in) + ' – ' + clock(row.out))} <small>${h(row.speaker || kinds[row.kind])}</small></div>
 <button type="button" class="cue" data-act="cue" data-id="${row.id}">${h(row.en || row.source)}</button>
 ${row.en && row.source ? `<small>${h(row.source)}</small>` : ''}${messages.length ? `<small class="attention">${h(messages.join(' · '))}</small>` : ''}
 </div>`;
     })
     .join('') || '<p>Add a subtitle at the playhead, or import a timed draft in UTF-8.</p>'
 }</div>
 <small>Click a time to seek or a line to edit. Preview changes before saving. Aim for 17 characters per second, two lines of up to 42 characters and a two-frame gap.</small>
 </section></div>`;
}

function marks() {
  const b = $('#marks');
  if (!b) return;
  b.textContent = lastMark
    ? (lastMark.in != null ? 'In ' + clock(lastMark.in) + '   ' : '') +
      (lastMark.out != null ? 'Out ' + clock(lastMark.out) : '') +
      ' · Use on a new cue or in the editor.'
    : 'Times follow the source clock. Mark out on the first frame without the line.';
}
function player() {
  const e = state.ep,
    v = $('#timeline');
  if (!v) return;
  const c = e.results.conform.clock,
    rows = e.draft.cues;
  if (resume?.id === e.id) seek(resume.position);
  resume = null;
  const draw = overview(e, v, (ms) => seekFrame(e, fc(e, ms)));
  const compare = mount(e, v, seekFrame, keyFor(e) + '.marks.' + e.versions.render);
  let selected = -1;
  function update(f) {
    if (!v.isConnected) return;
    v.presented = f;
    const ms = at(e, f);
    draw(ms);
    $('#time').textContent = clock(ms) + ' · ' + (f + 1) + ' / ' + c.frames;
    let a = 0,
      b = rows.length;
    while (a < b) {
      const m = (a + b) >> 1;
      if (rows[m].out <= ms) a = m + 1;
      else b = m;
    }
    const k = rows[a]?.in <= ms ? a : -1;
    if (k !== selected) {
      $('#currentLine').textContent = rows[k]?.en || rows[k]?.source || '';
      $('.cue-row.current')?.classList.remove('current');
      $(`.cue-row[data-n="${k}"]`)?.classList.add('current');
      selected = k;
    }
    compare(f);
  }
  let frame;
  const onFrame = (_, meta) => {
    if (v.isConnected) {
      if (!v.seeking) update(Math.min(c.frames - 1, fc(e, meta.mediaTime * 1000)));
      frame = v.requestVideoFrameCallback(onFrame);
    }
  };
  const fallback = () => update(containingFrame(e, v.currentTime));
  if (v.requestVideoFrameCallback) frame = v.requestVideoFrameCallback(onFrame);
  else v.addEventListener('timeupdate', fallback);
  v.addEventListener('seeking', () => { v.presented = null; });
  v.addEventListener('seeked', () => {
    if (v.presented == null) fallback();
  });
  v.addEventListener('ended', () => update(c.frames - 1));
  v.addEventListener(
    'emptied',
    () => {
      if (frame) v.cancelVideoFrameCallback(frame);
    },
    { once: true },
  );
  fallback();
  marks();
}
function filterList() {
  const s = $('#query');
  if (!s) return;
  filter = s.value;
  scope = $('#cueScope').value;
  const term = normalize(filter);
  let visible = 0;
  for (const row of $('#cueList').children) {
    const item = review.entries[row.dataset.n];
    const matches = item.groups[scope] && item.text.includes(term);
    row.toggleAttribute('hidden', !matches);
    if (matches) visible++;
  }
  $('#cueCount').textContent = visible + ' of ' + review.entries.length;
  $('#cueResults').hidden = !term && scope === 'all';
  $('#cueHint').textContent = visible ? 'Save & next follows this list.' : 'No matching cues.';
}
function setScope(value) {
  $('#query').value = '';
  $('#cueScope').value = value;
  filterList();
  $('#query').focus();
}
function nextMatch(index) {
  if (index < 0) return;
  const list = $('#cueList').children;
  for (let i = index + 1; i < list.length; i++) if (!list[i].hidden) return list[i].querySelector('.cue');
}
export function refreshLanguage() {
  if (state.panel === 'english') {
    player();
    cueBanner();
    filterList();
  }
}
function keyFor(e = state.ep) {
  return 'studio.cue.' + state.desk.workspace + '.' + (state.desk.team?.id || 'solo') + '.' + e.id;
}
function persist() {
  try { return localStorage.getItem(keyFor() + '.keep') === 'yes'; } catch { return false; }
}
const tabId = Array.from(crypto.getRandomValues(new Uint8Array(12)), n=>n.toString(16).padStart(2,'0')).join('');
const owned = () => keyFor() + '.copy.' + tabId;
function parseSaved(raw) {
  try {
    const saved = JSON.parse(raw);
    return saved?.row && typeof saved.row.en === 'string' ? saved : null;
  } catch { return null; }
}
function unfinished() {
  try { return parseSaved(sessionStorage.getItem(keyFor())); } catch { return null; }
}
let alternatives = [];
function cueBanner() {
  const area = $('#recoveredCue');
  if (!area || !state.ep) return;
  const data = unfinished();
  const prefix = keyFor() + '.copy.';
  alternatives = [];
  try {
    for (const key of Object.keys(localStorage)) {
      if (!key.startsWith(prefix) || key === owned()) continue;
      const raw = localStorage.getItem(key), value = parseSaved(raw);
      if (value && (!data || data.copy !== key || value.stamp !== data.stamp))
        alternatives.push({key,raw,value});
    }
  } catch {}
  area.hidden = !data && !alternatives.length;
  area.innerHTML = (data ? `<small>Unfinished subtitle saved in this tab.</small>${button('Recover draft', 'restoreCue', '', 'tight')}${button('Discard', 'discardCue', '', 'plain tight')}` : '') +
    alternatives.map(({value},i) =>
      `<div><small>Device draft · r${h(value.rev)} · ${h(value.row.en.slice(0,60))}</small>
       ${button('Recover copy','copyDraft',i,'tight') + button('Discard copy','discardDraft',i,'plain tight')}</div>`).join('');
}
function clearCue() {
  try {
    const saved = unfinished();
    sessionStorage.removeItem(keyFor());
    if (saved?.copy && saved.copy.startsWith(keyFor()+'.copy.')) {
      const prior = parseSaved(localStorage.getItem(saved.copy));
      if (prior?.stamp === saved.stamp) localStorage.removeItem(saved.copy);
    }
  } catch {}
  cueBanner();
}
function ownsDraft(f, saved) {
  return !!saved && !!f && typeof saved.stamp === 'string' && saved.stamp === f.draftStamp &&
    saved.job === state.ep.versions.conform && saved.row.id === f.elements.namedItem('id').value;
}
function storeCue(force = false) {
  const f = $('[data-form=line]');
  if (!f || !state.ep) return false;
  const row = readRow(Object.fromEntries(new FormData(f)));
  const old = unfinished();
  if (old && !force && !ownsDraft(f,old)) return false;
  try {
    const copy = persist() ? owned() : null;
    const base = state.ep.draft.cues.find(cue => cue.id === row.id) || null;
    const stamp = tabId+'-'+performance.now();
    const raw = JSON.stringify({row,base,copy,stamp,job:state.ep.versions.conform,rev:state.ep.rev});
    sessionStorage.setItem(keyFor(),raw);
    f.draftStamp = stamp;
    if (copy) localStorage.setItem(copy,raw);
    cueBanner();
    return true;
  } catch {
    toast('Draft backup incomplete. Copy your text or save it to the episode.');
    return false;
  }
}
globalThis.window?.addEventListener('storage', event => {
  if (!state.ep || !event.key?.startsWith(keyFor()+'.')) return;
  const btn = $('[data-act=persistCue]');
  if (btn) btn.textContent = persist() ? 'Use tab only' : 'Keep on this device';
  cueBanner();
});
function readRow(p) {
  return {
    id: p.id,
    in: p.start === '' ? '' : Number(p.start),
    out: p.end === '' ? '' : Number(p.end),
    speaker: p.speaker,
    source: p.source,
    meaning: p.meaning,
    kind: p.kind,
    direction: p.direction,
    ...(p.sdh ? {sdh:p.sdh} : {}),
    ...(p.position && p.position !== 'auto' ? {position:p.position} : {}),
    dub: p.dub,
    en: p.en,
    uncertain: !!p.uncertain,
  };
}
function editor(id, alt, caption = '', recovered) {
  const e = state.ep,
    c = e.results.conform.clock,
    rows = e.draft.cues,
    n = rows.findIndex((r) => r.id === id),
    row = alt || rows[n],
    pos = at(e, cursor(e));
  $('#timeline')?.pause();
  const endMark = lastMark?.out;
  // Marking out first should still open a usable, positive interval.
  const start = endMark != null && endMark <= pos
    ? Math.max(c.lead, endMark - 2000, rows.findLast(x => x.out <= endMark)?.out ?? c.lead)
    : pos;
  const a = row?.in ?? lastMark?.in ?? start;
  const b = row?.out ?? endMark ?? Math.min(c.end, rows.find((x) => x.in > a)?.in ?? c.end, a + 2000);
  if (!row && b <= a) throw Error('Choose a free interval before the out point or set a new in point.');
  const flags = e.languageChecks.find((r) => r.id === id);
  const arrows = ['ArrowUp', 'ArrowDown'];
  const shortcuts = arrows.map((key) => 'Shift+' + key).join(' ');
  const attrs = `type="number" aria-keyshortcuts="${shortcuts}" required min="${c.lead}" max="${c.end}" step="1"`;
  const boundary = (label, name, value) =>
    `<div class="cue-boundary">${input(label + ' (ms)', name, value, attrs)}
      <div><button type="button" class="tight" data-act="stepTime" data-id="${name}" data-step="-1" aria-label="${label} to previous frame">−1f</button>
      <button type="button" class="tight" data-act="stepTime" data-id="${name}" data-step="1" aria-label="${label} to next frame">+1f</button></div></div>`;
  openDialog(
    row ? 'Edit subtitle' : 'Add subtitle',
    form(
      'line',
      hidden('id', id) +
        (n >= 0
          ? `<small>Cue ${n + 1} of ${rows.length} · Saved ${clock(rows[n].in)} – ${clock(rows[n].out)}</small>`
          : '') +
        (caption ? `<p>${h(caption)}</p>` : '') +
        `<div class="grid keep">${boundary('In', 'start', a)}${boundary('Out', 'end', b)}</div>` +
        (e.versions.render
          ? `<div class="actions">${button('Use playhead for in', 'spot', 'start', 'tight')}${button('Use for out', 'spot', 'end', 'tight')}${lastMark ? button('Apply marks', 'spot', 'both', 'tight') : ''}</div>`
          : '') +
        (e.versions.render
          ? `<div class="split">${button('Preview cue', 'previewCue', '', 'tight')}<small id="clipTime">Up to ½ second on each side</small></div>
          <div id="cuePreview" hidden><video playsinline aria-label="Timing preview"></video><div class="live-sub"></div></div>`
          : '') +
        (row?.source ? multi('Source wording', 'source', row.source, 800) : '') +
        button('Find approved translations','findTranslation','','tight') + '<small id="matchCount" role="status"></small><div id="matches"></div><div id="termGuide"></div>' +
        field('English', `<textarea name="en" rows="2" maxlength="500" autofocus>${h(row?.en)}</textarea>`) +
        `<output id="speed" class="muted" aria-live="off"></output><div class="grid keep">${input('Speaker', 'speaker', row?.speaker, 'maxlength="72" list="speakers"')}${select('Type', 'kind', kinds, row?.kind || 'dialogue')}</div>
 <datalist id="speakers">${[...new Set(rows.map((x) => x.speaker).filter(Boolean))].map((s) => `<option value="${h(s)}"></option>`).join('')}</datalist>
 <details><summary>Source, meaning & performance</summary><div class="stack small">${row?.source ? '' : multi('Source wording', 'source', '', 800)}${multi('Meaning and translation decision', 'meaning', row?.meaning)}
 ${multi('Dub line · defaults to English', 'dub', row?.dub)}${multi('Direction and pronunciation', 'direction', row?.direction)}</div></details>` +
        '<details><summary>Accessible WebVTT draft</summary><small>Review the caption in a player for collisions. These additions only appear in the accessible draft.</small>' +
        multi('Public speaker label or sound description, including brackets', 'sdh', row?.sdh, 240) +
        select('Draft placement', 'position', {auto:'Player default',top:'Upper area',bottom:'Lower area'},row?.position || 'auto') +
        '</details>' +
        check('Wording or timing still needs bilingual review', 'uncertain', row?.uncertain) +
        (flags ? `<small class="warn">Last check · ${h(flags.warnings.join(' · '))}</small>` : '') +
        (id
          ? `<div class="actions">${button('Split cue', 'splitLine', id, 'tight')}${rows[n + 1] ? button('Merge next', 'mergeLine', id, 'tight') : ''}${button('Remove cue', 'remove', id, 'danger plain tight')}</div>`
          : '') +
        (e.signatures.language
          ? '<small>Saving starts a revision and clears later approvals. Earlier files remain in History.</small>'
          : '') +
        '<div class="dialog-foot">' +
        button('Keep draft', 'keepCue') +
        submit('Save subtitle') +
        (nextMatch(n) ? '<button type="submit" data-advance>Save &amp; next</button>' : '') +
        '</div>',
    ),
  );
  const formNode = $('[data-form=line]');
  formNode.draftStamp = recovered?.stamp;
  if (unfinished() && !ownsDraft(formNode, unfinished())) {
    formNode.insertAdjacentHTML('afterbegin','<small role="status">Another unfinished draft is protected. Autosave is paused. Use Keep draft to replace it or close and choose Recover draft.</small>');
  }
  cueGuide(e.bible.entries, formNode);
  for (const input of [formNode.elements.start, formNode.elements.end]) {
    input.addEventListener('keydown', (ev) => {
      if (!ev.shiftKey || ev.ctrlKey || ev.altKey || ev.metaKey || !arrows.includes(ev.key))
        return;
      ev.preventDefault();
      adjust(input, ev.key === 'ArrowUp' ? 1 : -1);
    });
  }
  if (e.versions.render) bindPreview(formNode, $('#timeline').src, c);
  formNode.elements.en.focus();
  speed();
}
function adjust(input, step) {
  if (!input.validity.valid) return;
  const target = adjacentBoundary(state.ep, input.valueAsNumber, step);
  if (target === input.valueAsNumber) return;
  input.value = target;
  input.dispatchEvent(new Event('input', { bubbles: true }));
}
function speed() {
  const f = $('[data-form=line]');
  if (!f) return;
  const p = readRow(Object.fromEntries(new FormData(f)));
  const e = state.ep;
  const m = feedback(p, e.draft.cues, e.results.conform.clock);
  const o = $('#speed');
  const error =
    !f.elements.start.value || !f.elements.end.value ? 'Enter both times in milliseconds.' : m.error;
  o.textContent =
    error ||
    [
      (m.duration / 1000).toFixed(3) + ' s',
      ((m.count * 1000) / m.duration).toFixed(1) + ' characters/s',
      'longest line ' + m.longest,
      ...m.notes,
    ].join(' · ');
  o.className = error || m.notes.length ? 'warn' : 'muted';
  for (const btn of f.querySelectorAll('[type=submit],[data-act=previewCue]')) btn.disabled = !!error;
}
async function notes() {
  const e = state.ep,
    key = e.versions.language,
    rows = e.draft.cues;
  const res = await fetch(edition('language') + 'api/notes');
  if (!res.ok) throw Error('Open this edition first, then try again.');
  const data = await res.json();
  if (state.ep !== e) return;
  proposals = [];
  for (const item of data) {
    if (item.state !== 'open' || !item.proposal || !item.cue.startsWith('C' + e.id + '-')) continue;
    const old = rows[Number(item.cue.split('-').pop()) - 1];
    if (!old) continue;
    const alt = { ...old },
      p = item.proposal;
    for (const k of p.fields || ['in', 'out', 'en']) alt[k] = k === 'en' ? p.en : at(e, p[k]);
    proposals.push({ key, item, old, alt });
  }
  openDialog(
    'Subtitle proposals',
    proposals
      .map(
        ({ item, old, alt }, j) => `<article class="stack small">
 <strong>${h(item.author)}</strong><p>${h(item.text)}</p><small>${clock(old.in)} – ${clock(old.out)} · ${h(old.en)}</small>
 <p>${clock(alt.in)} – ${clock(alt.out)} · ${h(alt.en)}</p>${button('Open as edit', 'proposal', j)}</article>`,
      )
      .join('<hr>') || '<p>No open subtitle proposals on this version.</p>',
  );
}
function matchReview(entry, e) {
  const c = e.results.conform.clock,
    rows = e.draft.cues;
  return (
    entry &&
    Array.isArray(entry.rows) &&
    entry.rows.length === rows.length &&
    entry.pts === c.lead &&
    entry.duration === c.end &&
    Number.isSafeInteger(entry.start) &&
    entry.start >= 0 &&
    Number.isSafeInteger(entry.stop) &&
    entry.stop - entry.start === c.frames &&
    JSON.stringify(entry.fps) === JSON.stringify(c.fps) &&
    JSON.stringify(entry.aspect) === JSON.stringify(c.aspect) &&
    entry.rows.every((row, i) => row && ['in', 'out', 'en'].every((k) => row[k] === rows[i][k]))
  );
}

function chooseReview(item, library) {
  // Do not submit unrelated rows, paths, waveform data, the original file or saved decisions.
  const { key, title, fps, duration, pts, start, stop, aspect } = item;
  const fields = ['id', 'in', 'out', 'en', 'zh', 'who', 'role', 'style', 'chapter'];
  const times = new Set(['in', 'out']);
  if (
    ![library, key, title].every((v) => typeof v === 'string') ||
    ![duration, pts, start, stop].every(Number.isSafeInteger) ||
    !item.rows.every((r) =>
      fields.every((k) => (times.has(k) ? Number.isSafeInteger(r[k]) : typeof r[k] === 'string')),
    )
  )
    throw Error('Invalid speaker notes. Choose an unmodified review catalog.');
  const rows = item.rows.map((r) => Object.fromEntries(fields.map((k) => [k, r[k]])));
  return { key, title, fps, duration, pts, start, stop, aspect, library, rows };
}

async function reviewFile(input) {
  const file = input.files[0],
    e = state.ep;
  input.value = '';
  if (!file) return;
  if (!file.name.toLowerCase().endsWith('.json') || file.size > 16 * 1024 * 1024)
    throw Error('Use a review library catalog.json of up to 16 MiB.');
  let catalog;
  try {
    catalog = JSON.parse((await file.text()).replace(/^\uFEFF/, '')).catalog;
  } catch {
    throw Error('Choose a readable Studio review library catalog.json.');
  }
  if (!Array.isArray(catalog?.items) || typeof catalog.id !== 'string')
    throw Error('Choose catalog.json from the review library. Notes and recordings use separate backups.');
  if (e !== state.ep || !input.isConnected) return;
  const matches = catalog.items.filter((t) => matchReview(t, e));
  if (matches.length !== 1)
    throw Error(
      matches.length
        ? 'Several cuts match. Use a catalog with only the intended edition. Your draft is unchanged.'
        : 'No matching cut. Check the picture clock, wording and every cue time. Your draft is unchanged.',
    );
  const item = chooseReview(matches[0], catalog.id);
  const data = await action('previewNotes', { item }, e);
  if (e !== state.ep || !input.isConnected) return;
  const summary = Object.entries(data.counts)
    .map(([type, n]) => n + ' ' + kinds[type].toLowerCase())
    .join(' · ');
  openDialog(
    'Check speaker notes',
    form(
      'applyNotes',
      `<div><strong>${h(data.title)}</strong><p>${h(data.cut)} · ${h(data.library)}</p></div>
     <p>${item.rows.length} matching ${item.rows.length === 1 ? 'cue' : 'cues'} · ${h(summary)}</p>
     <p>Speaker, source text, cue type and direction will be added to the draft. English and times stay unchanged. Check ASS styling and sign placement separately. No casting, recordings or approvals transfer.</p>
     <details open><summary>Sample lines</summary>${data.samples.map((sample) => `<div class="stack small"><strong>${h(sample.speaker)} · ${h(kinds[sample.kind])} · ${h(clock(sample.in))}</strong><span>${h(sample.source)}</span><span>${h(sample.en)}</span></div>`).join('<hr>')}</details>
     <small>Any prepared English review and dependent delivery or voice selections will need a fresh check. Earlier editions remain in History.</small>` +
        check('I checked the cut and soundtrack against this review edition.', 'checked', false, true) +
        `<div class="actions">${submit('Add notes to draft')}</div>`,
    ),
  );
  const f = $('[data-form=applyNotes]');
  f.review = { item, ticket: data.ticket, episode: e.id, revision: e.rev };
}
export function initLanguage({ handlers, forms, save, render, run, upload, wrap }) {
  const rep = async (name, p) => {
    remember();
    const submitted = $('[data-form=line]');
    const stamp = submitted?.draftStamp;
    await save(name, p);
    if (
      name === 'cues' && submitted && submitted.draftStamp === stamp && ownsDraft(submitted, unfinished())
    )
      clearCue();
    lastMark = null;
    closeDialog(true);
    await render();
  };
  const change = (rows, alignment) => rep('cues', { alignment, cues: rows.sort((a, b) => a.in - b.in) });
  initTiming(handlers, forms, change, rep);
  initTracks(handlers, forms, change);
  initCutMap(handlers, forms, rep);
  initCaptions(handlers, forms, rep);
  initContinuity(handlers, (item) => {
    closeDialog(true);
    seek(item.start);
    if (item.cue) editor(item.cue);
    else if (!$('#timeline')) toast('Render the picture to listen at ' + clock(item.start));
    else $('#timeline').focus();
  });
  handlers.persistCue = (_, btn) => {
    const k = keyFor(), keep = !persist(), data = unfinished();
    if (keep) {
      localStorage.setItem(k + '.keep','yes');
      if (data) {
        const raw = JSON.stringify({...data,copy:owned(),stamp:tabId+'-'+performance.now()});
        sessionStorage.setItem(k,raw);
        localStorage.setItem(owned(),raw);
      }
    } else {
      localStorage.removeItem(k+'.keep');
      if (data?.copy === owned()) {
        sessionStorage.setItem(k,JSON.stringify({...data,copy:null}));
        localStorage.removeItem(owned());
      }
      toast('Device backup off. Discard any remaining device copies separately.');
    }
    btn.textContent = keep ? 'Use tab only' : 'Keep on this device';
    cueBanner();
  };
  let pendingComparison;
  const showComparison = (saved, current) => {
    const comparison = compareDraft(saved.base, current, saved.row);
    pendingComparison = { comparison, saved, episode: state.ep };
    const show = (x) => h(x === undefined || x === '' ? 'Empty' : String(x));
    const rows = comparison.differences.map(({ key, label, prior, now, mine, choice }) =>
      '<article class="stack"><strong>' + h(label) + '</strong>' +
      (saved.base ? '<small>Original · ' + show(prior) + '</small>' : '') +
      '<div>Episode · ' + show(now) + '</div><div>Draft · ' + show(mine) + '</div>' +
      (choice ? '<small>Keep ' + (choice === 'draft' ? 'draft' : 'episode') + '</small>' :
        '<fieldset><legend>Choose ' + h(label) + '</legend>' +
        ['episode', 'draft'].map(side => '<label><input required type="radio" name="' +
          key + '" value="' + side + '"> Use ' + side + '</label>').join('') + '</fieldset>') +
      '</article>').join('');
    openDialog('Compare subtitle edits', form('compareDraft',
      '<p>The episode changed since this draft. Check the combined wording and times before saving. Both copies remain unchanged until you edit or save.</p>' +
      (rows || '<p>The wording and times already match.</p>') + submit('Review combined subtitle')));
  };
  forms.compareDraft = (choices) => {
    const { comparison, saved, episode } = pendingComparison;
    if (state.ep !== episode || unfinished()?.stamp !== saved.stamp)
      throw Error('The draft or episode changed. Reopen the comparison.');
    const row = resolveDraft(comparison, choices);
    editor(row.id, row, 'Combined draft. Check timing, speaker and wording before saving.', saved);
    menu().dataset.dirty = 'yes';
  };
  const fromLine = () => {
    const f = $('[data-form=line]');
    if (!f.elements.start.checkValidity() || !f.elements.end.checkValidity())
      throw Error('Enter both valid times before editing cue boundaries.');
    return readRow(Object.fromEntries(new FormData(f)));
  };
  const source = () => state.ep.draft.cues;
  menu().addEventListener('discard', () => {
    if (
      state.ep &&
      menu().dataset.dirty &&
      ownsDraft($('[data-form=line]'), unfinished())
    )
      clearCue();
  });
  const ask = () =>
    !source().length ||
    confirm(
      'Replace the current cue list? Earlier verified files remain in History. Export or prepare the current draft first if needed.',
    );
  const draft = async (kind, p = {}) => {
    remember();
    const e = await save('draft', { kind, ...p });
    await run(kind, e);
  };
  Object.assign(handlers, {
    cue: (id) => editor(id),
    keepCue: () => {
      const prev = unfinished();
      if (
        prev &&
        !ownsDraft($('[data-form=line]'),prev) &&
        !confirm('Replace the unfinished subtitle?')
      )
        return;
      if (!storeCue(true)) throw Error('Browser storage unavailable. Copy the text or save the subtitle first.');
      closeDialog(true);
      toast(persist() ? 'Draft kept on this device.' : 'Subtitle kept in this tab. It is still outside the review.');
    },
    copyDraft: i => {
      const item = alternatives[+i];
      if (!item || localStorage.getItem(item.key)!==item.raw) throw Error('This draft changed in another tab.');
      if (unfinished()) throw Error('Save or discard the current tab draft before copying another.');
      sessionStorage.setItem(keyFor(),JSON.stringify({...item.value,copy:null}));
      cueBanner();
      handlers.restoreCue();
    },
    discardDraft: i => {
      const item = alternatives[+i];
      if (!item || !confirm('Discard this device copy? The other tab can still keep its own text.')) return;
      if (localStorage.getItem(item.key)!==item.raw) throw Error('This draft changed in another tab.');
      localStorage.removeItem(item.key);
      cueBanner();
    },
    restoreCue: () => {
      const saved = unfinished();
      if (!saved) return;
      const e = state.ep,
        same = saved.job === e.versions.conform;
      const current = same && e.draft.cues.find(x => x.id === saved.row.id);
      if (!same || (saved.row.id && !current)) {
        openDialog('Draft from an earlier edit',
          '<p>The cut changed or this subtitle was removed. Copy the text into a new subtitle after checking the picture. This draft remains available.</p>' +
          '<pre>' + h(JSON.stringify(saved.row, null, 2)) + '</pre>');
        return;
      }
      if (current && saved.rev !== e.rev) return showComparison(saved, current);
      editor(current?.id || '', { ...saved.row, uncertain: saved.row.uncertain || saved.rev !== e.rev },
        'Recovered draft. Review before saving.', saved);
      menu().dataset.dirty = 'yes';
    },
    discardCue: () => {
      if (confirm('Discard the unfinished subtitle?')) clearCue();
    },
    jump: (id) => seek(Number(id)),
    nudge: (delta) => {
      const e = state.ep,
        c = e.results.conform.clock;
      seekFrame(e, Math.min(c.frames - 1, cursor(e) + Number(delta)));
    },
    mark: (key) => {
      const e = state.ep;
      $('#timeline').pause();
      const c = e.results.conform.clock;
      const point = at(e, key === 'out' && $('#timeline').ended ? c.frames : cursor(e));
      if (key === 'out' && point <= c.lead) throw Error('Move beyond the first frame before marking out.');
      if (key === 'in' && lastMark?.out <= point) lastMark = null;
      if (key === 'out' && lastMark?.in >= point) lastMark = null;
      lastMark = { ...lastMark, [key]: point };
      marks();
    },
    stepTime: (name, button) => adjust(button.form.elements[name], Number(button.dataset.step)),
    previewCue: (_, button) => button.form.preview.toggle(fromLine()),
    spot: (name) => {
      $('[data-form=line]').preview?.stop();
      const f = $('[data-form=line]').elements,
        e = state.ep;
      if (name === 'both') {
        if (lastMark?.in != null) f.start.value = lastMark.in;
        if (lastMark?.out != null) f.end.value = lastMark.out;
      } else f[name].value = name === 'end' && $('#timeline').ended
        ? e.results.conform.clock.end : at(e, cursor(e));
      menu().dataset.dirty = 'yes';
      speed();
      storeCue();
    },
    pickSrt: () => $('#subtitleFile').click(),
    selectReview: () => $('#reviewReference').click(),
    useEmbedded: async column => {
      if (ask()) await rep('embeddedText',{column,replace:true});
    },
    openSrt: async (asset) => {
      if (ask()) await rep('openSrt', { asset, replace: true });
    },
    clearCues: () => setScope('all'),
    blockingCues: () => setScope('required'),
    translate: () => draft('translation'),
    adopt: async (kind) => {
      if (ask())
        await rep('adopt', {
          kind,
          job: state.ep.versions[kind],
          checked: true,
        });
    },
    reviseLanguage: async () => {
      if (confirm('Start a revision? Current voice, mix and delivery decisions will need another review.'))
        await rep('newLanguage', {});
    },
    notes,
    proposal: (id) => {
      const v = proposals[Number(id)];
      if (v?.key !== state.ep.versions.language) throw Error('Open the new proposals first.');
      editor(
        v.old.id,
        v.alt,
        'Proposed by ' + v.item.author + '. Check the new wording and timing before saving.',
      );
      menu().dataset.dirty = 'yes';
    },
    remove: async (id) => {
      if (confirm('Remove this subtitle from the working revision?'))
        await change(source().filter((r) => r.id !== id));
    },
    splitLine: async (id) => {
      const r = fromLine(),
        e = state.ep;
      const t = at(e, cursor(e)),
        mid = t > r.in && t < r.out ? t : at(e, fc(e, (r.in + r.out) / 2));
      const where = $('[name=en]').selectionStart;
      const [num, den] = e.results.conform.clock.fps;
      if (!r.en.slice(0, where).trim() || !r.en.slice(where).trim() ||
          Math.min(mid - r.in, r.out - mid) * num < 1000 * den)
        throw Error(
          'Place the cursor inside the English text. Leave at least one frame on each side of the split.',
        );
      if (
        !confirm('Split at ' + clock(mid) + '? Review both lines. Separate source and dub wording by hand.')
      )
        return;
      await change([
        ...source().filter((x) => x.id !== id),
        { ...r, out: mid, en: r.en.slice(0, where), uncertain: true },
        {
          ...r,
          id: '',
          in: mid,
          en: r.en.slice(where),
          sdh: '',
          uncertain: true,
          source: '',
          dub: '',
          meaning: '',
        },
      ]);
    },
    mergeLine: async (id) => {
      const r = fromLine(),
        n = source()[source().findIndex((x) => x.id === id) + 1];
      if (!n || n.kind !== r.kind || n.speaker !== r.speaker)
        throw Error('Only merge adjacent lines of the same speaker and type.');
      if ((r.position || 'auto') !== (n.position || 'auto')) throw Error('Match the accessible draft placement before merging.');
      if (Boolean(r.dub?.trim()) !== Boolean(n.dub?.trim()))
        throw Error('Only one cue has custom dub wording. Set the dub for both cues or clear both before merging.');
      if (!confirm('Combine both lines for review?')) return;
      const combined = { ...r, out: n.out, uncertain: true };
      // Split cues share a direction. Keep it once on rejoin, while preserving
      // every word of a repeated performance and any distinct directions.
      for (const k of ['en', 'source', 'meaning', 'direction', 'dub', 'sdh']) {
        if (k === 'direction' && r[k] === n[k]) continue;
        combined[k] = [r[k], n[k]].filter(Boolean).join('\n');
      }
      await change([...source().filter((x) => x.id !== id && x.id !== n.id), combined]);
    },
  });
  Object.assign(forms, {
    applyNotes: async (p, f) => {
      const record = f.review;
      if (!record || record.episode !== state.ep.id || record.revision !== state.ep.rev)
        throw Error('Check this draft again. The episode changed.');
      await rep('reviewNotes', {
        item: record.item,
        ticket: record.ticket,
        checked: !!p.checked,
      });
      toast('Speaker notes added. Check the wording and casting before approval.');
    },
    line: async (p, _form, submitter) => {
      const episode = state.ep.id;
      const advance = submitter?.hasAttribute('data-advance');
      await change([...source().filter((x) => x.id !== p.id), readRow(p)]);
      if (state.ep?.id !== episode || state.panel !== 'english' || !p.id) return;
      const n = source().findIndex((x) => x.id === p.id);
      if (n < 0) return;
      const next = nextMatch(n);
      const current = $('#cueList').children[n];
      const target = advance || current.hidden ? next : current.querySelector('.cue');
      if (target) {
        target.focus({ preventScroll: true });
        target.scrollIntoView({ block: 'nearest' });
      } else $('#cueScope').focus();
      if (!advance) return;
      if (!next) return toast('Saved. No more matching cues after this one.');
      const row = source().find((x) => x.id === next.dataset.id);
      seek(row.in);
      editor(row.id);
    },
    listen: (p) => {
      if (!p.language) throw Error('Choose the language you hear.');
      return draft('transcript', p);
    },
    terms: (p) => rep('terms', p),
    signLanguage: (p) =>
      rep('signLanguage', {
        ...p,
        checked: !!p.checked,
        job: state.ep.versions.language,
      }),
  });
  document.addEventListener('input', (ev) => {
    if (ev.target.id === 'query') filterList();
    if (ev.target.closest('[data-form=line]')) {
      speed();
      storeCue();
    }
  });
  document.addEventListener('change', (ev) => {
    if (ev.target.id === 'cueScope') filterList();
    if (ev.target.id === 'reviewReference') wrap(() => reviewFile(ev.target));
    if (ev.target.id === 'subtitleFile')
      wrap(async () => {
        await upload(ev.target.files[0], 'english');
        if ($('#subtitleFile')) {
          $('#originalSubs').open = true;
          toast('File saved. Select Use SRT to open it as a draft.');
        }
      });
  });
}
