import {
  $,
  action,
  button,
  closeDialog,
  form,
  h,
  input,
  menu,
  openDialog,
  select,
  state,
  submit,
  toast,
} from './ui.js';
import { download } from './timing.js';
import { containingFrame } from './cue-review.js';

const fields = {
  source: 'Preferred source name or term',
  english: 'English',
  aliases: 'Aliases separated by commas',
  pronunciation: 'Pronunciation',
  dialect: 'Dialect or language',
  relations: 'Relationships',
  usage: 'Register and speech patterns',
  context: 'Cultural and continuity notes',
};
const tracks = {
  picture: 'Picture',
  captions: 'Subtitles',
  voice: 'Performance',
  mix: 'Mix',
  delivery: 'Delivery',
};
const severity = { block: 'Hold release', review: 'Review', note: 'Note' };
export const blocking = (e) =>
  e.issues.entries.filter((x) => x.severity === 'block' && x.state !== 'closed').length;

function bible(e) {
  const rows = e.bible.entries;
  const list = rows.map((x) => {
    const names = [x.source, ...x.aliases.split(',')].map((a) => a.trim()).filter(Boolean);
    const flags = e.draft.cues.flatMap((c, i) =>
      names.some((n) => c.source.includes(n)) && !c.en.includes(x.english) ? [i + 1] : [],
    );
    return `<details><summary>${h(x.source)} · ${h(x.english)} ${flags.length ? '· ' + flags.length + ' to check' : ''}</summary>
    ${Object.keys(fields)
      .filter((k) => x[k])
      .map((k) => `<p><strong>${fields[k]}</strong> ${h(x[k])}</p>`)
      .join('')}
    ${flags.length ? '<small>Review possible differences in cues ' + flags.join(', ') + '</small>' : ''}
    <div class="actions">${button('Edit entry', 'term', x.id) + button('Remove', 'removeTerm', x.id, 'plain')}</div></details>`;
  });
  openDialog(
    'Series bible',
    '<p>Shared across this project. Name checks use literal spelling and never replace dialogue.</p>' +
      '<div class="actions">' +
      button('New entry', 'term') +
      button('Export bible', 'exportBible') +
      '</div>' +
      list.join(''),
  );
}

const owner = (item) =>
  input('Assigned to', 'owner', item?.owner, 'maxlength="72"') +
  input('Due', 'due', item?.due, 'type="date"');
const note = (label) =>
  '<label>' + label + '<textarea required name="note" maxlength="600"></textarea></label>';
const axes = ['x', 'y', 'w', 'h'];
function markFields() {
  return (
    '<details id="markBox"><summary>Mark a detail on the reference</summary>' +
    '<p>Load the selected frame. Drag a box or enter source pixels. Changing frames clears the box. Clear all four values to omit the mark.</p>' +
    button('Load reference frame', 'markFrame') +
    '<div id="markPreview"></div>' +
    '<div class="actions">' +
    ['Left', 'Top', 'Width', 'Height']
      .map((label, i) => input(label, 'mark' + axes[i], '', 'type="number" min="' + (i < 2 ? 0 : 1) + '"'))
      .join('') +
    '</div></details>'
  );
}
function markedImage(e, frame, area = {}) {
  const [w, height] = e.results.conform.localSize;
  return `<div class="artboard"><img draggable="false" alt="Reference frame ${frame}" src="/v1/frames/${e.versions.conform}/${frame}.png">
    <svg aria-hidden="true" viewBox="0 0 ${w} ${height}" preserveAspectRatio="none">
    <rect x="${area.x || 0}" y="${area.y || 0}" width="${area.w || 0}" height="${area.h || 0}"/></svg></div>`;
}
function bindMark(e) {
  const f = $('[data-form=fileIssue]');
  const preview = $('#markPreview');
  const [w, height] = e.results.conform.localSize;
  const fields = axes.map((k) => f.elements['mark' + k]);
  f.elements.frame.addEventListener('input', () => {
    preview.replaceChildren();
    fields.forEach((field) => (field.value = ''));
  });
  function draw() {
    const rect = preview.querySelector('rect');
    if (!rect) return;
    ['x', 'y', 'width', 'height'].forEach((key, i) => rect.setAttribute(key, fields[i].value || 0));
  }
  fields.forEach((field) => field.addEventListener('input', draw));
  f.loadMark = () => {
    if (!f.elements.frame.reportValidity()) return;
    preview.innerHTML = markedImage(e, Number(f.elements.frame.value));
    draw();
    const svg = preview.querySelector('svg');
    function point(event) {
      const rect = svg.getBoundingClientRect();
      const coord = (value, dim, scale) => Math.min(dim - 1, Math.max(0, Math.floor((value * dim) / scale)));
      return [
        coord(event.clientX - rect.left, w, rect.width),
        coord(event.clientY - rect.top, height, rect.height),
      ];
    }
    svg.onpointerdown = (event) => {
      if (!event.isPrimary || event.button || !preview.querySelector('img').naturalWidth) return;
      const [x, y] = point(event);
      svg.setPointerCapture(event.pointerId);
      svg.onpointermove = (move) => {
        if (move.pointerId !== event.pointerId) return;
        const [a, b] = point(move);
        [Math.min(a, x), Math.min(b, y), Math.abs(a - x) + 1, Math.abs(b - y) + 1].forEach(
          (v, i) => (fields[i].value = v),
        );
        draw();
        fields[0].dispatchEvent(new Event('input', { bubbles: true }));
      };
      svg.onlostpointercapture = () => (svg.onpointermove = null);
      svg.onpointermove(event);
    };
  };
}

function issues(e, from) {
  const c = e.results.conform?.clock,
    video = $('#timeline') || $('#actorVideo');
  const f = from?.frame ?? (video && c ? containingFrame(e, video.currentTime) : 0);
  const rows = e.issues.entries;
  openDialog(
    'Quality review',
    `<p>${blocking(e)} open release holds. A hold withdraws active release approval. Each repair needs a recheck.</p>
    <div class="actions">${button('Export findings', 'exportIssues')}</div>
    ${
      c
        ? '<details><summary>New finding</summary>' +
          form(
            'fileIssue',
            select('Track', 'track', tracks, 'picture') +
              select('Severity', 'severity', severity, 'review') +
              input('Reference frame', 'frame', f, `type="number" min="0" max="${c.frames - 1}" required`) +
              markFields() +
              owner() +
              note('Observation, comparison and proposed repair') +
              submit('File finding'),
          ) +
          '</details>'
        : '<small>Build a reference to file findings.</small>'
    }
    ${input('Filter by assignment, track or status', 'issueFilter', '', 'type="search"')}
    ${rows
      .map(
        (
          x,
        ) => `<details class="finding"><summary>${h(tracks[x.track])} · frame ${x.frame} · ${h(severity[x.severity])} · ${h(x.state)} · ${h(x.owner || 'Unassigned')} ${h(x.due)}</summary>
      ${x.inspected && ![e.versions.sample,e.versions.render].includes(x.inspected) ? '<p>Earlier treatment. Compare the current edition again.</p>' : ''}
      ${x.reference !== e.versions.conform ? '<p>Earlier cut. Confirm the frame on this reference.</p>' : ''}
      ${
        x.area
          ? '<p>Source pixels · ' +
            axes.map((k) => k + ' ' + x.area[k]).join(' · ') +
            '</p>' +
            (x.reference === e.versions.conform ? button('Inspect mark', 'viewMark', x.id) : '')
          : ''
      }
      ${x.thread.map((r) => `<article><small>${h(r.author)} · r${r.revision} · ${h(r.state)} · ${h(r.at)}</small><p>${h(r.note)}</p></article>`).join('')}
      ${form(
        'replyIssue',
        '<input type="hidden" name="id" value="' +
          h(x.id) +
          '">' +
          owner(x) +
          select(
            'Disposition',
            'state',
            {
              open: 'Open',
              recheck: 'Ready for recheck',
              ...(x.state === 'recheck' ? { closed: 'Verified and closed' } : {}),
            },
            x.state,
          ) +
          note('Response and recheck evidence') +
          submit('Post response'),
      )}</details>`,
      )
      .join('')}`,
  );
  if (c) bindMark(e);
  if (from) {
    const form = $('[data-form=fileIssue]');
    form.closest('details').open = true;
    form.elements.frame.readOnly = true;
    form.elements.note.value = from.note + ' · ';
    form.inspected = from.job;
    if (from.area) {
      for (const axis of axes) form.elements['mark'+axis].value = from.area[axis];
      $('#markBox').open = true;
      form.loadMark();
    }
    form.elements.note.focus();
    form.elements.note.dispatchEvent(new Event('input',{bubbles:true}));
  }
  for (const f of menu().querySelectorAll('form'))
    f.oninput = () => {
      for (const other of menu().querySelectorAll('form'))
        if (other !== f) for (const el of other.elements) el.disabled = true;
    };
  $('[name=issueFilter]').oninput = (event) => {
    event.stopPropagation();
    for (const row of menu().querySelectorAll('.finding'))
      row.hidden = !row
        .querySelector('summary')
        .textContent.toLowerCase()
        .includes(event.target.value.toLowerCase());
  };
}

export function initNotes({ handlers, forms, render }) {
  async function send(name, p, shared) {
    const e = state.ep;

    await action(name, { ...p, bookRev: (shared ? e.bible : e.issues).rev });
    closeDialog(true);
    await render();
    toast('Saved.');
  }
  Object.assign(handlers, {
    bible: () => bible(state.ep),
    quality: () => issues(state.ep),
    fromInspection: from => issues(state.ep, from),
    markFrame: () => $('[data-form=fileIssue]').loadMark(),
    viewMark: (id, btn) => {
      const x = state.ep.issues.entries.find((row) => row.id === id);
      if (x?.area && x.reference === state.ep.versions.conform)
        btn.outerHTML = markedImage(state.ep, x.frame, x.area);
    },
    exportBible: () => download('series-bible.json', JSON.stringify(state.ep.bible, null, 2)),
    exportIssues: () => download('qc-' + state.ep.id + '.json', JSON.stringify(state.ep.issues, null, 2)),
    term: (id) => {
      const row = state.ep.bible.entries.find((r) => r.id === id);
      openDialog(
        row ? 'Edit entry' : 'New entry',
        form(
          'saveTerm',
          '<input type="hidden" name="id" value="' +
            h(id) +
            '">' +
            Object.entries(fields)
              .map(([k, label]) =>
                input(
                  label,
                  k,
                  row?.[k],
                  'maxlength="' +
                    (['usage', 'context'].includes(k) ? 400 : 128) +
                    '"' +
                    (['source', 'english'].includes(k) ? ' required' : ''),
                ),
              )
              .join('') +
            submit('Save entry'),
        ),
      );
    },
    removeTerm: (id) =>
      confirm('Remove this entry for the entire project?') && send('removeTerm', { id }, true),
    findTranslation: async () => {
      const target = $('#matches'),
        source = $('[data-form=line] [name=source]').value;
      const { matches } = await action('findTranslation', { source, similar: true });
      if (!target.isConnected || source !== $('[data-form=line] [name=source]').value) return;
      target.innerHTML =
        matches
          .map(
            (x) =>
              `<article>${x.similarity ? '<strong>Similar source · ' + x.similarity + '% overlap</strong><p>' + h(x.source) + '</p>' : '<strong>Exact source</strong>'}<small>${h(x.episode)} · r${x.revision} · ${x.start} ms · ${h(x.speaker)}</small><p>${h(x.english)}</p></article>`,
          )
          .join('') || 'No approved matching source lines in other episodes of this language.';
    },
  });
  forms.saveTerm = (p) => send('saveTerm', p, true);
  forms.fileIssue = (p, form) => {
    if (form.inspected) p.inspected = form.inspected;
    const values = axes.map((k) => p['mark' + k]);
    if (values.some(Boolean)) {
      if (!values.every(Boolean)) throw Error('Enter all four mark coordinates or clear them.');
      p.area = Object.fromEntries(axes.map((k, i) => [k, +values[i]]));
      p.reference = state.ep.versions.conform;
    }
    return send('fileIssue', { ...p, frame: +p.frame }, false);
  };
  forms.replyIssue = (p) => send('replyIssue', p, false);
  document.addEventListener('input', (ev) => {
    if (ev.target.closest('[data-form=line] [name=source]')) $('#matches')?.replaceChildren();
  });
}
