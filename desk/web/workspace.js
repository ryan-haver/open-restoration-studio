import { openDialog, closeDialog, h, link, chip, next, state, button, modes, active, bytes } from './ui.js';
import { lead, stepName } from './flow.js';
import { projectCounts } from './series.js';

const glyphs = {
  folder: 'M3 6V4h7l2 3h9v12H3z M3 10h18',
  wave: 'M2 12h5l3-9 4 18 3-9h5',
  film: 'M3 4h18v16H3zM7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4',
  tune: 'M4 6h4m4 0h8M4 12h10m4 0h2M4 18h3m4 0h9M8 4v4h4V4zM14 10v4h4v-4zM7 16v4h4v-4z',
  done: 'M20 12a8 8 0 1 1-4-7M9 11l3 3 9-10',
  sound: 'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 11a7 7 0 0 0 14 0M12 18v4M9 22h6',
  text: 'M3 5h18v14H3zM6 12h5m2 0h5M6 15h12',
  upload: 'M3 15v5h18v-5M12 3v12M6 9l6-6 6 6',
};
export function icon(id) {
  return `<svg class="glyph" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="${glyphs[id]}"/></svg>`;
}
const start = () => button('＋ New project', 'new', '', 'primary');
const practice = () => button('Try a sample', 'practiceInfo', '', 'trial');
let query = '';
const recentKey = 'studio.last-episode';
export function remember(id) {
  try { sessionStorage.setItem(recentKey, id); } catch { /* In-memory desk still works. */ }
}
function recent(board) {
  let id;
  try { id = sessionStorage.getItem(recentKey); } catch { return ''; }
  const e = board.episodes.find(item => item.id === id);
  if (!e) return '';
  const name = board.projects.find(item => item.id === e.project)?.name;
  return `<a class="resume" href="${h(next(e, lead(e)))}"><span class="tile">${icon('film')}</span>
    <span><small>Last opened · ${h(name)}</small><strong>${h(e.name)}</strong></span>
    <span class="resume-action">Resume · ${h(stepName(e))} →</span></a>`;
}
function stats(b) {
  const n = b.jobs.filter(active).length;
  return `<div class="advanced-only metrics"><span>${b.projects.length} projects</span>
    <span>${b.episodes.length} episodes</span><span>${n} active jobs</span>
    <span id="libraryFree">${bytes(b.available)} free</span>${link('Inspect queue', '#activity', 'tight plain')}</div>`;
}
function welcome(b) {
  const steps = [
    ['film', 'Add your source', b.features.dvd ? 'Choose a movie or a DVD image. Keep your original intact.' : 'Choose a movie. Keep your original intact.'],
    ['tune', 'Restore and review', 'Compare a short sample, then check picture, subtitles and sound.'],
    ['done', 'Deliver a master', 'Verify playback and timing before approving the finished file.'],
  ];
  return `<section class="hero">
    <div class="illustration" role="img" aria-label="Illustration of a mountain temple across a lake at sunset"></div>
    <div class="welcome"><div class="kicker">Production workspace</div>
    <h1>Start your first restoration</h1>
    <p class="easy-only">Work one step at a time, from the original footage to a finished master. Try a six-second sample or bring your own media.</p>
    <p class="advanced-only">Set up an episode or a batch from the inbox. Choose Manual, AI-assisted or Automated processing per project.</p>
    <div class="actions">${start()}${practice()}</div></div></section>
    ${stats(b)}
    <div class="split welcome-title"><h2>How it works</h2>${button('Open guide', 'help', '', 'plain tight')}</div>
    <ol class="pathway">${steps.map(([symbol, title, text], i) =>
      `<li><div class="tile">${icon(symbol)}</div><div><small>Step 0${i+1}</small><h3>${title}</h3><p>${text}</p></div></li>`).join('')}</ol>`;
}
export function home() {
  const b = state.desk;
  if (!b.projects.length) return welcome(b);
  const totals = projectCounts(b);
  return `<div class="heading"><div><div class="kicker">Workspace</div><h1>Projects</h1></div>
    <div class="actions">${practice()}${start()}</div></div>
    ${stats(b)}${recent(b)}
    <div class="split library-bar"><h2>Project library</h2>
    <input type="search" id="findProjects" aria-label="Search projects by name or language" placeholder="Find a project or language" value="${h(query)}"></div>
    <div id="projectGrid" class="grid">${b.projects.map(p => {
      const counts = totals.get(p.id);
      const count = counts.all;
      return `<a class="card project-card" data-search="${h(p.name + ' ' + p.language)}" href="#project/${h(p.id)}">
        <div class="split"><span class="tile">${icon('folder')}</span>${chip(modes[p.mode], 'neutral')}</div>
        <div><h3>${h(p.name)}</h3><small>${h(p.language)} · ${count} ${count === 1 ? 'episode' : 'episodes'}</small></div>
        <div class="split"><small>${counts.approved} of ${count} approved</small>${counts.attention ? chip(counts.attention + (counts.attention === 1 ? ' needs attention' : ' need attention'), 'attention') : counts.review ? chip(counts.review + ' for review') : ''}</div>
        <progress aria-label="Approved episodes" max="${Math.max(1,count)}" value="${counts.approved}"></progress>
        <small class="advanced-only">${counts.working} processing or queued · ${counts.todo} other work</small>
      </a>`;
    }).join('')}</div><p id="searchResult" role="status"></p>`;
}
export function filterProjects() {
  const field = document.getElementById('findProjects');
  if (!field) return;
  query = field.value;
  const term = query.normalize('NFKC').trim().toLocaleLowerCase();
  let count = 0;
  for (const card of document.querySelectorAll('#projectGrid a')) {
    card.hidden = !card.dataset.search.normalize('NFKC').toLocaleLowerCase().includes(term);
    if (!card.hidden) count++;
  }
  document.getElementById('searchResult').textContent = term
    ? count ? count + (count === 1 ? ' project' : ' projects') : 'No matches. Clear the search to see all projects.'
    : '';
}
const guides = {
  media: 'Pick the original, check the audio track and motion, then build a reference.',
  picture: 'Preview a short sample first. Check distant faces and fine lines in motion before rendering.',
  english: 'Listen as you check each line. Review names, reading speed and timing at scene changes.',
  voice: 'Check permission for each voice. Listen to the dialogue against the picture before mixing.',
  delivery: 'Verify the exported file in two players before approving this version.',
};
export function stepBar(e, sections, here) {
  const summary = state.desk.episodes.find(row => row.id === e.id);
  const target = summary && lead(summary);
  const symbols = {media:'film', picture:'tune', english:'text', voice:'sound', delivery:'done'};
  const tabs = Object.entries(sections).map(([id, label]) =>
    `<a href="${next(e, id)}" ${here === id ? 'aria-current="page"' : ''}>${icon(symbols[id])}${label}</a>`).join('');
  const r = e.results.probe;
  const optional = (here === 'voice' && e.draft.goal !== 'dub') ||
    (here === 'english' && e.draft.goal === 'picture');
  const instruction = optional ? 'Optional for this delivery. Change the deliverable in Delivery to include this step.' : guides[here];
  const current = summary && target !== here && !summary.signatures.release && !e.jobs.some(active)
    ? link('Go to ' + sections[target], next(e, target), 'plain tight') : '';
  return `<nav class="tabs" aria-label="Episode steps">${tabs}</nav>
    <div class="easy-only focus-line"><p>${instruction}</p>${current}</div>
    <div class="advanced-only metrics"><span>Revision ${h(e.rev)}</span><span>${h(state.desk.goals[e.draft.goal])}</span>
    ${r ? `<span>${h(r.size.join(' × '))} · ${h(r.fps.join('/'))} fps · ${h(r.audioCodec)}</span>` : ''}
    <span>${e.draft.cues.length} cues</span>${current}</div>`;
}

export function quickSwitch() {
  const board = state.desk;
  const names = new Map(board.projects.map(p => [p.id, p.name]));
  const destinations = [
    ['Projects', 'Library', '#home'],
    ['Activity', 'Queue and backups', '#activity'],
    ...board.projects.map(p => [p.name, 'Project · ' + p.language, '#project/' + p.id]),
    ...board.episodes.map(e => [e.name, names.get(e.project) + ' · ' + stepName(e), next(e, lead(e))]),
  ];
  openDialog('Quick switch', `<div class="stack small">
    <input autofocus type="search" aria-label="Search workspace" id="jumpQuery" placeholder="Find a project, episode or task" autocomplete="off">
    <small id="jumpCount" role="status"></small><div id="jumpList"></div>
    <small>Use ↑ and ↓ to move, Enter to open and Escape to close.</small></div>`);
  const query = document.getElementById('jumpQuery');
  const list = document.getElementById('jumpList');
  function draw() {
    const words = query.value.normalize('NFKC').toLocaleLowerCase().trim().split(/\s+/);
    const matches = destinations.filter(([name, detail]) => {
      const text = (name + ' ' + detail).normalize('NFKC').toLocaleLowerCase();
      return words.every(word => text.includes(word));
    });
    document.getElementById('jumpCount').textContent = matches.length
      ? matches.length + (matches.length === 1 ? ' result' : ' results')
      : 'No matches. Try the episode title or project name.';
    list.innerHTML = matches.map(([title, detail, url]) =>
      `<a href="${h(url)}"><strong>${h(title)}</strong><small>${h(detail)}</small></a>`).join('');
  }
  query.oninput = draw;
  query.onkeydown = event => {
    if (event.isComposing) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      closeDialog(true);
    } else if (event.key === 'ArrowDown') {
      event.preventDefault();
      list.firstElementChild?.focus();
    } else if (event.key === 'Enter') {
      event.preventDefault();
      list.firstElementChild?.click();
    }
  };
  list.onkeydown = event => {
    if (!['ArrowUp', 'ArrowDown'].includes(event.key)) return;
    event.preventDefault();
    const anchor = event.target.closest('a');
    if (event.key === 'ArrowUp') (anchor.previousElementSibling || query).focus();
    else anchor.nextElementSibling?.focus();
  };
  // Use ordinary hash navigation so the existing draft, upload and recording guards apply.
  list.onclick = event => {
    const anchor = event.target.closest('a');
    if (anchor && !event.ctrlKey && !event.metaKey && !event.shiftKey) closeDialog(true);
  };
  draw();
}
