import {
  h,
  active,
  api,
  openDialog,
  stages,
  modeOptions,
  input,
  submit,
  link,
  button,
  form,
  select,
  check,
  clock,
  bytes,
  modes,
  state,
  chip,
  facts,
  progress,
  jobBox,
  file,
  next,
  pageHead,
  crumbs,
} from './ui.js';
import { picture, sourceOptions, clockMore } from './picture.js';
import { english } from './language.js';
import { voice } from './voice.js';
import { availability, labels } from './guide.js';
import { remaining, series } from './series.js';
import { delivery } from './delivery.js';
import { automation, lead, backups } from './flow.js';
const add = () => button('＋ New project', 'new', '', 'primary');
const nameplate = (title, description, url, extra = '', icon = '') =>
  `<a class="card" href="${h(url)}">${icon ? `<div class="folder">${h(icon)}</div>` : ''}<div class="body"><h2>${h(title)}</h2><small>${h(description)}</small></div>${extra}<span class="arrow" aria-hidden="true">›</span></a>`;
export function home() {
  const b = state.desk;
  if (!b.projects.length)
    return `<section class="hero"><div class="kicker">Local production desk</div><h1>Start your first restoration</h1><p>Bring an episode from its original source to a finished master. Keep every decision and compare each version along the way.</p><div class="actions">${add()}${button('Try a sample', 'practiceInfo')}</div></section>
 <div class="steps">${[
   ['01', 'Choose the source', 'Select a local movie or a program from a DVD image.'],
   ['02', 'Review the details', 'Compare the artwork, English cues and performances on one timeline.'],
   ['03', 'Verify the master', 'Check the rendered file before you approve it for delivery.'],
 ]
   .map(([n, title, sub]) => `<div><h3><em>${n}</em>${title}</h3><p>${sub}</p></div>`)
   .join('')}</div>`;
  return (
    pageHead('Projects', 'Choose a project to continue working.', add()) +
    `<div class="grid">${b.projects
      .map((p) => {
        const eps = b.episodes.filter((e) => e.project === p.id);
        return nameplate(
          p.name,
          p.language + ' · ' + eps.length + ' ' + (eps.length === 1 ? 'episode' : 'episodes'),
          '#project/' + p.id,
          chip(modes[p.mode], 'neutral'),
          String(eps.length).padStart(2, '0'),
        );
      })
      .join('')}</div>`
  );
}
export function project(id) {
  const b = state.desk,
    p = b.projects.find((q) => q.id === id);
  if (!p) return home();
  const eps = b.episodes.filter((e) => e.project === id);
  return (
    crumbs([['Projects', '#home'], [p.name]]) +
    pageHead(
      p.name,
      p.language + ' · ' + eps.length + ' ' + (eps.length === 1 ? 'episode' : 'episodes'),
      button('Add from inbox', 'batch', id) + button('＋ Add episode', 'episode', id, 'primary'),
    ) +
    series(id)
  );
}
export function projectForm() {
  return form(
    'new',
    input(
      'Project name',
      'name',
      '',
      'autofocus required maxlength="80" placeholder="Series or film title"',
    ) +
      `<div class="grid">${input('First episode or scene', 'episode', 'Episode 1', 'required maxlength="100"')}${input('Spoken language', 'language', '', 'placeholder="e.g. Cantonese" required maxlength="48"')}</div>` +
      check('Start with a batch from the inbox', 'fromInbox') +
      select('Deliverable', 'goal', state.desk.goals, 'english') +
      modeOptions() +
      availability() +
      `<div class="dialog-foot">${submit('Create project')}</div>`,
  );
}
export function retryCandidates(b) {
  const latest = new Map();
  const busy = new Set();
  for (const j of b.jobs) {
    if (!latest.has(j.episode)) latest.set(j.episode, j);
    if (active(j)) busy.add(j.episode);
  }
  return b.episodes.flatMap((e) => {
    const j = latest.get(e.id);
    return j && j.rev === e.rev && !busy.has(e.id) && ['failed', 'interrupted'].includes(j.state)
      ? [{ j, e }]
      : [];
  });
}
function recovery(b) {
  const items = retryCandidates(b);
  if (!items.length) return '';
  const blocked = b.hold || b.fault || b.backup.busy;
  return `<section class="panel stack small"><h2>Review interrupted or failed jobs · ${items.length}</h2>
  <small>Check the cause before retrying. Only the latest attempt for the current settings appears here. ${b.paused ? 'Retries wait for Resume queue.' : ''}</small>
  <div class="cues">${items.map(({ e, j }) => `<article class="stack small"><div class="split">${link(b.projects.find((p) => p.id === e.project).name + ' · ' + e.name + ' · ' + stages[j.kind], next(e, lead(e)), 'plain tight')}${blocked ? '' : button('Retry this stage', 'retry', j.id, 'tight')}</div><small>${h(j.detail)}</small></article>`).join('')}</div></section>`;
}
export async function workerCheck() {
  const sample = await api('capacity', {});
  const b = state.desk;
  if (state.page !== 'activity') return;
  const gpu = Object.entries(sample.minimumMiB);
  const free = sample.freeMiB;
  const overview = {
    Build: b.build,
    Queue: b.fault ? 'Stopped' : b.hold ? 'Check worker' : b.paused ? 'Paused' : 'Available',
    'Jobs in queue': b.jobs.filter((j) => j.state === 'queued').length,
    'Working space': bytes(b.available),
    ...(sample.health ? {
      'Oldest queued job': sample.health.queued_jobs ? Math.ceil(sample.health.oldest_wait_seconds / 60) + ' min' : 'Queue empty',
      'Completed · 24h': sample.health.completed_jobs_24h,
      ...(sample.health.active_jobs ? { 'Last progress': sample.health.seconds_since_progress + 's ago' } : {}),
      ...(sample.health.gpu_sampled_peak_bytes > 0 ? { 'GPU 0 sampled peak': bytes(sample.health.gpu_sampled_peak_bytes) } : {}),
      'Failed or interrupted · 24h': sample.health.failed_or_interrupted_jobs_24h,
      'Latest local backup': sample.health.latest_local_backup_age_seconds < 0
        ? 'No local receipt'
        : Math.floor(sample.health.latest_local_backup_age_seconds / 3600) + ' h ago',
    } : {}),
    'GPU 0': !gpu.length
      ? 'No GPU models registered'
      : free === null
        ? 'Unable to measure'
        : free.toLocaleString() + ' MiB free',
  };
  openDialog(
    'Worker check',
    `<div class="stack">${facts(overview)}
   ${gpu.map(([key, min]) => `<div class="split"><span>${h(labels[key])} · ${min.toLocaleString()} MiB</span>${chip(!b.providers[key]?.available ? 'Check files' : free === null ? 'Unknown' : free < min ? 'Low memory' : 'Meets minimum', !b.providers[key]?.available || free === null || free < min ? 'attention' : '')}</div>`).join('')}
   <small>Measured ${h(new Date(sample.measured).toLocaleTimeString())}. Each GPU job checks free memory again under the device lock. A snapshot reserves no memory. Manual processing works without GPU models.</small>${availability()}</div>`,
  );
}
export function activity() {
  const b = state.desk;
  return (
    pageHead(
      'Activity',
      b.paused
        ? 'Paused. Check interrupted jobs before resuming.'
        : 'One job runs at a time on this machine.',
      b.backup.busy
        ? ''
        : button('Check worker', 'workerCheck') +
            (!b.team || b.team.role === 'admin' ? button('Backups', 'backup') : '') +
            ((b.team && !['admin', 'editor'].includes(b.team.role)) || b.hold || b.fault
              ? ''
              : button(b.paused ? 'Resume queue' : 'Pause queue', b.paused ? 'resume' : 'pause')),
    ) +
    (!b.team || b.team.role === "admin" ? backups(b) : "") +
    recovery(b) +
    (b.hold
      ? `<div class="panel stack"><h2>Check interrupted worker</h2><p>Restart the desk. Verify that the earlier job and its children have stopped, then confirm the device is available. Leave the lock file in place. The queue stays paused until you resume it.</p>${b.fault ? '' : button('Confirm worker stopped', 'acknowledge', b.hold)}</div>`
      : '') +
    `<div class="stack">${
      b.jobs
        .map((j) => {
          const e = b.episodes.find((q) => q.id === j.episode);
          const eta = remaining(j, b.serverTime);
          return `<div class="panel stack small"><a href="${next(e, lead(e))}">${h(e.name)} · ${h(b.projects.find((p) => p.id === e.project).name)}</a>${progress(j)}${eta ? `<small>Current stage · ${h(eta)}</small>` : ''}<small>${h(new Date(j.queued).toLocaleString())}</small></div>`;
        })
        .join('') ||
      '<p class="panel">No jobs yet. When you analyze or render an episode, its progress will appear here.</p>'
    }</div>`
  );
}
function practiceTip(e, here) {
  if (!e.practice || e.practice.source !== e.draft.source) return '';
  const hints = {
    media:
      'Analyze this six-second clip. Check the flashes against three quiet clicks. Build a progressive reference at 25 fps.',
    picture:
      'Look for cuts at frames 50 and 100. Check the fine squares on the bottom left in each shot. The moving box changes position every two frames.',
    english: e.draft.cues.length
      ? 'Check the timing of the three lines against the flashes at 0.400, 2.400 and 4.400 seconds.'
      : 'Load the practice subtitles. Each cue starts with a flash and a click.',
    voice: 'This timing exercise has no dialogue. You can skip this step.',
    delivery:
      'Verify 150 frames, 288,000 original audio samples and three subtitles for an unedited chart. Leave it unsigned until you have checked playback.',
  };
  return `<p class="practice-tip"><strong>Practice</strong> · ${h(hints[here])}</p>`;
}
export function episode(panel) {
  const e = state.ep,
    p = state.desk.projects.find((q) => q.id === e.project);
  const sections = {
    media: 'Source',
    picture: 'Picture',
    english: 'English',
    voice: 'Voice',
    delivery: 'Delivery',
  };
  const here = sections[panel] ? panel : lead(e);
  state.panel = here;
  const tabs = Object.entries(sections)
    .map(([id, label]) => `<a href="${next(e, id)}" ${here === id ? 'aria-current="page"' : ''}>${label}</a>`)
    .join('');
  return (
    crumbs([['Projects', '#home'], [p.name, '#project/' + p.id], [e.language]]) +
    pageHead(e.name, '', button(modes[e.draft.mode] + ' ▾', 'mode') + button('History', 'history')) +
    `<div class="tabs" role="navigation" aria-label="Episode steps">${tabs}</div>${practiceTip(e, here)}${automation(e)}${['english', 'voice'].includes(here) ? '<div id="transfer" role="status"></div>' : ''}<div id="busy">${jobBox(e.jobs[0])}</div>` +
    { media: source, picture: picture, english, voice, delivery: delivery }[here](e)
  );
}
function choose() {
  return `<div class="drop" id="drop"><h3>Add source media</h3><p>${state.desk.features.dvd ? 'Drop a movie or DVD image here, or choose a local file.' : 'Drop a prepared movie here. This installation lacks DVD navigation.'}</p>
 <input type="file" id="pick" hidden accept=".mkv,.mp4,.mov,.iso,.ts,.avi,.m2ts,.mpeg,.mpg,.m4v,.webm">
 <div class="actions" style="justify-content:center">${button('Choose file', 'pick', '', 'primary')}${button('Open inbox', 'inbox')}</div>
 </div><div id="transfer" role="status"></div>`;
}
function selection(e, a, meta) {
  const d = e.draft;
  return form(
    'selection',
    `<div class="grid keep">${a.name.toLowerCase().endsWith('.iso') ? input('DVD title', 'title', d.title, 'type="number" min="1" max="99" required') + input('Angle', 'angle', d.angle, 'type="number" min="1" max="9" required') : ''}</div>` +
      (meta
        ? select(
            'Soundtrack',
            'audio',
            Object.fromEntries(
              meta.tracks.map((t) => [
                t.track,
                'Track ' + (t.track + 1) + ' · ' + t.language + ' · ' + t.channels + ' ch',
              ]),
            ),
            d.audio,
          )
        : input('Audio track', 'track', d.audio + 1, 'type="number" min="1" max="64" required')) +
      `<small>Listen before confirming. A disc title number may differ from the episode number.</small><div class="actions">${submit('Analyze source')}</div>`,
  );
}
function source(e) {
  const a = e.assets.find((x) => x.id === e.draft.source),
    r = e.results.probe,
    c = e.results.conform;
  if (!a)
    return `<section class="cols"><div class="panel stack"><h2>Choose the original</h2>${choose()}</div><aside class="panel stack"><h3>Keep a safe original</h3><p>An upload creates a private working copy. For long episodes and discs, choose the inbox to read an existing file in place.</p><p>Use an authorized, unencrypted source with its original sound.</p>${availability()}</aside></section>`;
  const left = `<div class="panel stack"><div class="split"><h2>${h(a.name)}</h2>${chip(bytes(a.size), 'neutral')}</div>
 ${
   r
     ? `<video controls preload="metadata" src="${file('probe', 'sample.mp4')}" aria-label="Selected program and audio sample"></video>
 ${facts({ Video: r.size.join(' × '), Display: r.aspect.join('∶'), 'Frame rate': (r.fps[1] === 1 ? r.fps[0] : r.fps.join('/')) + ' fps', Duration: clock(r.duration), 'Field flags': r.field, Audio: r.audioCodec + ' · ' + r.channels + ' ch', 'First picture': r.start + ' s', 'First sound': r.audioStart + ' s', 'Estimated space': bytes(r.referenceBytes) })}`
     : ''
 }
 ${r ? `<details><summary>Streams and color</summary>${facts({ 'Pixel shape': r.sar.join('∶'), 'Source matrix': r.color.color_space, 'Color range': r.color.color_range, 'Track label': r.tracks[r.selected].language, 'Embedded subtitles': r.subs.map((s) => s.codec + ' · ' + s.language).join(', ') || 'None detected' })}<small>Unknown matrix uses BT.601 at SD and BT.709 at HD in the conventional SDR treatment. Verify colors in context.</small></details>` : ''}
 <details><summary>Source identity</summary><code>SHA-256 ${h(a.sha)}</code><p>${a.inbox ? 'Read-only inbox' : 'Private upload'}</p></details>
 <details><summary>Replace source for a new revision</summary><p>Save any drafts first. Earlier verified versions stay in History.</p>${choose()}</details></div>`;
  return `<div class="cols">${left}<div class="stack">${r ? `<details><summary>Change program or audio</summary>${selection(e, a, r)}</details>` : `<div class="panel stack"><h2>Analyze the program</h2>${selection(e, a, r)}</div>`}
 ${c ? `<section class="panel stack"><h2>Reference verified</h2>${clockMore(c)}${facts({ Pictures: c.clock.frames, 'Audio samples': c.clock.audioSamples, 'End difference': c.clock.audioDifferenceMs + ' ms' })}<div class="actions">${link('Continue to picture', next(e, 'picture'), 'primary')}${link('Clock record', file('conform', 'clock.json'), '', true)}</div></section>` : ''}
 ${
   r && !c
     ? `<section class="panel stack"><h2>Confirm the source</h2><p>Check the scene, spoken language and field motion before proceeding.</p>
 ${form(
   'confirm',
   sourceOptions(r) +
     check('Allow a measured audio tail adjustment of up to 500 ms.', 'tail') +
     check('I checked the program, performance and picture timing.', 'confirmed', false, true) +
     submit('Build lossless reference'),
 )}</section>`
     : ''
 }</div></div>`;
}
