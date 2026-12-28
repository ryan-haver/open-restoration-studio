import { $, action, button, closeDialog, form, h, input, menu, running, state, submit, toast } from './ui.js';
import { capturing } from './capture.js';

export function editTools(e) {
  const { undo, redo, points } = e.editHistory;
  const line = (op, row) => row ? '<div class="split">' +
    button(op, op.toLowerCase() + 'Edit', row.seq, 'tight') +
    '<small>' + h(row.label + ' · r' + row.rev + ' · ' + row.detail) + '</small></div>' : '';
  return '<div class="stack"><h3>Saved edits</h3>' + line('Undo', undo) + line('Redo', redo) +
    '<small>Keep 30 changes per episode. Restoring creates a revision. Recheck approvals, cast and takes.</small>' +
    form('savePoint', input('Checkpoint name', 'label', '', 'required maxlength="64"') + submit('Save checkpoint')) +
    points.map(p => '<div class="split"><div><strong>' + h(p.label) + '</strong><br><small>' +
      h('r' + p.rev + ' · ' + p.detail + ' · ' + new Date(p.saved).toLocaleString()) + '</small></div><div>' +
      button('Restore', 'restorePoint', p.seq, 'tight') + button('Remove', 'deletePoint', p.seq, 'plain tight') +
      '</div></div>').join('') + '</div><hr>';
}

export function initEdits({ handlers, forms, wrap, render }, uploading) {
  const apply = async (name, params) => {
    if (running() || capturing() || uploading() || $('[data-edited]:not([data-form=savePoint])'))
      return toast('Finish pending edits and jobs first.');
    await action(name, params);
    closeDialog(true);
    await render();
    toast(name === 'savePoint' ? 'Checkpoint saved.' : 'History updated.');
  };
  forms.savePoint = p => apply('savePoint', p);
  for (const name of ['undoEdit', 'redoEdit', 'restorePoint', 'deletePoint']) {
    handlers[name] = id => {
      if (menu().dataset.dirty) return toast('Save or discard the checkpoint name first.');
      const msg = name === 'deletePoint' ? 'Remove this checkpoint?' :
        'Restore this revision? Current edits go into history. Release approval is cleared. Recheck affected stages and cast.';
      if (confirm(msg)) return apply(name, { seq: Number(id), checked: true });
    };
  }
  document.addEventListener('keydown', event => {
    const k = event.key.toLowerCase();
    if (!state.ep || menu().open || event.defaultPrevented || event.isComposing || event.altKey ||
        !(event.ctrlKey || event.metaKey) || !['z', 'y'].includes(k) ||
        event.target.closest('input,textarea,select,[contenteditable]')) return;
    event.preventDefault();
    if (event.repeat) return;
    const op = k === 'y' || event.shiftKey ? 'redo' : 'undo';
    const row = state.ep.editHistory[op];
    if (row) wrap(() => handlers[op + 'Edit'](row.seq));
    else toast('No saved edit to ' + op + '.');
  });
}
