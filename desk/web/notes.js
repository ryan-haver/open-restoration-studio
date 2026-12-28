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
function issues(e) {
  const c = e.results.conform?.clock,
    video = $('#timeline') || $('#actorVideo');
  const f = video && c ? containingFrame(e, video.currentTime) : 0;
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
      ${x.reference !== e.versions.conform ? '<p>Earlier cut. Confirm the frame on this reference.</p>' : ''}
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
      const { matches } = await action('findTranslation', { source });
      if (!target.isConnected || source !== $('[data-form=line] [name=source]').value) return;
      target.innerHTML =
        matches
          .map(
            (x) =>
              `<article><small>${h(x.episode)} · r${x.revision} · ${x.start} ms · ${h(x.speaker)}</small><p>${h(x.english)}</p></article>`,
          )
          .join('') || 'No approved matching source lines in other episodes of this language.';
    },
  });
  forms.saveTerm = (p) => send('saveTerm', p, true);
  forms.fileIssue = (p) => send('fileIssue', { ...p, frame: +p.frame }, false);
  forms.replyIssue = (p) => send('replyIssue', p, false);
  document.addEventListener('input', (ev) => {
    if (ev.target.closest('[data-form=line] [name=source]')) $('#matches')?.replaceChildren();
  });
}
