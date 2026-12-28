import {
  $, el, h, state, button, link, field, input, form, check, select, chip,
  edition, menu, openDialog, closeDialog, running, toast, showError,
} from './ui.js';

import { mountDetail } from './detail.js';

const saved = (e, row) => e.inspections?.[e.inspection.kind]?.[row.shot];
const stateOf = (e, row) => saved(e, row)?.verdict || 'open';
const label = { open: 'Unchecked', checked: 'Checked', repair: 'Needs repair' };
const done = (e, row) => stateOf(e, row) === 'checked';
export const complete = (e) => !e.inspection.truncated && e.inspection.rows.every((r) => done(e, r));

function progress(e) {
  const rows = e.inspection.rows;
  const checked = rows.filter((r) => done(e, r)).length;
  const repairs = rows.filter((r) => stateOf(e, r) === 'repair').length;
  return `<div class="stack small">
    <div class="split"><strong>${checked} of ${rows.length} ${rows.length === 1 ? 'shot' : 'shots'} checked</strong>
    ${repairs ? chip(repairs + (repairs === 1 ? ' needs repair' : ' need repair'), 'attention') : ''}</div>
    <progress max="${rows.length}" value="${checked}" aria-label="Shots checked"></progress>
  </div>`;
}

function warningList(e, detector = '', page = 0) {
  const q = e.inspection;
  const warnings = e.results[q.kind].warnings;
  const entries = q.ranked.filter(i => !detector || warnings[i].kind === detector);
  const start = page * 6;
  const end = Math.min(start + 6, entries.length);
  return `<small role="status">Warnings ${start + 1}–${end} of ${entries.length}</small>
    ${entries.slice(start, end).map(i => {
      const z = warnings[i];
      const row = q.rows.find(r => r.first <= z.frame && z.frame < r.end);
      const score = z.threshold ? ' · ' + (z.score / z.threshold).toFixed(2) + '× threshold' : '';
      return `<div class="split"><span>${h(z.kind)}${score}<br>
        <small>Shot ${row.shot} · ${label[stateOf(e, row)]}</small></span>
        ${button('Inspect frame ' + z.frame, 'inspectWarning', i, 'tight')}</div>`;
    }).join('')}
    <div class="actions">
      ${start ? button('Previous warnings', 'pageWarnings', page - 1, 'tight') : ''}
      ${end < entries.length ? button('Next warnings', 'pageWarnings', page + 1, 'tight') : ''}
    </div>`;
}

function rankedReview(e) {
  const q = e.inspection;
  if (!q.ranked?.length) return '';
  const types = new Set(e.results[q.kind].warnings.map(z => z.kind));
  const detectors = { '': 'All detectors', ...Object.fromEntries([...types].sort().map(k => [k,k])) };
  return `<details><summary>Ranked picture warnings (${q.ranked.length})</summary>
    <p>New black frames and possible freezes come first, then the largest multiples of each trigger.
    Inspect the pair before deciding. Filters leave every required check in place.</p>
    ${select('Detector', 'warningKind', detectors, '')}
    <div class="stack small" id="rankedWarnings" tabindex="-1">${warningList(e)}</div></details>`;
}

export function checklist(e) {
  const q = e.inspection;
  const sign = e.signatures[q.stage];
  const flagged = q.rows.filter((r) => r.flags.length).length;
  const source = q.basis === 'suggested' ? 'Suggested cuts' : q.basis === 'edited' ? 'Your cuts' : 'One continuous range';
  const warning = q.truncated
    ? 'Cut detection stopped early. Use Edit shots to correct and save all boundaries, then rebuild. For more than 2,000 shots, use shorter sections.'
    : 'Check the cuts and watch each shot in motion, including unflagged shots.';
  const legacy = sign && !sign.inspection;
  return `<div class="stack small checks">
    ${rankedReview(e)}
    ${legacy ? '<strong>Earlier approval · no individual shot checks</strong>' : progress(e)}
    <small>${source} · ${flagged} flagged${q.kind === 'sample' ? ' · sample only' : ''}. ${warning}</small>
    <div class="actions">${button(sign ? 'View shot review' : complete(e) ? 'Review decisions' : 'Review shots', 'reviewShots', '', sign || complete(e) ? 'tight' : 'primary')}
    ${link('Shot report', '/v1/episodes/' + e.id + '/inspection/' + q.job, 'plain tight', true)}
    ${sign && !running() ? button('Reopen checks', 'reopenChecks', '', 'plain tight') : ''}</div>
  </div>`;
}

// Each view holds the immutable job, episode and revision it was opened against.
let view;
function firstOpen(e) {
  const rows = e.inspection.rows;
  return rows.find((r) => r.flags.length && stateOf(e, r) === 'open')
    || rows.find((r) => stateOf(e, r) === 'open')
    || rows.find((r) => !done(e, r));
}
function allowedToLeave() {
  if (menu().dataset.dirty && !confirm('Discard the unsaved shot note or decision?')) return false;
  delete menu().dataset.dirty;
  return true;
}
function openShot(row, at, reviewer = '', fit = true, preferred = null) {
  const e = state.ep, q = e.inspection;
  if (!row || !allowedToLeave()) return;
  if ($('main [data-edited]')) throw Error('Save the changes on the Picture page before reviewing shots.');
  const prior = saved(e, row);
  if (!reviewer && prior) reviewer = prior.name;
  const flags = row.flags.map((i) => e.results[q.kind].warnings[i]);
  const selectedFlag = row.flags.indexOf(preferred);
  if (selectedFlag > 0) flags.unshift(...flags.splice(selectedFlag, 1));
  const locked = !!e.signatures[q.stage] || !!running();
  const frames = [...new Set(flags.map((z) => z.frame))].sort((a, b) => a - b);
  const mid = Math.floor((row.first + row.end - 1) / 2);
  const choices = Object.fromEntries(q.rows.map((r) => [r.shot,
    'Shot ' + r.shot + ' · ' + label[stateOf(e, r)] + (r.flags.length ? ' · flagged' : ''),
  ]));
  view = { e, q, row, frames, flags, mid, locked, fit, visible: true, visited: new Set() };
  const selected = at ?? prior?.frame ?? frames[0] ?? mid;
  const earlier = prior
    ? `<p class="previous-check">${h(label[prior.verdict])} by ${h(prior.name)} · frame ${prior.frame}${prior.note ? ' · ' + h(prior.note) : ''}</p>`
    : '';
  const actions = locked ? '' : form('resolveShot',
    `<div class="review-fields">${input('Reviewer', 'name', reviewer, 'required maxlength="64" autocomplete="off"')}
    ${field('Observation or correction', '<textarea rows="2" name="note" maxlength="400" placeholder="Describe any flag, expression change or repair"></textarea>')}</div>
    ${check('I checked motion, cuts, faces, hands and fine lines against the source.', 'checked')}
    <div class="split"><small id="reviewHint" role="status"></small>
    <div class="actions"><button type="submit" value="repair" disabled>Needs repair</button>
    <button type="submit" value="checked" class="primary" disabled>Checked &amp; next</button></div></div>`);
  openDialog(q.kind === 'sample' ? 'Sample · shot review' : 'Full render · shot review',
    `<div class="stack small" id="shotReview">
      <div class="review-toolbar">
        ${select('Compare shot', 'compareShot', choices, row.shot)}
        <div class="stack small">${progress(e)}<small>Source frames ${row.first}–${row.end - 1} · ${row.end - row.first} frames</small></div>
        ${button('Next unchecked', 'nextUnchecked', '', 'tight')}
      </div>
      <div class="actions checks-nav">
        ${button('First', 'goStill', row.first, 'tight')}
        ${button('Middle', 'goStill', mid, 'tight')}
        ${button('Last', 'goStill', row.end - 1, 'tight')}
        ${button('−1 frame', 'stepStill', -1, 'tight')}
        <strong id="frameStatus" aria-live="polite"></strong>
        ${button('+1 frame', 'stepStill', 1, 'tight')}
        ${button(fit ? 'Show 100%' : 'Fit both', 'fit', '', 'tight')}
        <button type="button" class="tight" data-act="detailToggle" disabled aria-controls="detailPanel" aria-pressed="false">Inspect detail</button>
        ${flags.length ? button('Hide markers', 'markers', '', 'tight') : ''}
      </div>
      ${flags.length ? '<div id="markers" class="actions limit" aria-label="Frames to inspect"></div>' : ''}
      <div id="paired"></div>
      <section id="detailPanel" tabindex="0" aria-label="Matched detail. Arrow keys to pan." hidden>
        <div class="split"><output></output><div class="actions">
        <button type="button" class="tight" data-zoom="-1">Zoom out</button><button type="button" class="tight" data-zoom="1">Zoom in</button></div></div>
        <div class="detail-crops"><div>Reference<canvas width="480" height="480" aria-label="Reference detail"></canvas></div>
        <div>Treatment<canvas width="480" height="480" aria-label="Treatment detail"></canvas></div></div>
        <small>Click either picture to move. Focus here and use arrows to pan, Shift for one source pixel. The area stays fixed as you step.</small>
      </section>
      <div class="split"><a class="btn tight" id="playShot" target="_blank" rel="noopener">Watch in motion ↗</a>
        <small>At 100% you see stored pixels. Check display shape in motion.</small>
        ${button('Send frame to QC','frameIssue','','tight')}
        ${button('Edit this shot', 'editInspected', '', 'plain tight')}</div>
      ${earlier}${actions}
    </div>`, 'wide');
  $('[data-act=nextUnchecked]').disabled = !q.rows.some((r) => r !== row && !done(e, r));
  menu().scrollTop = 0;
  paint(selected);
}

function lockstep(panes, target, size) {
  let scrolling = false;
  panes.forEach((pane, i) => {
    if (target) {
      const img = pane.querySelector('img');
      pane.scrollLeft = ((target.x + target.w / 2) * img.width) / size[0] - pane.clientWidth / 2;
      pane.scrollTop = ((target.y + target.h / 2) * img.height) / size[1] - pane.clientHeight / 2;
    }
    pane.addEventListener('scroll', () => {
      if (scrolling) return;
      scrolling = true;
      const other = panes[1 - i];
      for (const [axis, span] of [['Left', 'Width'], ['Top', 'Height']]) {
        const range = (x) => Math.max(0, x['scroll' + span] - x['client' + span]);
        other['scroll' + axis] = (pane['scroll' + axis] / Math.max(1, range(pane))) * range(other);
      }
      requestAnimationFrame(() => (scrolling = false));
    });
  });
}
function updateButtons(v, ready) {
  $('[data-act=frameIssue]').disabled = !ready;
  const left = v.frames.filter((n) => !v.visited.has(n));
  const nav = $('#markers');
  if (nav) nav.innerHTML = v.frames.map((n) => {
    const tags = [...new Set(v.flags.filter((z) => z.frame === n).map((z) => z.kind))];
    return button((v.visited.has(n) ? 'Viewed · ' : '') + n + ' · ' + tags.join(', '), 'goStill', n,
      n === v.at ? 'tight current-marker' : 'tight');
  }).join('');
  if (v.locked) return;
  $('#reviewHint').textContent = !ready ? 'Loading the frame pair…' : left.length
    ? left.length + (left.length === 1 ? ' flagged frame left.' : ' flagged frames left.') + ' Select each marker to inspect it.'
    : v.flags.length ? 'Explain the flagged detail before saving.' : 'Record any loss before proceeding.';
  $('[data-form=resolveShot] [value=checked]').disabled = !ready || left.length > 0;
  $('[data-form=resolveShot] [value=repair]').disabled = !ready;
}
function paint(at) {
  const v = view, { q, e, row } = v;
  if (at < row.first || at >= row.end) return;
  const flags = v.flags.filter((z) => z.frame === at);
  const [w, height] = e.results.conform.localSize;
  const boxes = flags.map((z) => `<span class="locator" aria-hidden="true" style="left:${100 * z.x / w}%;top:${100 * z.y / height}%;width:${100 * z.w / w}%;height:${100 * z.h / height}%"></span>`).join('');
  const local = at - e.results[q.kind].range[0];
  const pairs = [['Reference', q.source, at], ['Treatment', q.job, local]];
  v.at = at;
  v.ready = false;
  $('#detailPanel').hidden = true;
  $('[data-act=detailToggle]').disabled = true;
  updateButtons(v, false);
  $('#frameStatus').textContent = 'Frame ' + at;
  for (const b of el('[data-act=stepStill]')) {
    const target = at + Number(b.dataset.id);
    b.disabled = target < row.first || target >= row.end;
  }
  const variant = e.results[q.kind].control ? 'c' : 'b';
  $('#playShot').href = edition(q.kind, e) + '#cut=C' + e.id + '&f=' + local + '&v=' + variant + '&panel=picture';
  $('#paired').innerHTML = `<div class="grid plates${v.fit ? ' fit' : ''}${v.visible ? '' : ' unmarked'}">${pairs.map(([title, id, n]) => {
    const url = '/v1/frames/' + id + '/' + n + '.png';
    return `<div class="stack small"><div class="split"><h3>${title}</h3>${link('Original pixels ↗', url, 'plain tight', true)}</div>
      <div class="pixels" tabindex="0" aria-label="${title} at frame ${at}"><div class="zoom">
        <img src="${url}" alt="${title} at frame ${at}">${boxes}
      </div></div></div>`;
  }).join('')}</div>`;
  const pair = $('.plates');
  Promise.all(el('img', pair).map((pic) => pic.decode())).then(() => {
    if (!pair.isConnected || v !== view || !menu().open) return;
    v.ready = true;
    if (flags.length) v.visited.add(at);
    updateButtons(v, true);
    lockstep(el('.pixels', pair), flags[0], [w, height]);
    mountDetail(v,pair);
  }).catch(() => {
    if (!pair.isConnected || v !== view || !menu().open) return;
    showError(Error('One of these frames did not load. Reopen this frame or verify the edition before deciding.'));
    if (!v.locked) $('#reviewHint').textContent = 'Frame pair unavailable.';
  });
}

export function initInspection({ handlers, forms, save, render }) {
  Object.assign(handlers, {
    inspectWarning: (id) => {
      const e = state.ep;
      const q = e.inspection;
      const z = e.results[q.kind].warnings[Number(id)];
      const row = q.rows.find(r => r.first <= z.frame && z.frame < r.end);
      openShot(row, z.frame, '', true, Number(id));
    },
    pageWarnings: (id) => {
      const panel = $('#rankedWarnings');
      panel.innerHTML = warningList(state.ep, $('[name=warningKind]').value, Number(id));
      panel.focus();
    },
    reviewShots: () => openShot(firstOpen(state.ep) || state.ep.inspection.rows[0]),
    inspect: (at) => openShot(state.ep.inspection.rows.find((r) => r.first <= +at && +at < r.end), +at, '', false),
    goStill: (at) => paint(+at),
    stepStill: (by) => paint(view.at + +by),
    nextUnchecked: () => {
      const { e, row, q } = view;
      const start = q.rows.indexOf(row) + 1;
      openShot([...q.rows.slice(start), ...q.rows.slice(0, start)].find((r) => !done(e, r)));
    },
    frameIssue: () => {
      if (state.ep !== view.e || !view.ready || !allowedToLeave()) return;
      const flags = view.flags.filter(z => z.frame === view.at);
      const tags = [...new Set(flags.map(z=>z.kind))].join(', ');
      const note = view.q.kind+' · shot '+view.row.shot+(tags ? ' · '+tags : '');
      handlers.fromInspection({frame:view.at,note,area:flags[0],job:view.q.job});
    },
    editInspected: () => {
      if (!allowedToLeave()) return;
      closeDialog(true);
      handlers.editFromReview(view.at);
    },
    markers: (_, btn) => {
      view.visible = !view.visible;
      btn.textContent = $('.plates').classList.toggle('unmarked') ? 'Show markers' : 'Hide markers';
    },
    fit: (_, btn) => {
      view.fit = !view.fit;
      btn.textContent = $('.plates').classList.toggle('fit') ? 'Show 100%' : 'Fit both';
      const z = view.flags.find((flag) => flag.frame === view.at);
      if (z) {
        const [w, h] = view.e.results.conform.localSize;
        for (const pane of el('.pixels')) {
          const img = pane.querySelector('img');
          pane.scrollTop = ((z.y + z.h / 2) * img.height) / h - pane.clientHeight / 2;
          pane.scrollLeft = ((z.x + z.w / 2) * img.width) / w - pane.clientWidth / 2;
        }
      }
    },
    reopenChecks: async () => {
      if (!confirm('Reopen every shot in this comparison? This clears the active approval and delivery. The earlier decisions remain in History.')) return;
      await save('reopenPicture', {job: state.ep.inspection.job, confirmed: true});
      await render();
    },
  });
  forms.resolveShot = async (p, formNode, submitter) => {
    const { e, q, row, at, visited, ready } = view;
    if (!formNode.isConnected || e.id !== state.ep?.id) throw Error('Reopen this shot before saving.');
    const verdict = submitter?.value;
    if (!ready || view.locked || !['checked', 'repair'].includes(verdict)) return;
    if (verdict === 'checked' && !p.checked) throw Error('Confirm the shot in motion before marking it checked.');
    if (!p.note.trim() && (row.flags.length || verdict === 'repair' || stateOf(e, row) === 'repair'))
      throw Error('Describe the issue or explain why the flagged detail is acceptable.');
    await save('reviewShot', {
      job: q.job, shot: row.shot, seen: [...visited], frame: at, verdict,
      name: p.name, note: p.note, checked: !!p.checked,
    }, e);
    await render();
    closeDialog(true);
    if (state.ep?.id !== e.id || state.ep.inspection?.job !== q.job) return;
    const next = firstOpen(state.ep);
    if (next && stateOf(state.ep, next) === 'open') openShot(next, undefined, p.name, view.fit);
    else if (!next && q.truncated) toast('Correct and save the missing cuts before approval.');
    else toast(next ? 'Review saved. Resolve the remaining repairs before signing.' : 'All shots checked. Review the complete comparison before signing.');
  };
  document.addEventListener('change', (ev) => {
    const input = ev.target;
    if (input.name === 'warningKind') {
      $('#rankedWarnings').innerHTML = warningList(state.ep, input.value);
      return;
    }
    if (input.name !== 'compareShot') return;
    const to = view.q.rows.find((r) => r.shot === Number(input.value));
    if (state.busy || !to) input.value = String(view.row.shot);
    else {
      openShot(to);
      if (input.isConnected) input.value = String(view.row.shot);
    }
  });
}
