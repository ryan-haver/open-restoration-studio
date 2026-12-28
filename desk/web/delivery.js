import { blocking } from './notes.js';
import {
  $,
  state,
  stages,
  active,
  h,
  chip,
  bytes,
  field,
  input,
  select,
  submit,
  form,
  button,
  link,
  check,
  facts,
  file,
  next,
  openDialog,
  closeDialog,
  running,
} from './ui.js';

export function destination(e) {
  const d = e.draft,
    b = state.desk;
  openDialog(
    'Delivery settings',
    form(
      'delivery',
      select('Deliverable', 'goal', b.goals, e.goal) +
        select('Original audio label', 'audioTag', b.audioTags, d.audioTag || 'und') +
        '<small>Choose a language after listening. An unconfirmed track keeps a neutral label. The original sound stays selectable and plays by default.</small>' +
        check('Also embed the styled ASS track when delivering English', 'styled', !!d.styled) +
        '<small>English includes SRT and, when the timing matches, ASS. Changing settings requires a new master check and pauses automation. Earlier files remain in History.</small>' +
        submit('Save delivery settings'),
    ),
  );
}
export function blocked(e) {
  if (!e.results.render || !e.signatures.picture) return ['picture', 'Review and approve the picture first'];
  if (e.goal !== 'picture' && (!e.draft.cues.length || !e.signatures.language))
    return ['english', 'Review and approve the English cues first'];
  if (e.goal !== 'picture' && e.draft.styled && e.results.language?.assAvailable === false)
    return ['english', 'Adjust the cue times or disable styled delivery in settings'];
  if (e.goal === 'dub' && !e.includeMix) return ['voice', 'Approve a complete English mix first'];
  return null;
}
export function conversions(e) {
  const choices = Object.fromEntries(Object.entries(stages).filter(([key]) => key.startsWith('export_')));
  const missing = { ...state.desk.features.unavailableFormats };
  const { size, clock, masterBytes, streams } = e.results.master;
  const pal = size.join('x') === '720x576' && clock.fps.join('/') === '25/1' &&
    clock.aspect[0] * 576 !== clock.aspect[1] * 720;
  if (pal) missing.mxf = missing.pal_mxf;
  if (e.results.master.tracks.some(t => t.kind === 'audio' && t.channels > 2))
    missing.mxf = 'mono or stereo sound on every track';
  if (clock.audioRate !== 48000) missing.mxf = 'a 48 kHz original';
  const ready = Object.fromEntries(Object.entries(choices).filter(([key]) => !missing[key.slice(7)]));
  const unavailable = Object.entries(choices).filter(([key]) => missing[key.slice(7)]);
  const estimate = masterBytes + size[0] * size[1] * clock.frames * 6 +
    (streams || 1) * clock.audioSamples * 16;
  const files = e.jobs.filter(j => choices[j.kind] && j.state === 'done' && j.rev === e.rev).map(j => {
    const url = '/v1/derivatives/' + j.id + '/';
    return `<article class="stack small"><strong>${h(choices[j.kind])}</strong>
      <small>${h(new Date(j.ended).toLocaleString())} · Checked copy, pending review</small>
      <div class="actions">${link('Download converted ZIP', url + 'derivative.zip', 'tight')}
      ${link('Conversion report', url + 'conversion.json', 'tight')}</div></article>`;
  }).join('');
  const limited = state.desk.team && !['admin', 'editor'].includes(state.desk.team.role);
  return `<details><summary>Make another format</summary>
    <p>Convert this approved master locally. Check the new copy in its destination player before use.</p>
    <small>Each ZIP includes ${e.results.master.dub ? 'both audio tracks' : 'original audio'} as separate broadcast WAV files, ${e.goal !== 'picture' ? 'subtitle sidecars, ' : ''}checksums and a conversion report. PNG sequences have no embedded audio.</small>
    <p class="advanced-only">Keeps the program clock. Editing uses ProRes HQ. MXF uses DNxHR HQ or intra MPEG-2 for anamorphic PAL. Verify recipient requirements separately.</p>
    <p>Allow about ${bytes(estimate)} to start, plus space for the final ZIP. Estimate uses uncompressed frames and stereo sound. ${bytes(state.desk.available)} available.</p>
    ${unavailable.map(([key, label]) => `<small>${h(label)} needs ${h(missing[key.slice(7)])}.</small>`).join('')}
    ${limited ? '<p>Ask an editor to queue a conversion.</p>' : e.jobs.some(active) ?
      '<p>Wait for the active job. See Activity for progress or cancellation.</p>' :
      !Object.keys(ready).length ? '<p>Check Local tools in the Studio guide.</p>' :
      form('convert', select('Output format', 'kind', ready, 'export_screening') + submit('Queue conversion'))}
    </details>${files}`;
}

export function delivery(e) {
  const d = e.draft,
    b = state.desk,
    r = e.results.master,
    s = e.signatures.release;
  const problem = blocked(e),
    eng = e.goal !== 'picture',
    dub = e.goal === 'dub';
  const tracks = r
    ? `<div class="tracks">${r.tracks
        .map(
          (t) => `<div class="split">
 <span>${h(t.title || 'Picture')}</span><span class="muted">${h([t.codec, t.language, t.default ? 'default' : ''].filter(Boolean).join(' · '))}</span></div>`,
        )
        .join('')}</div>`
    : '';
  const bundle = s && e.packageDigest
    ? `<div class="stack small">
      ${link('Save delivery ZIP', '/v1/episodes/' + e.id + '/delivery/' + e.versions.master + '/' + e.rev + '/' + e.packageDigest, 'primary')}
      <small>Approved MKV${eng ? (r.english?.assAvailable === false ? ', SRT' : ', SRT, ASS') : ''} and a checksum manifest. Excludes notes, source files and recordings outside the mix.</small>
      ${conversions(e)}
      <details><summary>Verify the ZIP offline</summary>
      <p>Keep this manifest SHA-256 separate from the ZIP. Compare it using the local verification tool.</p>
      <code id="packageDigest">${h(e.packageDigest)}</code>
      <p>Local conversions use the extracted bundle and this digest. Choose preservation, screening, editing, dnxhr, mxf or frames. Captions stay separate. Recheck new outputs.</p>
      <code>python -B -m tools.export_profile extracted screening screening-copy --manifest-sha256 ${h(e.packageDigest)}</code></details>
    </div>` : '';
  const files = r
    ? `<div class="actions">${link(s ? 'Save approved MKV' : 'Download review copy', file('master', 'master.mkv'), bundle ? '' : 'primary')}
 ${eng ? link('English SRT', file('master', 'english.srt'), '', true) + (r.english?.assAvailable === false ? '<small>ASS omitted to preserve timing.</small>' : link('English ASS', file('master', 'english.ass'), '', true)) : ''}</div>`
    : '';
  const enabled = !problem && !running();
  const primary = problem
    ? `<p>${h(problem[1])}</p><div>${link('Continue', next(e, problem[0]), 'primary')}</div>`
    : enabled
      ? `<p>Studio will assemble a separate MKV and decode it to compare every frame, audio sample and subtitle with the reviewed versions.</p><div>${button('Stage and verify MKV', 'run', 'master', 'primary')}</div>`
      : '<p>Wait for the active job to finish.</p>';
  return `<div class="cols">
 <section class="panel stack">
 <div class="split"><h2>${r ? 'Master verified' : 'Prepare your master'}</h2>${chip(s ? 'Approved' : r ? 'Awaiting your review' : 'Draft', s ? '' : 'attention')}</div>
 <div class="split"><strong>${h(b.goals[e.goal])}</strong>${button('Change settings', 'destination', '', 'tight')}</div>
 ${facts({ Picture: e.results.render?.size.join(' × ') || 'Pending', Sound: dub ? 'Original + English' : 'Original', English: eng ? d.cues.length + (d.cues.length === 1 ? ' cue' : ' cues') : 'Omitted', Container: 'MKV', Destination: 'Private workspace', [r ? 'File size' : 'Space to reserve']: r ? bytes(r.masterBytes) : e.results.render ? bytes(e.deliveryBytes) : 'After render' })}
 ${tracks}${bundle}${r ? files : primary}
 ${
   r
     ? `<details><summary>Verification & versions</summary>
 ${facts({ 'Decoded frames': r.video.frames.toLocaleString(), 'Seek frames': r.video.seekFrames.join(', '), 'Original samples': r.clock.audioSamples.toLocaleString(), 'Original end': r.clock.audioDifferenceMs + ' ms', 'English end': r.dub ? r.dub.differenceMs + ' ms' : 'None', Subtitles: r.subtitles })}
 <small>SHA-256 · MKV</small><code>${h(r.masterSha256)}</code>
 <div class="actions">${link('Verification', file('master', 'verification.json'), 'tight', true)}${link('Private decision log', '/v1/episodes/' + e.id + '/record', 'tight')}</div>
 </details>`
     : ''
 }
 </section>
 <aside class="panel stack">
 <h2>Final review</h2>
 ${
   s
     ? `<p>Confirmed by ${h(s.name)} on ${h(new Date(s.when).toLocaleString())}.</p><small>${h(s.playback)}</small><code>SHA-256 ${h(s.file)}</code>${link('Private decision log', '/v1/episodes/' + e.id + '/record', 'tight')}`
     : blocking(e)
       ? '<p>Resolve open release holds in QC before approval.</p>'
     : r && state.desk.team && state.desk.team.role !== 'approver'
       ? '<p>Ready for an independent approver. Share the link to this edition with your release reviewer.</p>'
     : r
       ? form(
           'approve',
           (state.desk.team
             ? '<p>Approving as <strong>' + h(state.desk.team.id) + '</strong></p>'
             : input('Reviewer name', 'name', '', 'required maxlength="64"')) +
             field(
               'Playback devices and exception decisions',
               '<textarea required maxlength="240" rows="2" name="playback"></textarea>',
             ) +
             check(
               'I played the exported file, checked sync at the beginning, middle and end, and reviewed the flagged shots.',
               'checked',
               false,
               true,
             ) +
             check(
               'I tested seeking and all selected audio and subtitle tracks on a second player.',
               'compared',
               false,
               true,
             ) +
             check('Rights and approvals cover this use and destination.', 'rights', false, true) +
             submit('Approve this version'),
         )
       : '<p>Check the exported file at normal speed on two players. Look at faces in the background, scene changes, speaking cues and the last frame.</p><small>Technical checks cannot decide whether the performance, translation or drawing is right. No automatic publishing.</small>'
 }
 ${r && !s ? `<div class="actions">${link('Revise picture', next(e, 'picture'), 'plain tight')}${eng ? link('Edit English', next(e, 'english'), 'plain tight') : ''}${dub ? link('Revise mix', next(e, 'voice'), 'plain tight') : ''}</div>` : ''}
 </aside></div>`;
}
export function initDelivery({ handlers, forms, save, render, run }) {
  forms.convert = (p) => run(p.kind);
  handlers.destination = () => destination(state.ep);
  forms.delivery = async (p) => {
    const d = state.ep.draft;
    if (state.ep.goal === p.goal && (d.audioTag || 'und') === p.audioTag && !!d.styled === !!p.styled)
      return closeDialog(true);
    if ($('main [data-edited]') && !confirm('Discard the unfinished approval and change settings?')) return;
    await save('delivery', { ...p, styled: !!p.styled });
    closeDialog(true);
    await render();
  };
}
