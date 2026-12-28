import {
  $,
  action,
  button,
  check,
  clock,
  closeDialog,
  form,
  h,
  input,
  menu,
  openDialog,
  running,
  state,
  submit,
  toast,
} from './ui.js';
import { capturing } from './capture.js';

export function editTools(e) {
  const { undo, redo, points } = e.editHistory;
  const line = (op, row) =>
    row
      ? '<div class="split">' +
        button(op, op.toLowerCase() + 'Edit', row.seq, 'tight') +
        '<small>' +
        h(row.label + ' · r' + row.rev + ' · ' + row.detail) +
        '</small></div>'
      : '';
  return (
    '<div class="stack"><h3>Saved edits</h3>' +
    line('Undo', undo) +
    line('Redo', redo) +
    '<small>Keep 30 changes per episode. Restoring creates a revision. Recheck approvals, cast and takes.</small>' +
    form(
      'savePoint',
      input('Checkpoint name', 'label', '', 'required maxlength="64"') + submit('Save checkpoint'),
    ) +
    points
      .map(
        (p) =>
          '<div class="split"><div><strong>' +
          h(p.label) +
          '</strong><br><small>' +
          h('r' + p.rev + ' · ' + p.detail + ' · ' + new Date(p.saved).toLocaleString()) +
          '</small></div><div>' +
          button('Compare', 'comparePoint', p.seq, 'tight') +
          button('Restore', 'restorePoint', p.seq, 'tight') +
          button('Remove', 'deletePoint', p.seq, 'plain tight') +
          '</div></div>',
      )
      .join('') +
    '</div><hr>'
  );
}

export function initEdits({ handlers, forms, wrap, render }, uploading) {
  const apply = async (name, params) => {
    if (
      running() ||
      capturing() ||
      uploading() ||
      $('[data-edited]:not([data-form=savePoint]):not([data-form=restoreTake])')
    )
      return toast('Finish pending edits and jobs first.');
    await action(name, params);
    closeDialog(true);
    await render();
    toast(name === 'savePoint' ? 'Checkpoint saved.' : 'History updated.');
  };
  forms.savePoint = (p) => apply('savePoint', p);
  let saved;
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const cueLabel = (x) =>
    x ? `${clock(x.in)} – ${clock(x.out)} · ${x.speaker} · ${x.en || x.source}` : 'Absent';
  const shotLabel = (x) => `${x.first} – ${x.end - 1} · ${x.use} · ${x.areas.length} regions`;
  handlers.comparePoint = async (id) => {
    if (menu().dataset.dirty) return toast('Save the checkpoint name first.');
    const e = state.ep,
      d = e.draft,
      seq = +id;
    const result = await action('comparePoint', { seq });
    if (!menu().open || state.ep !== e) return;
    saved = { e, seq, result };
    const cues = new Map(d.cues.map((x) => [x.id, x]));
    const shots = new Map(d.ranges.map((x) => [x.first, x]));
    const changes = [];
    const diff = (kind, i, before, now, label) => {
      const fields = Object.keys(before).filter((k) => !same(before[k], now?.[k]));
      changes.push(`<article><strong>${kind} · ${h(fields.join(', '))}</strong>
        <p>Saved · ${h(label(before))}</p><p>Current · ${h(label(now))}</p>
        <details><summary>Full difference</summary><pre>${h(JSON.stringify({ saved: before, current: now }, null, 2))}</pre></details>
        ${button('Restore ' + kind, 'restoreItem', kind + '-' + i, 'tight')}</article>`);
    };
    result.cues.forEach((x, i) => {
      if (!same(x, cues.get(x.id))) diff('cue', i, x, cues.get(x.id), cueLabel);
      const take = result.selected[x.id];
      if (take && !same(take, d.selected[x.id]))
        changes.push(`<article><strong>${h(cueLabel(x))}</strong>
          <p>Saved take · ${h(take.performer)} · ${take.offset} ms · ${take.gain} dB</p>
          <audio controls preload="none" aria-label="Checkpoint take" src="/v1/files/${h(take.job)}/${h(take.file)}"></audio>
          ${button('Review performance', 'restoreItem', 'take-' + i, 'tight')}</article>`);
    });
    result.ranges.forEach((x, i) => {
      const now = shots.get(x.first);
      if (now?.end === x.end && !same(x, now)) diff('shot', i, x, now, shotLabel);
    });
    openDialog(
      'Compare checkpoint',
      `<p>Changed settings · ${h(result.changed || 'None')}</p>` +
        (result.same
          ? '<small>Only saved items on this cut and shots with identical boundaries can be restored individually. New material stays in place.</small>' +
            '<div id="differences" class="cues"></div>'
          : '<p>Individual restoration needs the same prepared reference.</p>'),
    );
    if (result.same) {
      const node = $('#differences');
      let shown = 0;
      handlers.moreDiff = () => {
        node.querySelector('[data-act=moreDiff]')?.remove();
        node.insertAdjacentHTML(
          'beforeend',
          changes.slice(shown, shown + 30).join('') || 'No eligible changes.',
        );
        shown += 30;
        if (shown < changes.length)
          node.insertAdjacentHTML('beforeend', button('Show more changes', 'moreDiff'));
      };
      handlers.moreDiff();
    }
  };
  handlers.restoreItem = async (id) => {
    const [kind, n] = id.split('-');
    if (state.ep !== saved?.e) throw Error('Compare the current revision again.');
    if (kind === 'take') {
      openDialog(
        'Review performance',
        form(
          'restoreTake',
          input('Checked by', 'reviewer', '', 'maxlength="72" required') +
            '<input type="hidden" name="n" value="' +
            n +
            '">' +
            check(
              'I heard the take and confirm the performance, permission and timing.',
              'heard',
              false,
              true,
            ) +
            submit('Restore performance'),
        ),
      );
      return;
    }
    if (confirm('Apply this item and clear affected approvals and dependent work?')) {
      await apply('restoreItem', { kind, index: +n, seq: saved.seq, checked: true });
    }
  };
  forms.restoreTake = (p) => {
    if (state.ep !== saved?.e) throw Error('Compare the current revision again.');
    return apply('restoreItem', {
      kind: 'take',
      index: +p.n,
      seq: saved.seq,
      checked: !!p.heard,
      reviewer: p.reviewer,
    });
  };
  for (const name of ['undoEdit', 'redoEdit', 'restorePoint', 'deletePoint']) {
    handlers[name] = (id) => {
      if (menu().dataset.dirty) return toast('Save or discard the checkpoint name first.');
      const msg =
        name === 'deletePoint'
          ? 'Remove this checkpoint?'
          : 'Restore this revision? Current edits go into history. Release approval is cleared. Recheck affected stages and cast.';
      if (confirm(msg)) return apply(name, { seq: Number(id), checked: true });
    };
  }
  document.addEventListener('keydown', (event) => {
    const k = event.key.toLowerCase();
    if (
      !state.ep ||
      menu().open ||
      event.defaultPrevented ||
      event.isComposing ||
      event.altKey ||
      !(event.ctrlKey || event.metaKey) ||
      !['z', 'y'].includes(k) ||
      event.target.closest('input,textarea,select,[contenteditable]')
    )
      return;
    event.preventDefault();
    if (event.repeat) return;
    const op = k === 'y' || event.shiftKey ? 'redo' : 'undo';
    const row = state.ep.editHistory[op];
    if (row) wrap(() => handlers[op + 'Edit'](row.seq));
    else toast('No saved edit to ' + op + '.');
  });
}
