/** In-memory series fixture. No server, browser, user project or filesystem output. */
import assert from 'node:assert/strict';
import './polygon-input.mjs';
import { previewRange } from '../desk/web/picture.js';
const palClock = {aspect:[4,3],fps:[25,1],frames:1500};
assert.deepEqual(previewRange(palClock,[720,576],'archive',0,5), {width:720,height:576,n:125});
assert.deepEqual(previewRange(palClock,[720,576],'scale',0,5), {width:768,height:576,n:125});
assert.deepEqual(previewRange({...palClock,aspect:[721,576],fps:[49,2]},[720,576],'scale',0,5),
  {width:720,height:576,n:122});
import './ranked-warnings.mjs';
import './language-context.mjs';
import './conversion-options.mjs';
import './timing-preview.mjs';
import { libraryChanged, projectCounts, projection, series, remaining } from '../desk/web/series.js';
import { api, state } from '../desk/web/ui.js';

// Lost write confirmations must not be accepted or replayed.
const originalFetch = globalThis.fetch;
try {
  for (const payload of ['{', '{}', 'null']) {
    let submissions = 0;
    globalThis.fetch = async () => {
      submissions++;
      return new Response(payload);
    };
    await assert.rejects(api('projects', { name: 'Test' }), /Could not confirm/);
    assert.equal(submissions, 1);
  }
} finally {
  globalThis.fetch = originalFetch;
}

const episodes = Array.from({ length: 78 }, (_, i) => ({
  id: String(78 - i),
  rev: 4,
  project: 'a',
  name: 'Episode ' + (78 - i),
  mode: 'manual',
  goal: 'english',
  source: true,
  versions: { probe: 'probe' },
  signatures: {},
}));
const selected = (n) => episodes.find((x) => x.id === String(n));
Object.assign(selected(1), {
  versions: { probe: 'probe', conform: 'conform', sample: 'sample', render: 'render' },
  shotProgress: { checked: 2, repair: 1 },
});
Object.assign(selected(4), {
  signatures: { picture: {}, language: {}, release: { when: '2026-01-01T00:00:00Z' } },
  versions: { master: 'approved1', render: 'picture', conform: 'conform' },
});
selected(5).source = false;
selected(5).versions = {};
selected(6).mode = 'automated';
selected(6).route = { panel: 'media', blocked: 1, state: 'stopped', detail: 'Source changed' };
selected(8).name = 'Episode 8 <angle>';
Object.assign(selected(10), {
  signatures: { sample: {} },
  versions: { conform: 'source', sample: 'sample' },
});
const board = {
  episodes: [...episodes, { ...selected(1), id: 'external', project: 'b', name: 'Other series' }],
  jobs: [
    { episode: '2', kind: 'probe', rev: 4, state: 'running' },
    { episode: '2', kind: 'probe', rev: 4, state: 'failed' },
    { episode: '3', kind: 'probe', rev: 4, state: 'interrupted' },
    { episode: '7', kind: 'probe', rev: 2, state: 'failed' },
  ],
};
const library = { ...board, projects: [{ id: 'a' }, { id: 'b' }, { id: 'empty' }] };
const changed = structuredClone(library);
changed.jobs[0].progress = 59;
assert.equal(libraryChanged(library, changed), false);
changed.jobs[0].state = 'failed';
assert.equal(libraryChanged(library, changed), true);
changed.jobs[0].state = 'running';
const approved = changed.episodes.find(e => e.id === '4');
const release = approved.signatures.release;
delete approved.signatures.release;
assert.equal(libraryChanged(library, changed), true);
approved.signatures.release = release;
assert.equal(libraryChanged(library, changed), false);
delete changed.episodes.find(e => e.id === '4').versions.master;
assert.equal(libraryChanged(library, changed), true);
const totals = projectCounts(library);
for (const id of totals.keys()) assert.deepEqual(totals.get(id), projection(board, id).counts);
assert.equal(totals.get('empty').all, 0);
const find = (group = 'all', term = '', order = 'title') => projection(board, 'a', { group, term, order });
assert.deepEqual(find().counts, { all: 78, attention: 3, working: 1, todo: 2, approved: 1, review: 71 });
assert.deepEqual(
  find('attention').rows.map((r) => r.e.id),
  ['1', '3', '6'],
);
assert.equal(find('todo').rows[1].badge, 'Render picture');
assert.equal(find('working').rows[0].e.id, '2');
assert.equal(find('approved').rows[0].e.id, '4');
assert.equal(find('all', ' ePIsODe ５３ ').rows[0].e.id, '53');
assert.equal(find('review', 'Episode 7').rows[0].e.id, '7');
assert.equal(find('approved', 'Other series').rows.length, 0);
assert.deepEqual(
  find()
    .rows.slice(8, 11)
    .map((r) => r.e.name),
  ['Episode 9', 'Episode 10', 'Episode 11'],
);
assert.equal(projection(board, 'a').rows[0].e.id, '78');
assert.equal(projection(board, 'b').counts.all, 1);
state.desk = board;
assert.match(series('a'), /Episode 8 &lt;angle&gt;/);
assert.doesNotMatch(series('a'), /Other series/);
assert.doesNotMatch(series('b'), /findEpisodes/);
assert.equal(episodes[0].id, '78');
console.log('Passed 78-episode project isolation, status, natural order, search, held and resumed jobs.');

const activeJob = { state: 'running', started: '2026-01-01T00:00:00Z', progress: 25 };
const stamp = '2026-01-01T00:02:00Z';
assert.equal(remaining(activeJob, stamp), 'about 6 min left');
for (const bad of [
  { state: 'queued' },
  { progress: null },
  { progress: 1 },
  { progress: 100 },
  { started: null },
])
  assert.equal(remaining({ ...activeJob, ...bad }, stamp), '');
assert.equal(remaining(activeJob, activeJob.started), '');
assert.match(series('a'), /1 of 78 approved/);
assert.match(series('a'), /Awaiting review · 71/);

import { titleList } from '../desk/web/flow.js';
assert.deepEqual(titleList('1-3, 5, 98 - 99'), [1, 2, 3, 5, 98, 99]);
assert.equal(titleList(' '), null);
for (const bad of ['1,2,2', '0', '4-1', '100', '1,', '1-41', '1, 2-3, 03'])
  assert.throws(() => titleList(bad));

import { sessions } from '../desk/web/sessions.js';
import './session-pickups.mjs';
import { cropAt } from '../desk/web/detail.js';
const castFixture = {
  draft: {
    cast: { Hero: { kind: 'actor' }, Scout: { kind: 'stock' } },
    selected: { a: { job: 'pick' } },
    cues: ['Hero', 'Scout', 'Hero', 'Scout', '', 'Hero'].map((speaker, i) => ({
      speaker,
      id: 'abcdef'[i],
      kind: i === 5 ? 'sign' : 'dialogue',
    })),
  },
  takes: [
    { current: true, cue: 'c' },
    { current: false, cue: 'b' },
    { current: true, cue: 'a' },
  ],
};
assert.deepEqual(
  sessions(castFixture).map((g) => [
    g.speaker,
    g.member?.kind,
    g.lines.map((x) => x.number),
    g.selected,
    g.ready,
  ]),
  [
    ['Hero', 'actor', [1, 3], 1, 1],
    ['Scout', 'stock', [2, 4], 0, 0],
    ['', undefined, [5], 0, 0],
  ],
);
for (const aspect of [
  [4, 3],
  [16, 9],
])
  for (const zoom of [4, 8, 16])
    for (const xy of [0, 0.5, 1]) {
      const crop = cropAt(xy, xy, zoom, aspect);
      assert(crop.left >= 0 && crop.top >= 0 && crop.top + crop.height <= 1 && crop.left + crop.width <= 1);
      assert(Math.abs(crop.width * aspect[0] - crop.height * aspect[1]) < 1e-8);
    }

import { retryCandidates } from '../desk/web/pages.js';
assert.deepEqual(
  retryCandidates(board).map((x) => x.e.id),
  ['3'],
);
assert.equal(retryCandidates({ ...board, jobs: [{ episode: '3', state: 'done' }, ...board.jobs] }).length, 0);
assert.equal(
  retryCandidates({ ...board, jobs: [...board.jobs, { episode: '3', state: 'queued' }] }).length,
  0,
);
