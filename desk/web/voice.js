import {
  $,
  h,
  state,
  chip,
  menu,
  openDialog,
  closeDialog,
  input,
  select,
  check,
  button,
  link,
  form,
  submit,
  file,
  next,
  clock,
  facts,
} from './ui.js';
import { direction, rehearse, stopRehearsal } from './adr.js';
import { sessions, sessionSheet, pickups } from './sessions.js';
import { loadRecovery, initCapture, capturing, inputPanel } from './capture.js';
const spoken = (e) => e.draft.cues.filter((x) => ['dialogue', 'narration'].includes(x.kind));
const assigned = (e) => spoken(e).filter((r) => e.draft.selected[r.id]);
const audio = (label, url) =>
  `<audio controls aria-label="${h(label)}" src="${h(url)}" preload="none"></audio>`;
const media = (t, name) => '/v1/files/' + t.job + '/' + name;
const original = (id) => '/v1/original/' + id;
const hidden = (name, v) => `<input type="hidden" name="${name}" value="${h(v)}">`;
const control = (label, name, n, a, b) =>
  input(label, name, n, `type="number" min="${a}" max="${b}" step="1" required`);
const reviewer = () => input('Checked by', 'reviewer', '', 'required maxlength="72"');
const allowed = () => input('Permission record and scope', 'permission', '', 'required maxlength="320"');
const presets = (e) => Object.fromEntries(e.choices.presets.map((k) => [k, k.replace('_', ' · ')]));
const options = (assets) => Object.fromEntries(assets.map((a) => [a.id, a.name + ' · ' + a.sha.slice(0, 8)]));
const list = (e, role) => e.assets.filter((a) => a.role === role);
let session = null;
const inSession = (rows) => (session === null ? rows : rows.filter((r) => r.speaker === session));
let focus = '',
  mode = 'lines',
  current = '',
  playbackCleanup = () => {};
function castDialog(e, row, member) {
  const stock = e.draft.mode !== 'manual' && state.desk.providers?.kokoro?.available;
  openDialog(
    'Cast ' + row.speaker,
    form(
      'performer',
      hidden('character', row.speaker) +
        select(
          'Performance',
          'kind',
          stock ? { actor: 'Studio actor', stock: 'Local stock voice' } : { actor: 'Studio actor' },
          member?.kind || 'actor',
        ) +
        (stock
          ? `<div class="stack small" id="stock" ${member?.kind === 'stock' ? '' : 'hidden'}>${select('Local voice', 'preset', presets(e), member?.preset)}
 ${control('Pace (%)', 'pace', member?.pace || 100, 80, 120)}<small>Kokoro · No performer imitation. Confirm this specific voice and permitted use.</small>${e.routing?.voice ? check('Automatically generate missing takes for this character in the approved script and current plan', 'automatic') : ''}</div>`
          : e.draft.mode === 'manual'
            ? ''
            : '<small>Local synthetic voice unavailable. Import an actor recording or register Kokoro.</small>') +
        input('Actor or voice credit', 'credit', member?.credit, 'required maxlength="100"') +
        input('Pronunciation', 'pronunciation', member?.pronunciation, 'maxlength="200"') +
        select(
          'Allowed use',
          'scope',
          { review: 'Private review only', release: 'Cleared for the intended release' },
          member?.scope,
        ) +
        allowed() +
        reviewer() +
        check('I verified this performer or profile for this episode and scope.', 'permitted', false, true) +
        (member
          ? '<small>Updating this profile deselects its takes and clears the active mix.</small>'
          : '') +
        submit('Save performer'),
    ),
  );
}
function recording(e, row, member) {
  if (!member) return '';
  const stock = member.kind === 'stock',
    files = list(e, 'take');
  return `<section class="panel stack">
 <div class="split"><h2>${stock ? 'Local voice' : 'Studio recording'}</h2>${chip(member.scope === 'review' ? 'Review only' : 'Cleared', member.scope === 'review' ? 'attention' : '')}</div>
 <small>${h(member.credit)}${stock ? ' · ' + h(member.preset) + ' · ' + member.pace + '%' : ''}${member.pronunciation ? ' · ' + h(member.pronunciation) : ''}</small>
 ${
   stock
     ? ''
     : `<div class="stack small">
 <small id="recordHelp">Mono WAV · 48 kHz · 24-bit file. Use headphones. The picture plays muted with the rehearsal lead where available.</small>
 ${inputPanel()}
 ${check('I have permission to record and store this session.', 'allowMic').replace('name="allowMic"', 'id="allowMic" name="allowMic"')}
 <div class="actions">${button('Record line', 'recordLine', row.id).replace('<button', '<button id="startMic"')}${button('Stop & save', 'stopLine', '', 'danger').replace('<button', '<button hidden id="stopMic"')}<output id="voiceDuration" role="status"></output>
 ${button('Import take', 'uploadTake')}<input type="file" id="takeInput" hidden accept=".wav,.flac,.m4a,.ogg,.mp3,.webm"></div>
 <small>Up to 119 seconds per recording. You can also import a WAV exported from the Review library.</small>
 </div>`
 }
 ${
   stock || files.length
     ? form(
         'takeRequest',
         hidden('character', row.speaker) +
           hidden('cue', row.id) +
           hidden('kind', stock ? 'generated' : 'recorded') +
           (stock
             ? check('Include all unselected lines for this character', 'all') +
               check(
                 'I authorize this local voice for the selected script and scope.',
                 'authorized',
                 false,
                 true,
               )
             : select(
                 'Original take',
                 'asset',
                 { '': 'Choose a recording for this line', ...options(files) },
                 '',
               )) +
           input(
             'Session or take label',
             'session',
             '',
             'required maxlength="96" placeholder="Session 1 · Take 1"',
           ) +
           submit(stock ? 'Render local take' : 'Prepare recorded take'),
       )
     : ''
 }
 ${!stock && files.length ? `<details><summary>Original recordings · ${files.length}</summary><div class="cues">${files.map((a) => link(a.name, original(a.id), 'plain tight')).join('')}</div></details>` : ''}</section>`;
}
function reviewDialog(t) {
  if (!t) throw Error('Choose a current take first.');
  const d = state.ep.draft;
  const prior = d.takeReviews?.[t.cue]?.[t.job];
  const selection = d.selected[t.cue];
  const chosen = selection?.job === t.job || selection?.parents?.includes(t.job);
  openDialog('Review take', form(
    'reviewTake',
    hidden('job', t.job) + hidden('cue', t.cue) +
    `<strong>${h(t.session)} · ${h(t.profile.credit)}</strong>` +
    audio('Review dry recording', media(t, t.file)) +
    select('Rating', 'rating', { 0: 'Unrated', 1: '1 / 5', 2: '2 / 5', 3: '3 / 5', 4: '4 / 5', 5: '5 / 5' }, prior?.rating || 0) +
    `<label>Comment or pickup direction<textarea rows="3" name="comment" maxlength="480">${h(prior?.comment)}</textarea></label>` +
    check('Request a pickup for this take', 'pickup', !!prior?.pickup) +
    '<small>For a pickup, describe what should change. The take stays available for comparison. Choose a different take or uncheck the request to resolve it.</small>' +
    reviewer() +
    (prior ? '<small>To clear this review, remove the comment, choose Unrated and clear the pickup.</small>' : '') +
    '<small>Saving clears the active master and release approval. ' +
    (chosen ? 'Changing the pickup status of this take affects the selected performance and clears the mix and its approval. ' : '') +
    'Earlier editions remain in History.</small>' +
    submit('Save take review')
  ));
}

function reviewSummary(e, t) {
  const note = e.draft.takeReviews?.[t.cue]?.[t.job];
  if (!note) return '';
  return `<div class="stack small"><small>${note.rating ? note.rating + ' / 5 · ' : ''}${h(note.reviewer)} · ${h(note.at.slice(0,10))}</small>
    ${note.pickup ? chip('Pickup requested', 'attention') : ''}
    ${note.comment ? `<p class="script-line">${h(note.comment)}</p>` : ''}</div>`;
}

const compSources = (e, row) => e.takes.filter(t => t.cue === row.id && t.current &&
  t.kind === 'recorded' && !t.comp && !t.clipped && !e.draft.takeReviews?.[row.id]?.[t.job]?.pickup);

function compDialog(e,row) {
  const recordings = compSources(e,row);
  const options = Object.fromEntries(recordings.map(t=>[t.job,
    t.session+' · '+(t.samples/48000).toFixed(3)+' s · '+t.job.slice(0,6)]));
  const base = recordings[0], insert = recordings.find(t=>t.source!==base.source);
  if (!insert) throw Error('Prepare two different, cleared recordings first.');
  const duration = Math.min(base.samples,insert.samples);
  const ms = (label,name,n) => input(label+' (ms)',name,n,'type="number" step="any" min="0" max="120000" required');
  openDialog('Combine recordings', form('compTake',
    '<p>Replace part of a dry take with a pickup. The first and last fades sit inside that interval. This creates a new take for audition and leaves both originals intact.</p>' +
    select('Base recording','base',options,base.job) +
    '<audio controls preload="metadata" aria-label="Base recording" id="baseListen"></audio>'+
    '<div class="grid">'+ms('Replace from','start',0)+ms('Stop before','end',Math.floor(duration/48))+'</div>' +
    select('Pickup recording','insert',options,insert.job)+
    '<audio controls preload="metadata" aria-label="Pickup recording" id="insertListen"></audio>'+
    '<div class="grid">'+ms('Start pickup at','offset',0)+ms('Crossfade at each end','fade',Math.min(5,Math.floor(duration/96)))+'</div>'+
    '<details><summary>Fine adjustment · 48 samples per millisecond</summary>' +
    ['start','end','offset','fade'].map(key=>control('Extra samples · '+key,key+'Extra',0,0,47)).join('')+
    '</details><output id="compReadout" role="status"></output>'+
    '<small>Preparing a new take clears the mix, master and their approvals. Recheck the selected performance before delivery.</small>' +
    input('Take name','session','Edited take','required maxlength="96"') + submit('Prepare edited take')));
  const f = $('[data-form=compTake]');
  const refresh = () => {
    const p = Object.fromEntries(new FormData(f));
    for (const key of ['base','insert']) {
      const take = recordings.find(t=>t.job===p[key]);
      const audio = $('#' + key + 'Listen');
      if (audio.dataset.job!==take.job) {
        audio.dataset.job=take.job;
        audio.src=media(take,take.file);
      }
    }
    const edit = compInput(p);
    $('#compReadout').textContent = (edit.end-edit.start)+' samples from pickup · '+
      edit.fade+' samples per crossfade · new take needs review';
  };
  f.addEventListener('input',refresh);
  refresh();
}

function compInput(p) {
  const edit = { base:p.base, insert:p.insert };
  for (const key of ['start','end','offset','fade'])
    edit[key] = Math.round(+p[key]*48) + Number(p[key+'Extra']);
  return edit;
}

function takes(e, row) {
  const candidates = e.takes.filter((t) => t.current && t.cue === row.id),
    selected = e.draft.selected[row.id];
  if (!candidates.length) return '';
  return `<section class="panel stack"><div class="split"><h2>Audition</h2>${selected ? button('Clear selection', 'unselect', row.id, 'plain tight') : ''}</div>
 ${new Set(compSources(e,row).map(t=>t.source)).size>=2 ? button('Combine recordings','combineRecordings') : ''}
 ${candidates
   .map(
     (t) => `<article class="stack small">
 <div class="split"><strong>${h(t.session)}</strong>${selected?.job === t.job ? chip('Selected') : chip(t.kind === 'recorded' ? 'Actor' : 'Local voice', 'neutral')}</div>
 ${audio('Dry take · ' + t.session, media(t, t.file))}
 <small>${(t.samples / 48000).toFixed(2)} s · ${t.peakDb} dBFS · ${h(t.profile.credit)}</small>
 ${t.clipped ? '<p class="danger">Clipped original. Record a new take before final approval.</p>' : ''}
 ${t.comp ? '<small>Edited take · samples '+t.comp.start+'–'+(t.comp.end-1)+' · fades '+t.comp.fade+
    ' · '+link('Pickup original',original(t.comp.sources[1].source),'tight plain',true)+'</small>' : ''}
 ${reviewSummary(e, t)}
 <div class="actions">${e.draft.takeReviews?.[row.id]?.[t.job]?.pickup || t.comp?.sources.some(s=>e.draft.takeReviews?.[row.id]?.[s.job]?.pickup) ? '' : button('Align & select', 'chooseTake', t.job, 'tight')}${button('Review take', 'rateTake', t.job, 'tight')}${link('Original', t.kind === 'recorded' ? original(t.source) : media(t, t.source), 'plain tight', true)}</div></article>`,
   )
   .join('<hr>')}</section>`;
}
function align(t, row) {
  const chosen = state.ep.draft.selected[row.id];
  const match = chosen?.job === t.job ? chosen : null;
  const s = t.suggestion;
  openDialog(
    'Align the performance',
    form(
      'selectTake',
      hidden('job', t.job) +
        hidden('cue', row.id) +
        `<strong>${h(row.speaker)} · ${h(t.session)}</strong><p>${h(row.dub || row.en)}</p>
 <video id="alignVideo" src="${file('render', 'review.mp4')}" preload="metadata" muted aria-label="Audition picture"></video>
 <div class="actions">${button('Audition with picture', 'hearLine', t.job, 'tight')}${button('Stop', 'stopAudition', '', 'plain tight')}</div>
 <div class="grid keep">${control('Offset (ms)', 'offset', match?.offset ?? 0, -120000, 120000)}${control('Gain (dB)', 'gain', match?.gain ?? 0, -48, 12)}
 ${control('Trim start (ms)', 'trim', match?.trim ?? 0, 0, 120000)}${control('Trim end (ms)', 'tail', match?.tail ?? 0, 0, 120000)}</div>
 <details class="stack" ${document.documentElement.dataset.view === 'advanced' || match?.offsetExtra || match?.trimExtra || match?.tailExtra ? 'open' : ''}>
 <summary>Adjust individual samples</summary><small>48 samples equal one millisecond. Add these to the values above.</small>
 ${control('Offset adjustment (samples)', 'offsetExtra', match?.offsetExtra || 0, -47, 47)}
 ${control('Additional start trim (samples)', 'trimExtra', match?.trimExtra || 0, 0, 47)}
 ${control('Additional end trim (samples)', 'tailExtra', match?.tailExtra || 0, 0, 47)}
 </details>
 <div class="split"><output id="fit"></output>${button('Use detected onset', 'alignOnset', t.job, 'tight')}</div>
 <small>Onset ${Math.round(t.onset / 48)} ms · Suggested offset ${s.offset} ms. Trims affect only the working mix. No time stretch.</small>` +
        reviewer() +
        check('I listened and checked timing, delivery and character.', 'heard', false, true) +
        submit('Select take'),
    ),
  );
  fit();
}
const line = () => spoken(state.ep).find((r) => r.id === focus);
const take = (id) => state.ep.takes.find((t) => t.current && t.job === id && t.cue === focus);
function timing() {
  const f = $('[data-form=selectTake]');
  if (!f) return null;
  const p = Object.fromEntries(new FormData(f)),
    t = take(p.job),
    r = line();
  if (!r || !t) return null;
  return {
    start: ((r.in + Number(p.offset)) * 48 + Number(p.offsetExtra)) / 48,
    trim: Number(p.trim) + Number(p.trimExtra) / 48,
    length: (t.samples - (Number(p.trim) + Number(p.tail)) * 48 - Number(p.trimExtra) - Number(p.tailExtra)) / 48,
    gain: Number(p.gain),
    t,
    r,
  };
}
function fit() {
  const m = timing();
  if (!m) return;
  const v = $('#fit'),
    delta = Math.ceil((Math.round(m.length * 48) + Math.round(m.start * 48) - m.r.out * 48) / 48);
  v.className = m.start < 0 || delta > 0 || m.length <= 10 ? 'warn' : 'muted';
  v.textContent =
    m.start < 0 || m.length <= 10
      ? 'Check placement'
      : delta > 0
        ? delta + ' ms over cue'
        : -delta + ' ms spare';
  if (m.start >= 0 && m.length > 10)
    v.textContent += ' · Sample ' + Math.round(m.start * 48) + ' · ' + Math.round(m.length * 48) + ' samples';
}
async function hear() {
  playbackCleanup();
  const m = timing();
  if (!m || m.start < 0 || m.length <= 10) throw Error('Check timing and trims.');
  const video = $('#alignVideo'),
    ctx = new AudioContext();
  let track,
    stopped = false;
  const events = new AbortController();
  const interrupted = () => {
    playbackCleanup();
    toast('Picture playback interrupted. Audition again to check timing.');
  };
  playbackCleanup = () => {
    if (stopped) return;
    events.abort();
    stopped = true;
    video.pause();
    track?.stop();
    ctx.close().catch(() => {});
    playbackCleanup = () => {};
  };
  try {
    await ctx.resume();
    const res = await fetch(media(m.t, m.t.file));
    if (!res.ok) throw Error('Check the working take.');
    const buf = await ctx.decodeAudioData(await res.arrayBuffer());
    if (stopped || !video.isConnected) return playbackCleanup();
    const gain = ctx.createGain();
    gain.gain.value = 10 ** (m.gain / 20);
    video.muted = true;
    video.currentTime = Math.max(0, m.start / 1000 - 0.45);
    await video.play();
    if (stopped) return;
    track = ctx.createBufferSource();
    track.buffer = buf;
    track.connect(gain).connect(ctx.destination);
    const wait = m.start / 1000 - video.currentTime,
      skip = Math.max(0, -wait);
    for (const event of ['waiting','seeking','pause','ended','error'])
      video.addEventListener(event, interrupted, {signal: events.signal});
    track.onended = playbackCleanup;
    track.start(
      ctx.currentTime + Math.max(0, wait),
      m.trim / 1000 + skip,
      Math.max(0.001, m.length / 1000 - skip),
    );
  } catch (err) {
    playbackCleanup();
    throw err;
  }
}

function processing(d) {
  const cast = Object.keys(d.cast).sort();
  if (!cast.length) return '';
  const unsupported = ['afftdn','equalizer','deesser','acompressor'].filter(name => !state.desk.features?.voiceFilters?.includes(name));
  const panels = cast.map((name, i) => {
    const fx = d.bus?.effects?.[name] || {};
    const active = fx.presence || fx.threshold || fx.deess || fx.noise;
    return `<details><summary>${h(name)} · ${active ? 'Processing on' : 'Dry'}</summary>
      ${hidden('character' + i, name)}
      ${control('Noise reduction (dB)', 'noise' + i, fx.noise || 0, 0, 12)}
      ${control('Presence at 3.5 kHz (dB)', 'presence' + i, fx.presence || 0, -6, 6)}
      ${control('De-essing (%)', 'deess' + i, fx.deess || 0, 0, 100)}
      ${control('Compressor threshold (dBFS)', 'threshold' + i, fx.threshold || 0, -36, 0)}
    </details>`;
  });
  return `<details class="stack"><summary>Character effects · ${cast.filter((name) => Object.hasOwn(d.bus?.effects || {}, name)).length} active</summary>
    ${unsupported.length ? '<p>Missing FFmpeg filters · '+h(unsupported.join(', '))+'. Keep the corresponding controls at zero.</p>' : ''}
    <small>Zero bypasses each control. Noise reduction assumes a −45 dB floor. Compression uses a 3:1 ratio, 10 ms attack and 120 ms release. Start with small adjustments and listen again after saving.</small>
    ${panels.join('')}
    <small>Applies to every selected take of the character before gain, including dialogue and character stems. The original recordings and dry auditions stay unchanged.</small>
  </details>`;
}

function levels(d) {
  const balance = d.bed
    ? `<div class="grid keep">${control('Dialogue (dB)', 'dialogueGain', d.dialogueGain, -48, 12)}${control('M&E (dB)', 'bedGain', d.bedGain, -48, 12)}</div>
       ${control('Reduce effects under takes (dB)', 'duck', d.bus?.duck || 0, 0, 18)}
       ${select('Loudness check', 'lufs', {0: 'Meter only', '-16': '−16 LUFS', '-23': '−23 LUFS', '-24': '−24 LUFS'}, d.bus?.lufs || 0)}
       <small>Check the final mix within 1 LU of the chosen target.</small>`
    : hidden('dialogueGain', d.dialogueGain) + hidden('bedGain', d.bedGain) +
      hidden('duck', d.bus?.duck || 0) + hidden('lufs', d.bus?.lufs || 0);
  return `<section class="panel stack"><h2>Balance</h2>${form('levels',
    processing(d) + '<details class="stack"><summary>Mix options</summary>' + balance +
    check('Write separate 24-bit character stems', 'stems', !!d.bus?.stems) +
    '<small>Up to 32 full-length files. Character stems include take gains. Master balance is applied separately.</small></details>' +
    '<small>Saving clears mix and delivery approvals. Rebuild the preview to hear changes.</small>' +
    submit('Save levels', '')
  )}</section>`;
}

function mix(e, lines, have) {
  const d = e.draft,
    r = e.results.mix,
    bed = list(e, 'effects'),
    s = e.signatures.mix;
  const selected = Object.values(d.selected);
  const late = (x) => {
    const choice = d.selected[x.id];
    return choice.start + choice.samples > x.out * 48;
  };
  const pending = pickups(e);
  const problems = lines.filter(
    (x) =>
      pending.has(x.id) ||
      !d.selected[x.id] ||
      d.selected[x.id].clip ||
      late(x) ||
      d.selected[x.id].scope !== 'release',
  );
  const cueNames = new Map(lines.map((x, i) => [x.id, i + 1 + ' · ' + x.speaker]));
  return `<div class="cols">
 <div class="stack">
 <section class="panel stack"><div class="split"><h2>${r?.dialogueOnly ? 'Dialogue preview' : r ? 'English mix' : 'Build a mix'}</h2>${chip(e.includeMix ? 'Approved' : have + ' / ' + lines.length + ' takes', e.includeMix ? '' : 'neutral')}</div>
 ${
   !r
     ? `<p>Keep dialogue and music separate until the final mix. Preview dialogue with one selected take.</p>`
     : `<video controls src="${file('mix', 'performance.mp4')}" preload="metadata" aria-label="Picture with the current English performance"></video>
 ${facts({ Peak: r.meter.truePeakDb + ' dBTP', Integrated: r.meter.lufs + ' LUFS', Placed: r.placed, Missing: r.missing.length })}
 ${r.dialogueOnly ? '<p class="warn">No approved music and effects. This is a dialogue-only preview.</p>' : ''}
 <details><summary>Stems & placement record</summary><div class="stack small">${['dialogue.wav', ...(r.dialogueOnly ? [] : ['effects.wav', 'english-mix.wav'])].map((name) => `<div><small>${name}</small>${audio(name, file('mix', name))}</div>`).join('')}${Object.entries(r.characterStems || {}).map(([name,path])=>link(name+' · WAV',file('mix',path),'tight')).join('')}
 ${r.stereoCorrelation != null ? '<small>Stereo correlation · '+h(r.stereoCorrelation)+'</small>' : ''}
 ${link('Placement record', file('mix', 'mix.json'), '', true)}</div></details>
 ${r.issues.length ? `<div class="cues">${r.issues.map((v) => (v.cue ? button((cueNames.get(v.cue) || 'Line') + ' · ' + v.reason, 'voiceLine', v.cue, 'tight') : `<p class="warn">${h(v.reason)}</p>`)).join('')}</div>` : ''}`
 }
 ${selected.length && !s ? `<div>${button(r ? 'Rebuild preview' : d.bed ? 'Mix with picture' : 'Preview dialogue', 'run', 'mix', 'primary')}</div>` : ''}
 ${
   e.includeMix
     ? `<p>Directed by ${h(s.director)} · Mix approved by ${h(s.mixer)}</p><div>${link('Continue to delivery', next(e, 'delivery'), 'primary')}</div>`
     : r?.complete
       ? form(
           'signMix',
           input('Voice director', 'director', '', 'required maxlength="72"') +
             input('Mix engineer', 'mixer', '', 'required maxlength="72"') +
             input('Listening setup and checks', 'listening', '', 'required maxlength="360"') +
             check('The director approved pronunciation, acting, rhythm and sync.', 'heard', false, true) +
             check(
               'The mixer approved balance, stems, peaks, sync and the target level.',
               'synced',
               false,
               true,
             ) +
             submit('Approve English mix'),
         )
       : ''
 }
 </section>
 ${problems.length ? `<details><summary>Check ${problems.length} lines</summary><div class="cues">${problems.map((x) => button(cueNames.get(x.id) + ' · ' + (pending.has(x.id) ? 'Pickup' : !d.selected[x.id] ? 'Needs take' : d.selected[x.id].clip ? 'Clipped' : late(x) ? 'Overrun' : 'Review only'), 'voiceLine', x.id, 'tight')).join('')}</div></details>` : ''}</div>
 <div class="stack">
 <section class="panel stack">
 <h2>Music & effects</h2><small>Use a licensed, dialogue-free stereo WAV or FLAC from file zero. This program needs ${e.mixSamples.toLocaleString()} samples at 48 kHz after conversion, including initial silence.</small>
 ${d.bed ? `<p>${h(bed.find((a) => a.id === d.bed.asset)?.name)} · Confirmed by ${h(d.bed.reviewer)}</p>${audio('Audition current music and effects', original(d.bed.asset) + '?audition=1')}<div class="actions">${link('Original', original(d.bed.asset), 'tight')}${button('Detach', 'clearBed', '', 'plain tight')}</div>` : ''}
 <div>${button('Import stem', 'uploadBed')}<input type="file" id="effectsInput" accept=".wav,.flac" hidden></div>
 ${bed.length ? `<details ${!d.bed ? 'open' : ''}><summary>Choose stem</summary>${form('bed', select('Music and effects', 'asset', options(bed), d.bed?.asset || bed[0].id) + allowed() + reviewer() + check('I confirm the rights, absence of dialogue and full program alignment.', 'checked', false, true) + submit('Use stem'))}</details>` : ''}
 </section>
 ${d.bed || selected.length ? levels(d) : ''}
 </div></div>`;
}
export function voice(e) {
  if (!e.signatures.language || !e.signatures.picture)
    return `<section class="panel stack"><h2>Start with approved dialogue</h2><p>Check the picture and English before casting. Voices are optional.</p><div class="actions">${link('Review English', next(e, 'english'), 'primary')}${link('Delivery without a dub', next(e, 'delivery'))}</div></section>`;
  const d = e.draft,
    lines = spoken(e),
    have = assigned(e).length;
  if (current !== e.id) {
    focus = '';
    mode = 'lines';
    current = e.id;
    session = null;
  }
  if (!lines.length)
    return `<section class="panel stack"><h2>No spoken lines</h2><p>Identify a dialogue or narration cue and assign the speaker before casting.</p>${link('Open English', next(e, 'english'))}</section>`;
  if (!inSession(lines).length) session = null;
  const queue = inSession(lines);
  const pending = pickups(e);
  const row = queue.find((x) => x.id === focus) || queue.find((x) => !d.selected[x.id]) || queue[0];
  focus = row.id;
  const member = Object.hasOwn(d.cast, row.speaker) ? d.cast[row.speaker] : null;
  const head = `<div class="stack small voice-heading">
 <div id="recovery" class="panel stack" hidden></div>
 <div class="split"><div class="actions">${button('Performances', 'soundTab', 'lines', mode === 'lines' ? 'tight' : 'plain tight')}${button('Mix & sign off', 'soundTab', 'mix', mode === 'mix' ? 'tight' : 'plain tight')}</div><small>${have} / ${lines.length} selected</small></div>
 </div>`;
  if (mode === 'mix') return head + mix(e, lines, have);
  return (
    head +
    `<div class="cols"><div class="stack">
 <section class="panel stack">
 <div class="split">${button('Recording sessions', 'sessions', '', 'tight')}${session !== null ? button('All characters', 'allActors', '', 'plain tight') : ''}</div>
 ${session !== null ? `<small>${h(session || 'Unassigned')} · ${queue.filter((x) => d.selected[x.id]).length} / ${queue.length} selected</small>` : ''}
 ${select('Spoken line', 'linePicker', Object.fromEntries(lines.map((x, i) => [x.id, (pending.has(x.id) ? 'Pickup · ' : d.selected[x.id] ? '✓ ' : '') + (i + 1) + ' · ' + (x.speaker || 'Unassigned') + ' · ' + (x.dub || x.en).slice(0, 64)]).filter((_, i) => session === null || lines[i].speaker === session)), focus)}
 <div id="actorScreen" class="stack"><video id="actorVideo" controls preload="metadata" src="${file('render', 'review.mp4')}" aria-label="Reference and picture for performance"></video>
 <div class="split"><strong>${h(row.speaker || 'Assign a speaker')}</strong>${button(clock(row.in) + ' – ' + clock(row.out), 'playLine', '', 'plain tight')}</div>
 ${pending.has(row.id) ? `<p class="warn">Pickup · ${h(pending.get(row.id))}</p>` : ''}
 ${direction()}
 <p class="script-line">${h(row.dub || row.en)}</p>${row.direction ? `<small>${h(row.direction)}</small>` : ''}
 </div><div class="actions">${row.speaker ? button(member ? 'Change performer' : 'Cast performer', 'cast', focus, member ? '' : 'primary') : link('Assign speaker in English', next(e, 'english'))}
 ${pending.size ? button('Next pickup · ' + pending.size, 'nextPickup', '', 'tight') : ''}
 ${have === lines.length ? button('Open mix', 'soundTab', 'mix', 'primary') : queue.some((r) => !d.selected[r.id]) ? button('Next missing', 'nextMissing', '', 'plain tight') : button('Next character', 'nextActor', '', 'tight')}</div></section>
 </div><div class="stack">
 ${recording(e, row, member)}
 ${takes(e, row) || (member ? '' : `<section class="panel stack"><h2>Choose a performance</h2><p>${!row.speaker ? 'Assign the dialogue to a character in English.' : !member ? 'Start with a performer and the scope of their permission.' : 'Prepare the first take for this cue. Listen with picture before selecting it.'}</p><p class="muted">Earlier takes remain in History. Changing a line or performer requires a new check.</p></section>`)}
 <details><summary>Cast · ${Object.keys(d.cast).length}</summary>${
   Object.values(d.cast)
     .map((m) => `<div class="split">${h(m.character)}<small>${h(m.credit)} · ${h(m.scope)}</small></div>`)
     .join('') || '<small>Choose a spoken line to cast a performer.</small>'
 }</details>
 </div></div>`
  );
}
export function refreshVoice() {
  if (state.panel === 'voice') loadRecovery();
}
export function initVoice(ctx) {
  const { handlers, forms, wrap, render, run, save, upload } = ctx;
  let cancelPreview = () => {};
  initCapture(ctx, () => cancelPreview());
  async function done(name, p) {
    await save(name, p);
    closeDialog(true);
    await render();
  }
  const canLeave = () =>
    !$('main [data-edited]') || confirm('Discard unsaved changes to the performance settings?');
  async function navigate(id) {
    $('#actorVideo')?.pause();
    focus = id;
    mode = 'lines';
    await render();
  }
  Object.assign(handlers, {
    soundTab: async (id) => {
      if (!canLeave()) return;
      mode = id;
      await render();
    },
    sessions: () => {
      if ($('main [data-edited]'))
        throw Error('Save or finish your take settings before switching sessions.');
      $('#actorVideo')?.pause();
      sessionSheet(state.ep);
    },
    actorSession: (index) => {
      const group = sessions(state.ep)[Number(index)];
      const first = group.lines.find((x) => x.pickup) || group.lines.find((x) => !x.selected) || group.lines[0];
      session = group.speaker;
      closeDialog(true);
      return navigate(first.row.id);
    },
    sessionLine: (id) => {
      const row = spoken(state.ep).find((r) => r.id === id);
      session = row.speaker;
      closeDialog(true);
      return navigate(id);
    },
    allActors: () => {
      if (!canLeave()) return;
      session = null;
      return navigate(focus);
    },
    nextActor: () => {
      if (!canLeave()) return;
      const e = state.ep;
      const next = spoken(e).find((x) => !e.draft.selected[x.id]);
      if (!next) return;
      session = next.speaker;
      return navigate(next.id);
    },
    voiceLine: (id) => {
      if (!canLeave()) return;
      session = null;
      return navigate(id);
    },
    cast: () => castDialog(state.ep, line(), state.ep.draft.cast[line().speaker]),
    uploadTake: () => $('#takeInput').click(),
    uploadBed: () => $('#effectsInput').click(),
    combineRecordings: () => {
      if ($('main [data-edited]')) throw Error('Finish pending settings before combining takes.');
      $('#actorVideo')?.pause();
      compDialog(state.ep,line());
    },
    chooseTake: (id) => align(take(id), line()),
    rateTake: (id) => {
      if (!canLeave()) return;
      $('#actorVideo')?.pause();
      reviewDialog(take(id));
    },
    nextPickup: () => {
      if (!canLeave()) return;
      const e = state.ep, rows = spoken(e), pending = pickups(e);
      const i = rows.findIndex((r) => r.id === focus);
      const next = [...rows.slice(i + 1), ...rows.slice(0, i + 1)].find((r) => pending.has(r.id));
      if (!next) return;
      session = next.speaker;
      return navigate(next.id);
    },
    nextMissing: () => {
      if (!canLeave()) return;
      const e = state.ep,
        rows = inSession(spoken(e)),
        i = rows.findIndex((x) => x.id === focus);
      return navigate(
        [...rows.slice(i + 1), ...rows.slice(0, i + 1)].find((x) => !e.draft.selected[x.id]).id,
      );
    },
    alignOnset: (id) => {
      playbackCleanup();
      const f = $('[data-form=selectTake]'),
        s = take(id).suggestion;
      for (const k of ['trim', 'tail', 'offset']) f.elements[k].value = s[k];
      for (const k of ['trimExtra', 'tailExtra', 'offsetExtra']) f.elements[k].value = 0;
      f.elements.heard.checked = false;
      menu().dataset.dirty = 'yes';
      fit();
    },
    hearLine: hear,
    stopAudition: () => playbackCleanup(),
    rehearse: () => { cancelPreview(); return rehearse(line()); },
    stopRehearsal,
    actorScreen: () => document.fullscreenElement ? document.exitFullscreen() : $('#actorScreen').requestFullscreen(),
    playLine: async () => {
      cancelPreview();
      stopRehearsal();
      const v = $('#actorVideo'),
        r = line();
      v.currentTime = Math.max(0, r.in / 1000 - 0.4);
      v.muted = false;
      await v.play();
      const stop = () => {
        if (v.currentTime > r.out / 1000 + 0.45) {
          v.pause();
          v.removeEventListener('timeupdate', stop);
        }
      };
      cancelPreview = () => {
        v.removeEventListener('timeupdate', stop);
        v.removeEventListener('pause', cancelPreview);
        cancelPreview = () => {};
        v.pause();
      };
      v.addEventListener('timeupdate', stop);
      v.addEventListener('pause', cancelPreview, { once: true });
    },
    unselect: (cue) => done('selectTake', { cue, clear: true }),
    clearBed: () => done('bed', {}),
    originalOnly: () =>
      confirm('Leave the English mix out of this delivery? You can approve it again later.') &&
      done('originalOnly', {}),
  });
  Object.assign(forms, {
    performer: (p) =>
      done('performer', {
        ...p,
        pace: Number(p.pace),
        automatic: p.kind === 'stock' && !!p.automatic,
        permitted: !!p.permitted,
      }),
    compTake: async (p) => {
      const row = line();
      const e = await save('takeRequest',{kind:'recorded',character:row.speaker,cue:row.id,
        session:p.session,comp:compInput(p)});
      closeDialog(true);
      await run('take',e);
    },
    takeRequest: async (p) => {
      if (p.kind === 'recorded' && !p.asset) throw Error('Choose a recording for this line.');
      const e = await save('takeRequest', { ...p, authorized: !!p.authorized, all: !!p.all });
      await run('take', e);
    },
    reviewTake: (p) => done('reviewTake', { ...p, pickup: !!p.pickup, rating: Number(p.rating) }),
    selectTake: (p) =>
      done('selectTake', {
        ...p,
        trim: Number(p.trim),
        offset: Number(p.offset),
        tail: Number(p.tail),
        offsetExtra: Number(p.offsetExtra),
        trimExtra: Number(p.trimExtra),
        tailExtra: Number(p.tailExtra),
        gain: Number(p.gain),
        heard: !!p.heard,
      }),
    bed: (p) => done('bed', { ...p, checked: !!p.checked }),
    levels: (p) => {
      const effects = [];
      for (let i = 0; Object.hasOwn(p, 'character' + i); i++) {
        effects.push([p['character' + i], {
          noise: Number(p['noise' + i]),
          presence: Number(p['presence' + i]),
          deess: Number(p['deess' + i]),
          threshold: Number(p['threshold' + i]),
        }]);
      }
      return done('levels', {
        dialogueGain: Number(p.dialogueGain),
        bedGain: Number(p.bedGain),
        bus: { stems: !!p.stems, duck: +p.duck, lufs: +p.lufs, effects: Object.fromEntries(effects) },
      });
    },
    signMix: (p) =>
      done('signMix', { ...p, heard: !!p.heard, synced: !!p.synced, job: state.ep.versions.mix }),
  });
  menu().addEventListener('close', () => playbackCleanup());
  document.addEventListener('input', (ev) => {
    const t = ev.target;
    if (t.closest('[data-form=performer]') && t.name === 'kind' && $('#stock'))
      $('#stock').hidden = t.value !== 'stock';
    if (t.closest('[data-form=selectTake]') && ['gain', 'offset', 'tail', 'trim', 'offsetExtra', 'trimExtra', 'tailExtra'].includes(t.name)) {
      playbackCleanup();
      $('[data-form=selectTake] [name=heard]').checked = false;
      fit();
    }
  });
  document.addEventListener('change', (ev) => {
    const t = ev.target;
    if (t.id === 'takeInput' || t.id === 'effectsInput')
      wrap(() => t.id === 'takeInput' ? upload(t.files[0], 'take', line().id) : upload(t.files[0], 'effects'));
    if (t.name === 'linePicker') {
      if (capturing() || state.busy || !canLeave()) {
        t.value = focus;
        return;
      }
      wrap(() => navigate(t.value));
    }
  });
}
