import { button, h, clock, chip, openDialog } from './ui.js';

// Session lists are a view of the current script, never an independent cast or approval.
export function sessions(e) {
  const roles = new Map();
  const waiting = new Set(e.takes.filter((t) => t.current).map((t) => t.cue));
  let n = 0;
  for (const row of e.draft.cues) {
    if (!['dialogue', 'narration'].includes(row.kind)) continue;
    const speaker = row.speaker;
    if (!roles.has(speaker))
      roles.set(speaker, {
        speaker,
        member: Object.hasOwn(e.draft.cast, speaker) ? e.draft.cast[speaker] : null,
        lines: [],
        selected: 0,
        ready: 0,
      });
    const group = roles.get(speaker);
    const selected = !!e.draft.selected[row.id];
    const ready = !selected && waiting.has(row.id);
    if (selected) group.selected++;
    if (ready) group.ready++;
    group.lines.push({ row, number: ++n, selected, ready });
  }
  return Array.from(roles.values());
}

export function sessionSheet(e) {
  const groups = sessions(e);
  const role = (g, i) => {
    const member = g.member;
    const missing = g.lines.length - g.selected - g.ready;
    const credit = member
      ? (member.kind === 'stock' ? 'Local voice · ' + member.preset + ' · ' + member.pace + '%' : 'Actor') +
        ' · ' +
        member.credit
      : g.speaker
        ? 'Needs casting'
        : 'Assign in English';
    const permission = member
      ? chip(
          member.scope === 'release' ? 'Cleared' : 'Review only',
          member.scope === 'release' ? '' : 'attention',
        )
      : '';
    return `<details class="stack small" ${groups.length === 1 ? 'open' : ''}><summary>${h(g.speaker || 'Unassigned')} · ${g.selected} / ${g.lines.length} selected</summary>
    <div class="split"><strong>${h(credit)}</strong>${permission}</div>
    ${member?.pronunciation ? `<small>${h(member.pronunciation)}</small>` : ''}
    <small>${missing} without takes · ${g.ready} to audition</small>
    <div class="actions">${button('Work on these lines', 'actorSession', i, 'tight')}</div>
    <div class="cues">${g.lines
      .map(
        ({ row, number, selected, ready }) => `<article class="stack small">
      <div class="split">${button('Line ' + number + ' · ' + clock(row.in), 'sessionLine', row.id, 'tight')}<small>${((row.out - row.in) / 1000).toFixed(2)} s · ${selected ? 'Selected' : ready ? 'Audition' : 'No take'}</small></div>
      <p class="script-line">${h(row.dub || row.en)}</p>${row.direction ? `<small>${h(row.direction)}</small>` : ''}</article>`,
      )
      .join('')}</div></details>`;
  };
  openDialog(
    'Recording sessions',
    `<p>Choose a character to work through their lines in script order. Full mix and release checks still cover the episode.</p><div class="stack">${groups.map(role).join('')}</div>`,
  );
}
