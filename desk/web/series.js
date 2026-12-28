import { $, h, button, input, select, chip, state, active, modes, stages, next } from './ui.js';
import { lead, stepName } from './flow.js';
import { statusText } from './guide.js';

const filters = new Map();
const choices = {
  all: 'All episodes',
  review: 'Needs review',
  attention: 'Needs attention',
  working: 'Processing or queued',
  todo: 'Other work',
  approved: 'Approved',
};
const sort = { recent: 'Recently added', title: 'Episode name' };
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
const defaults = () => ({ term: '', group: 'all', order: 'recent' });
const normalized = (s) => s.trim().normalize('NFKC').toLocaleLowerCase();

function progress(e, job) {
  if (job && active(job)) {
    const label = { queued: 'Queued', running: 'Processing', stopping: 'Stopping' }[job.state];
    return ['working', label, stages[job.kind]];
  }
  if (job?.rev === e.rev && ['failed', 'interrupted'].includes(job.state))
    return ['attention', 'Check job', stages[job.kind] + ' · open Activity'];
  const label = stepName(e);
  if (e.signatures.release) return ['approved', label, 'Approved'];
  if (e.shotProgress?.repair || e.route?.blocked)
    return ['attention', label, e.shotProgress?.repair ? label : e.route.detail];
  const step = lead(e);
  const ready = {
    media: e.versions.probe && !e.confirmed,
    picture: e.versions.render || (e.versions.sample && !e.signatures.sample),
    english: e.versions.language || e.versions.translation || e.versions.transcript,
    voice: e.versions.mix || e.versions.take,
    delivery: e.versions.master,
  }[step];
  return [ready ? 'review' : 'todo', label, e.route?.detail || label];
}

const emptyCounts = () => Object.fromEntries(Object.keys(choices).map((x) => [x, 0]));

// Progress percentages change frequently. Only changes affecting library
// cards should replace the search field or a focused project link.
export function libraryChanged(before, after) {
  return before.projects.length !== after.projects.length ||
    before.episodes.length !== after.episodes.length ||
    before.jobs.length !== after.jobs.length ||
    before.projects.some((p, i) => p.id !== after.projects[i].id) ||
    before.episodes.some((e, i) => {
      const next = after.episodes[i];
      return e.id !== next.id || e.rev !== next.rev || e.route?.state !== next.route?.state ||
        e.route?.blocked !== next.route?.blocked || e.route?.panel !== next.route?.panel ||
        e.route?.detail !== next.route?.detail || e.versions.master !== next.versions.master ||
        Boolean(e.signatures.release) !== Boolean(next.signatures.release);
    }) ||
    before.jobs.some((j, i) => j.id !== after.jobs[i].id || j.state !== after.jobs[i].state);
}

function latestJobs(board) {
  const jobs = new Map();
  // The board is ordered by newest job and includes all active jobs.
  for (const job of board.jobs) if (!jobs.has(job.episode) || active(job)) jobs.set(job.episode, job);
  return jobs;
}

// Build the library totals in one pass without creating row models for every card.
export function projectCounts(board) {
  const jobs = latestJobs(board);
  const projects = new Map(board.projects.map(({ id }) => [id, emptyCounts()]));
  for (const e of board.episodes) {
    const counts = projects.get(e.project);
    if (!counts) continue;
    const [group] = progress(e, jobs.get(e.id));
    counts.all++;
    counts[group]++;
  }
  return projects;
}

export function projectSubtitle(project, count) {
  return project.language + ' · ' + count + (count === 1 ? ' episode' : ' episodes');
}

export function projection(board, project, filter = defaults()) {
  const jobs = latestJobs(board);
  const counts = emptyCounts();
  const term = normalized(filter.term);
  const rows = [];
  for (const e of board.episodes) {
    if (e.project !== project) continue;
    const [group, badge, detail] = progress(e, jobs.get(e.id));
    counts.all++;
    counts[group]++;
    if (filter.group !== 'all' && filter.group !== group) continue;
    if (term && !normalized(e.name).includes(term)) continue;
    rows.push({ e, group, badge, detail });
  }
  if (filter.order === 'title') rows.sort((a, b) => collator.compare(a.e.name, b.e.name));
  return { counts, rows };
}

function cards({ rows, counts }) {
  if (!counts.all) return '<p>Add an episode or a short test scene.</p>';
  if (!rows.length) return '<p>No episodes match. Clear filters to see the project.</p>';
  return rows
    .map(({ e, group, badge, detail }) => {
      const style = group === 'attention' ? 'attention' : group === 'approved' ? '' : 'neutral';
      const url = next(e, lead(e));
      const caption =
        modes[e.mode] + ' · ' + (group === 'working' ? badge + ' · ' : '') + detail + statusText(e);
      return `<a data-episode="${h(e.id)}" class="card" href="${h(url)}"><div class="body"><h2>${h(e.name)}</h2>
      <small>${h(caption)}</small></div>${chip(badge, style)}<span class="arrow" aria-hidden="true">›</span></a>`;
    })
    .join('');
}

// Only the current stage reports measurable progress. A release date also
// depends on reviews, queued work, and stages with no progress signal.
export function remaining(job, now) {
  const elapsed = (Date.parse(now) - Date.parse(job?.started)) / 1000;
  const pct = job?.progress;
  if (
    job?.state !== 'running' ||
    !Number.isFinite(elapsed) ||
    elapsed < 15 ||
    !Number.isFinite(pct) ||
    pct < 5 ||
    pct >= 100
  )
    return '';
  const minutes = Math.ceil((elapsed * (100 - pct)) / pct / 60);
  return minutes < 60 ? 'about ' + minutes + ' min left' : 'about ' + Math.ceil(minutes / 6) / 10 + ' h left';
}

function dashboard(data, id) {
  const c = data.counts;
  const board = state.desk;
  const job = board.jobs.find((j) => j.state === 'running');
  const current = job && board.episodes.find((x) => x.id === job.episode && x.project === id);
  const eta = remaining(job, board.serverTime);
  const status = current
    ? [
        current.name,
        stages[job.kind],
        Number.isFinite(job.progress) ? Math.floor(job.progress) + '%' : '',
        eta,
      ]
        .filter(Boolean)
        .join(' · ')
    : '';
  const counts = [
    ['attention', 'Need attention'],
    ['review', 'Awaiting review'],
    ['working', 'In queue or running'],
  ];
  return `<div class="split"><strong>${c.approved} of ${c.all} approved</strong>
    ${board.paused ? '<a href="#activity">Queue paused</a>' : ''}</div>
    <progress aria-label="Episodes approved" value="${c.approved}" max="${c.all}"></progress>
    <div class="actions">${counts.map(([group, label]) => button(label + ' · ' + c[group], 'showGroup', group, 'tight')).join('')}</div>
    ${status ? `<a href="#activity" class="muted">${h(status)} · Current stage</a>` : ''}`;
}
function summary({ counts: c, rows }) {
  return `Showing ${rows.length} of ${c.all}`;
}

export function series(id) {
  const filter = filters.get(id) || defaults();
  const data = projection(state.desk, id, filter);
  return `<section id="series" class="stack" data-project="${h(id)}" aria-label="Episodes">
    ${
      data.counts.all < 2
        ? ''
        : `<div class="panel slim stack small" id="projectProgress">${dashboard(data, id)}</div><div id="findEpisodes" role="search" aria-label="Filter this project">
      ${input('Find episode', 'term', filter.term, 'type="search" maxlength="120" autocomplete="off" placeholder="Name or number"')}
      ${select('Status', 'group', choices, filter.group)}
      ${select('Order', 'order', sort, filter.order)}
      ${button('Clear filters', 'clearEpisodes', '', 'tight')}
    </div><small id="seriesCount" role="status">${summary(data)}</small>`
    }
    <div id="episodeCards" class="stack">${cards(data)}</div>
  </section>`;
}

export function refreshSeries() {
  const root = $('#series');
  if (!root) return;
  const id = root.dataset.project;
  const data = projection(state.desk, id, filters.get(id));
  const list = $('#episodeCards');
  const subtitle = $('#main .heading p');
  const project = state.desk.projects.find(item => item.id === id);
  if (subtitle && project) {
    const text = projectSubtitle(project, data.counts.all);
    if (subtitle.textContent !== text) subtitle.textContent = text;
  }
  if (!!$('#findEpisodes') !== (data.counts.all > 1)) {
    root.outerHTML = series(id);
    return;
  }
  const panel = $('#projectProgress');
  if (panel) {
    const html = dashboard(data, id);
    if (html !== panel.lastHTML) {
      const group = panel.contains(document.activeElement) ? document.activeElement.dataset.id : null;
      panel.innerHTML = html;
      panel.lastHTML = html;
      if (group) panel.querySelector('[data-id="' + group + '"]')?.focus({ preventScroll: true });
    }
  }
  const count = $('#seriesCount');
  if (count && count.textContent !== summary(data)) count.textContent = summary(data);
  const html = cards(data);
  if (html === list.lastHTML) return;
  const prior = document.activeElement?.dataset.episode;
  list.innerHTML = html;
  list.lastHTML = html;
  if (prior) {
    const replacement = [...list.children].find((row) => row.dataset.episode === prior);
    (replacement || $('#findEpisodes input') || $('#main')).focus({ preventScroll: true });
  }
}

export function initSeries({ handlers }) {
  const update = () => {
    const root = $('#series');
    if (!root) return;
    const fields = $('#findEpisodes');
    filters.set(
      root.dataset.project,
      Object.fromEntries([...fields.querySelectorAll('[name]')].map((x) => [x.name, x.value])),
    );
    refreshSeries();
  };
  document.addEventListener('input', (ev) => {
    if (ev.target.closest('#findEpisodes')) update();
  });
  handlers.showGroup = (id) => {
    const fields = $('#findEpisodes');
    fields.querySelector('[name=term]').value = '';
    fields.querySelector('[name=group]').value = id;
    update();
    fields.querySelector('[name=group]').focus();
  };
  handlers.clearEpisodes = () => {
    const fields = $('#findEpisodes');
    for (const [name, value] of Object.entries(defaults()))
      fields.querySelector(`[name=${name}]`).value = value;
    update();
    fields.querySelector('input').focus();
  };
}
