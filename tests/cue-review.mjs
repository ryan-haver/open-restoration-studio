import assert from 'node:assert/strict';
import fs from 'node:fs';
import { adjacentBoundary, at, feedback, normalize, reviewIndex } from '../desk/web/cue-review.js';

const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
for (const { clock, rows, checks, required } of cases) {
  const episode = {
    results: {
      conform: {
        clock: {
          ...clock,
          frames: 10000,
          end: clock.lead + Math.round((10000000 * clock.fps[1]) / clock.fps[0]),
        },
      },
    },
  };
  assert.equal(adjacentBoundary(episode, clock.lead, -1), clock.lead);
  assert.equal(adjacentBoundary(episode, at(episode, 10000), 1), at(episode, 10000));
  for (let i = 0; i < 10000; i++) {
    const a = at(episode, i),
      b = at(episode, i + 1);
    assert.equal(adjacentBoundary(episode, a, 1), b);
    assert.equal(adjacentBoundary(episode, b, -1), a);
    assert.equal(adjacentBoundary(episode, b - 1, 1), b);
    assert.equal(adjacentBoundary(episode, a + 1, -1), a);
  }
  const { entries, counts } = reviewIndex(rows, clock, checks);
  const warnings = new Map(checks.map((x) => [x.id, x.warnings]));
  for (const [i, entry] of entries.entries()) {
    const notes = warnings.get(rows[i].id) || [];
    const match = (pattern) => notes.some((s) => pattern.test(s));
    assert.deepEqual(
      entry.groups,
      {
        all: true,
        required: required[i],
        flagged: notes.length > 0,
        timing: match(/duration|frame/),
        reading: match(/characters|breaks/),
        speakers: match(/dubbing/),
        signs: match(/placement/),
      },
      JSON.stringify({ fps: clock.fps, row: rows[i], notes }),
    );
  }
  assert.equal(counts.required, required.filter(Boolean).length);
  assert.equal(counts.flagged, checks.length);
}

const clock = { lead: 200, end: 4000, fps: [25, 1] };
const cue = (id, start, end) => ({
  id,
  in: start,
  out: end,
  kind: 'dialogue',
  speaker: '師父',
  source: '聲音',
  en: 'A'.repeat(16) + '🐉',
});
const rows = [cue('a', 200, 1200), cue('b', 1280, 2280), cue('c', 2360, 3360)];
const assess = (start, end) => feedback(cue('b', start, end), rows, clock);
assert.deepEqual(assess(1280, 2280).notes, []);
assert.equal(assess(1280, 2280).count, 17);
assert.equal(assess(1279, 2281).notes.length, 2);
assert.match(assess(1199, 2280).error, /cue 1/);
assert.match(assess(1280, 2361).error, /cue 3/);
assert(assess(199, 200).error);
assert(assess(3600, 4001).error);
assert(assess(1300, 1300).error);
assert(assess(1300.5, 1500).error);
assert(!assess(3440, 4000).error);
assert(feedback(cue('', 1300, 1600), rows, clock).error);
assert.equal(normalize('  ＬiNe\nTwo  '), 'line two');
const full = Array.from({ length: 6000 }, (_, i) => cue(String(i), 1200 * i, 1200 * i + 1000));
const { entries, counts } = reviewIndex(full, clock, []);
assert.equal(counts.all, 6000);
assert.equal(counts.required, 0);
assert(entries[5999].text.includes('師父') && entries[5999].text.includes('聲音'));
console.log(
  'Subtitle rules match server for',
  cases.length,
  'clocks. Neighbor checks, Unicode and 6,000 cues passed.',
);
