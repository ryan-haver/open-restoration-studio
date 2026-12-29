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
  select,
  running,
  state,
  submit,
  toast,
} from './ui.js';
import { changesSince } from './changes.js';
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
    const changes = changesSince(result, d);
    const earlier = new Map(result.cues.map(x => [x.id,x]));
    const latest = new Map(d.cues.map(x => [x.id,x]));
    const selected = new Map();
    const item = ({kind,index,prior,now,fields,state:status,restore,id}) => {
      const label = (x, cues) => !x ? 'Absent' : kind === 'cue' ? cueLabel(x) : kind === 'shot' ?
        shotLabel(x) : cueLabel(cues.get(id)) + ' · ' + x.performer + ' · ' + x.offset + ' ms · ' + x.gain + ' dB';
      const listen = kind === 'take' && prior ?
        `<audio controls preload="none" aria-label="Checkpoint take" src="/v1/files/${h(prior.job)}/${h(prior.file)}"></audio>` : '';
      const control = restore ?
        button(kind === 'take' ? 'Review performance' : 'Restore ' + kind, 'restoreItem', kind + '-' + index, 'tight') :
        '<small>Comparison only. Restore the compatible version from History or edit the current cut.</small>';
      return `<article><strong>${status} ${kind} · ${h(fields.join(', '))}</strong>
        <p>Saved · ${h(label(prior,earlier))}</p><p>Current · ${h(label(now,latest))}</p>
        <details><summary>Full difference</summary><pre>${h(JSON.stringify({saved:prior ?? null,current:now ?? null},null,2))}</pre></details>
        ${restore && kind !== 'take' ? check('Include ' + kind + ' ' + (index+1),kind+'-'+index,selected.has(kind+'-'+index)) : ''}
        ${listen + control}</article>`;
    };
    openDialog(
      'Compare checkpoint',
      `<p>Changed settings · ${h(result.changed || 'None')}</p>` +
        (result.same ?
          '<small>Individual restoration keeps new material. A changed shot boundary appears as a removal and an addition.</small>' +
          '<div class="grid">' +
          select('Track','compareTrack',{all:'All tracks',cue:'Subtitles',shot:'Picture',take:'Takes'},'all') +
          select('Change','compareChange',{all:'All changes',Added:'Added',Removed:'Removed',Changed:'Changed'},'all') +
          '</div><small role="status" id="changeCount"></small><div id="differences" class="cues"></div><div id="multiRestore" hidden></div>' :
          '<p>Individual restoration needs the same prepared reference.</p>'),
    );
    if (result.same) {
      const node = $('#differences'), summary = $('#multiRestore');
      node.addEventListener('input',event=>{
        const field = event.target;
        if (field.type !== 'checkbox') return;
        event.stopPropagation();
        const [kind,n] = field.name.split('-');
        if (field.checked) selected.set(field.name,{kind,index:+n});
        else selected.delete(field.name);
        summary.hidden = !selected.size;
        const picked = [...selected.values()].map(({kind,index}) => kind + ' ' + (index + 1)).join(', ');
        summary.innerHTML = '<details><summary>Selected across all filters · '+selected.size+
          '</summary><p>'+h(picked)+'</p></details>' + button('Restore selection','restoreSelection');
      });
      handlers.restoreSelection = async () => {
        if (!selected.size || state.ep !== e) throw Error('Compare this checkpoint again.');
        if (confirm('Restore all '+selected.size+' selected items as one edit, including filtered items? Recheck affected reviews, takes, mixes and delivery.'))
          await apply('restoreItem',{seq,items:[...selected.values()],checked:true});
      };
      const track = $('[name=compareTrack]'), status = $('[name=compareChange]');
      let shown, visible;
      handlers.moreDiff = () => {
        node.querySelector('[data-act=moreDiff]')?.remove();
        node.insertAdjacentHTML('beforeend',visible.slice(shown,shown+30).map(item).join(''));
        shown += 30;
        if (shown < visible.length)
          node.insertAdjacentHTML('beforeend', button('Show more changes', 'moreDiff'));
      };
      const filter = () => {
        shown = 0;
        node.replaceChildren();
        visible = changes.filter(x => (track.value === 'all' || track.value === x.kind) &&
          (status.value === 'all' || status.value === x.state));
        $('#changeCount').textContent = visible.length + ' of ' + changes.length + ' changes';
        handlers.moreDiff();
      };
      for (const control of [track,status]) {
        control.addEventListener('input',event=>event.stopPropagation());
        control.addEventListener('change',filter);
      }
      filter();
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
