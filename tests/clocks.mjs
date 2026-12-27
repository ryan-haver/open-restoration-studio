import fs from 'node:fs';
import assert from 'node:assert/strict';
import path from 'node:path';
import { frameOf, timeOf, firstAt, cueAt, cueFrame, presentedFrame } from '../web/player.js';
import { identity } from '../web/review.js';

import { containingFrame } from '../desk/web/cue-review.js';

const report = { rates: [], pilot: [] };
for (const fps of [
  [25, 1],
  [24, 1],
  [24000, 1001],
  [30000, 1001],
  [30, 1],
  [50, 1],
]) {
  const i = { start: 0, stop: 10000, pts: 0, fps };
  const sample = { fps, n: 10000, wrong: 0, first: null };
  const episode = { results: { conform: { clock: { fps, lead: 117, frames: sample.n } } } };
  assert.equal(containingFrame(episode, 0), 0);
  assert.equal(containingFrame(episode, 100000), sample.n - 1);
  for (let f = 0; f < sample.n; f++) {
    const ms = timeOf(i, f),
      back = frameOf(i, ms);
    for (const part of [0, 0.1, 0.9]) {
      assert.equal(containingFrame(episode, 0.117 + (f + part) * fps[1] / fps[0]), f);
    }
    assert.equal(presentedFrame(i, (f * 1000 * fps[1]) / fps[0] + 0.01), f);
    if (back !== f) {
      sample.wrong++;
      sample.first ??= { f, ms, back };
    }
  }
  report.rates.push(sample);
}
if (process.env.STUDIO_TEST_CATALOG)
  for (const i of JSON.parse(fs.readFileSync(process.env.STUDIO_TEST_CATALOG, 'utf8')).catalog.items) {
    const row = {
      key: i.key,
      frames: 0,
      roundtripErrors: 0,
      cues: i.rows.length,
      startMismatch: 0,
      clearMismatch: 0,
    };
    for (let f = i.start; f < i.stop; f++) {
      row.frames++;
      if (frameOf(i, timeOf(i, f)) !== f) row.roundtripErrors++;
    }
    for (const q of i.rows) {
      const a = cueFrame(i, q),
        b = firstAt(i, q.out);
      if (timeOf(i, a) !== q.in || i.rows[cueAt(i.rows, timeOf(i, a))]?.id !== q.id) row.startMismatch++;
      if (timeOf(i, b) !== q.out || (b < i.stop && i.rows[cueAt(i.rows, timeOf(i, b))]?.id === q.id))
        row.clearMismatch++;
    }
    report.pilot.push(row);
  }
const i = { start: 0, stop: 100, pts: 0, fps: [25, 1] },
  q = { in: 1010, out: 1990, id: 'check' };
const userIn = cueFrame(i, q),
  userOut = firstAt(i, q.out);
report.arbitrary = {
  source: [q.in, q.out],
  dialog: [userIn, userOut],
  frameTimes: [timeOf(i, userIn), timeOf(i, userOut)],
  activeOnSeek: cueAt([q], timeOf(i, userIn)) === 0,
};
const a = {
  key: 'E001',
  frame: 200,
  kind: 'audio',
  cue: 'C01',
  author: 'Test',
  variant: 'b',
  text: 'Too quiet',
  mix: 'Mix 1',
};
report.twoMixNotesShareIdentity = identity(a) === identity({ ...a, mix: 'Mix 2' });
console.log('Clocks tested', report.rates.length, 'Pilot timelines tested', report.pilot.length);
fs.writeFileSync(
  path.join(process.env.STUDIO_QA_OUT, 'clock-results.json'),
  JSON.stringify(report, null, 2),
  { flag: 'wx' },
);

assert(report.rates.every((r) => !r.wrong));
assert(report.pilot.every((r) => !(r.roundtripErrors || r.startMismatch || r.clearMismatch)));
assert(!report.twoMixNotesShareIdentity);
assert(report.arbitrary.activeOnSeek);
assert.deepEqual(report.arbitrary.dialog, [26, 50]);
assert.equal(cueFrame(i, { in: 1010, out: 1020 }), null);
const lead = { ...i, start: 21, stop: 121, pts: 30 },
  rows = [
    { in: 30, out: 70 },
    { in: 70, out: 120 },
    { in: 3990, out: 4030 },
  ];
for (const [idx, n] of [21, 22, 120].entries()) {
  assert.equal(cueFrame(lead, rows[idx]), n);
  assert.equal(cueAt(rows, timeOf(lead, n)), idx);
  assert.notEqual(cueAt(rows, rows[idx].out), idx);
}
assert.equal(firstAt(lead, 4030), 121);
