import { $, action, button, check, clock, field, form, h, openDialog, select, state, submit } from './ui.js';

const editions = (e) => state.desk.episodes.filter(x=>x.project === e.project && x.id !== e.id);

export function cutTools(e) {
  return !e.draft.cues.length && editions(e).length ?
    button('Copy from another cut','mapCut','','tight') : '';
}

export function parseMap(value) {
  if (!value.trim()) return null;
  return value.trim().split(/\r?\n/).map((line,i) => {
    if (!/^\s*\d+\s*,\s*\d+\s*,\s*\d+\s*$/.test(line))
      throw Error('Check line ' + (i+1) + '. Enter three frame numbers separated by commas.');
    const numbers = line.split(',').map(Number);
    if (!numbers.every(Number.isSafeInteger)) throw Error('Frame number is too large.');
    return numbers;
  });
}

export function initCutMap(handlers, forms, save) {
  let preview;
  function edit(values={}) {
    const options = Object.fromEntries(editions(state.ep).map(e=>[e.id,e.name+' · '+e.id.slice(0,8)]));
    openDialog('Copy from another cut', form('previewMap',
      '<p>Choose a prepared edition in this project. Leave the map empty only if you verified that every frame matches. The original stays unchanged.</p>' +
      select('Earlier edition','source',options,values.source) +
      '<details ' + (values.ranges ? 'open' : '') + '><summary>Match changed scenes by frame</summary>' +
      '<p>Use one line per matching span. Enter the first old frame, the frame after the old span, then the first new frame. Count from zero. For example, 0,100,25 moves frames 0–99 to 25–124. Leave out removed scenes and check each repeated shot separately.</p>' +
      field('Old start, old end, new start','<textarea name="ranges" rows="5" maxlength="160000">'+h(values.ranges)+'</textarea>') +
      '</details>' + submit('Preview matches')));
  }
  handlers.mapCut = () => edit();
  handlers.adjustMap = () => edit(preview.values);
  forms.previewMap = async (values, formNode) => {
    const ep = state.ep;
    const request = {source:values.source, mapping:parseMap(values.ranges)};
    const result = await action('previewMap',request);
    if (ep !== state.ep || !formNode.isConnected || !formNode.closest('dialog[open]')) return;
    if (formNode.elements.source.value !== values.source || formNode.elements.ranges.value !== values.ranges)
      throw Error('The matches changed. Preview again to use the new values.');
    const sourceName = formNode.elements.source.selectedOptions[0].textContent;
    preview = {values, request, result, ep};
    const {moved,skipped,originalTimes} = result;
    const rows = moved.map(([number,cue]) => {
      const [start,stop] = originalTimes[number-1];
      return '<article><strong>Cue '+number+'</strong><p>'+h(cue.en || cue.source)+'</p><small>'+
        clock(start)+' – '+clock(stop)+' → '+clock(cue.in)+' – '+clock(cue.out)+'</small></article>';
    });
    openDialog('Compare editions', form('applyMap',
      '<p>From '+h(sourceName)+' · revision '+result.basis.revision+' to '+h(ep.name)+'</p>' +
      '<p>'+moved.length+' subtitles to copy · '+skipped.length+' omitted. New subtitle IDs require bilingual review. Takes and approvals stay with the original. Saving clears dependent reviews, mixes and delivery approval on this cut.</p>' +
      (skipped.length ? '<details open><summary>Omitted subtitles</summary><div class="cues">'+
        skipped.map(([number,reason])=>'<p>Cue '+number+' · '+h(reason)+'</p>').join('')+'</div></details>' : '') +
      '<div id="mappedCues" class="cues"></div>' +
      button('Edit matches','adjustMap') +
      (moved.length ? (skipped.length ? check('Leave all listed omissions for manual spotting','omit',false,true) : '') +
        check('I verified the frame matches and reviewed the timing','checked',false,true) +
        submit('Copy as unapproved subtitles') : '')));
    const node = $('#mappedCues');
    let shown = 0;
    handlers.moreMapped = () => {
      node.querySelector('[data-act=moreMapped]')?.remove();
      node.insertAdjacentHTML('beforeend',rows.slice(shown,shown+40).join(''));
      shown += 40;
      if (shown < rows.length) node.insertAdjacentHTML('beforeend',button('Show more subtitles','moreMapped'));
    };
    handlers.moreMapped();
  };
  forms.applyMap = async p => {
    if (preview.ep !== state.ep) throw Error('Compare the latest editions before saving.');
    await save('applyMap',{...preview.request,ticket:preview.result.ticket,checked:!!p.checked,omit:!!p.omit});
    preview = null;
  };
}
