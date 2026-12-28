import { $, api, button, check, clock, field, form, h, input, menu, openDialog, select, state, submit } from './ui.js';
import { download } from './timing.js';
import { parseSidecar } from './parallel.js';

const canEdit = () => !state.desk.team || ['admin','editor'].includes(state.desk.team.role);
const canApprove = () => !state.desk.team || state.desk.team.role === 'approver';
const readTrack = (ep, key, draft) => api('episodes/'+ep.id+'/captions/'+key+'/'+ep.rev+(draft?'?draft=yes':''));
const tracks = e => e.draft.captions || {};
const caution = 'Changes clear master and release approval. Keep the earlier files until the new version is checked.';
export function captionTools(e) {
  const entries = Object.entries(tracks(e));
  return '<details id="extraTracks"><summary>Languages and access captions · ' + entries.length +
    '</summary><p>Independent WebVTT files on this cut. The English master and delivery ZIP do not include these sidecars.</p>' +
    entries.map(([id,t])=>'<div class="split"><span>'+h(t.name)+' · '+h(t.tag)+' · '+t.events.length+
      (e.signatures.captions?.[id] ? ' · Approved' : ' · Draft')+'</span>'+
      button('Review track','reviewCaptionTrack',id,'tight')+'</div>').join('') +
    (canEdit()?button('Add caption track','addCaptionTrack'):'')+'</details>';
}

export function initCaptions(handlers, forms, save) {
  let review;
  const finish = async (command, body) => {
    await save(command,{...body,checked:true});
    if ($('#extraTracks')) $('#extraTracks').open = true;
  };
  const current = () => {
    if (!review || review.ep !== state.ep) throw Error('Reopen the current caption track.');
    return review;
  };
  handlers.addCaptionTrack = () => {
    openDialog('New caption track',form('newCaptions',
      input('Track name','name','','required maxlength="72"') +
      input('Language tag','tag','','required maxlength="32" placeholder="fr-CA"') +
      '<p>Import a plain UTF-8 SRT or WebVTT, or start with one event. Set simultaneous events to different positions during review.</p>' +
      field('Optional subtitle file','<input name="sidecar" type="file" accept=".srt,.vtt">') +
      submit('Continue')));
  };
  const eventFields = (r,c) => input('Start (ms)','start',r?.start ?? c.lead,
    'type="number" required min="'+c.lead+'" max="'+(c.end-1)+'"') +
    input('End (ms)','end',r?.end ?? Math.min(c.end,c.lead+2000),
      'type="number" required min="'+(c.lead+1)+'" max="'+c.end+'"') +
    field('Public caption','<textarea name="line" required maxlength="500">'+h(r?.line)+'</textarea>') +
    select('Event','kind',{speech:'Speech',sound:'Sound description',sign:'On-screen text'},r?.kind||'speech')+
    select('Position','position',{bottom:'Lower',top:'Upper'},r?.position||'bottom');
  const write = (data,events) => finish('saveCaptions',{name:data.name,tag:data.tag,track:current().key,events});
  const edit = (index) => {
    const {data,ep} = current();
    const row = data.events[index];
    openDialog(row?'Edit caption':'Add caption',form('captionEvent',
      '<p>'+h(data.name)+' · '+h(data.tag)+'</p>' + eventFields(row,ep.results.conform.clock) +
      '<input type="hidden" name="index" value="'+index+'"><small>'+caution+'</small>'+
      submit('Save caption') + (row && data.events.length>1 ? button('Remove caption','removeEvent',index,'danger') : '')));
  };
  forms.newCaptions = async ({name,tag,sidecar}) => {
    const ep = state.ep;
    tag = tag.trim().toLowerCase();
    name = name.trim();
    if (!name || !/^[a-z]{2,3}(-[a-z0-9]{2,8})*$/.test(tag))
      throw Error('Enter a track name and a language tag such as en or fr-CA.');
    if (Object.values(tracks(ep)).some(t=>t.tag===tag && t.name.toLowerCase()===name.toLowerCase()))
      throw Error('Choose a different name for this language.');
    const data = {name,tag,events:[]};
    if (sidecar?.size) {
      if (sidecar.size>4000000) throw Error('Choose a file up to 4 MB.');
      const text = new TextDecoder('utf-8',{fatal:true}).decode(await sidecar.arrayBuffer());
      data.events = parseSidecar(text,ep.results.conform.clock,true).map(r=>({
        start:r.in,end:r.out,line:r.text,position:r.position,kind:'speech',
      }));
    }
    if (ep!==state.ep || !$('dialog[open] [data-form=newCaptions]')) return;
    review = {ep,data};
    if (!data.events.length) return edit(-1);
    openDialog('Check imported captions','<p>'+h(name)+' · '+h(tag)+' · '+data.events.length+
      ' events. Check placement and overlapping lines after import. '+caution+'</p>'+
      '<div class="cues">'+data.events.map(r=>'<article>'+h(clock(r.start))+' – '+h(clock(r.end))+
        '<p>'+h(r.line)+'</p></article>').join('')+'</div>'+button('Import as draft','importCaptions'));
  };
  handlers.importCaptions = () => write(current().data,current().data.events);
  forms.captionEvent = p => {
    const {data} = current();
    const events = data.events.slice();
    const row = {start:+p.start,end:+p.end,line:p.line,position:p.position,kind:p.kind};
    if (+p.index < 0) events.push(row);
    else events[+p.index] = row;
    return write(data,events);
  };
  handlers.editEvent = i => edit(+i);
  handlers.removeEvent = i => {
    const {data} = current();
    if (confirm('Remove this caption? '+caution)) return write(data,data.events.filter((_,n)=>n!==+i));
  };
  handlers.reviewCaptionTrack = async key => {
    const ep = state.ep;
    const data = tracks(ep)[key];
    const result = await readTrack(ep,key,true);
    if (ep!==state.ep) return;
    review = {key,ep,data,result};
    const warnings = new Map();
    for (const [n,issue] of result.warnings) warnings.set(n,(warnings.get(n)||[]).concat(issue));
    const approved = result.approved;
    const row = (r,i) => '<article><strong>'+ (i+1)+' · '+clock(r.start)+' – '+clock(r.end)+
        '</strong> · '+h(r.position)+' · '+h(r.kind)+'<p>'+h(r.line)+'</p>' +
        (warnings.has(i+1)?'<p class="warn">'+h(warnings.get(i+1).join(' · '))+'</p>':'')+
        (approved || !canEdit()?'':button('Edit caption '+(i+1),'editEvent',i,'tight'))+'</article>';
    openDialog(data.name+' · '+data.tag,
      '<p>'+data.events.length+' captions · '+result.warnings.length+' warnings. Inspect the entire track against picture and speech.</p>'+
      '<div class="actions">'+button(approved?'Download approved WebVTT':'Download draft WebVTT','getCaptionFile')+
      (approved || !canEdit()?'':button('Add caption','editEvent',-1))+'</div><div class="cues" id="eventList"></div>' +
      '<small>Track approval covers this WebVTT only. '+caution+'</small>'+(approved ?
       (canEdit() || canApprove() ? button('Withdraw track approval','withdrawTrack') : '') :
      (warnings.size?'':!canApprove()?'<small>Waiting for an independent approver.</small>':form('signCaptions',input('Reviewed by','reviewer',state.desk.team?.id || '',state.desk.team?'readonly':'required maxlength="72"')+
       check('I checked all wording, sound events, timing and placement in a player.','checked',false,true)+
       submit('Approve track'))) + (canEdit()?button('Remove track','removeTrack','','danger plain'):'')));
    const list = $('#eventList');
    let shown = 0;
    handlers.moreEvents = () => {
      list.querySelector('[data-act=moreEvents]')?.remove();
      list.insertAdjacentHTML('beforeend', data.events.slice(shown,shown+50).map((r,i)=>row(r,i+shown)).join(''));
      shown+=50;
      if (shown<data.events.length) list.insertAdjacentHTML('beforeend',button('Show more captions','moreEvents'));
    };
    handlers.moreEvents();
  };
  handlers.getCaptionFile = async () => {
    const {key,result} = current();
    const file = await readTrack(current().ep,key,!result.approved);
    if (!menu().open || file.basis!==result.basis) throw Error('Reopen the current track.');
    download(file.tag+'-'+key.slice(0,8)+(file.approved?'-approved':'-draft')+'.vtt',file.content);
  };
  forms.signCaptions = p => {
    const {key,result} = current();
    if (!p.checked) throw Error('Check the full track first.');
    return finish('approveCaptions',{track:key,basis:result.basis,reviewer:p.reviewer});
  };
  handlers.withdrawTrack = () => {
    if (confirm('Withdraw this approval and recall downloaded copies separately? '+caution))
      return finish('withdrawCaptions',{track:current().key});
  };
  handlers.removeTrack = () => {
    if (confirm('Remove this draft from this cut? '+caution))
      return finish('removeCaptions',{track:current().key});
  };
}
