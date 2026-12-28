import './editing.mjs';
import './parallel.mjs';
import fs from 'node:fs';
import assert from 'node:assert/strict';
import path from 'node:path';
import { frameOf, timeOf, firstAt, cueAt, cueFrame, presentedFrame } from '../web/player.js';
import { identity } from '../web/review.js';

import { containingFrame } from '../desk/web/cue-review.js';

import { retime, captions } from '../desk/web/timing.js';
{
  const rows = Array.from({ length: 6000 }, (_, i) => ({
    in: 400 + i * 1000, out: 800 + i * 1000, en: 'A & <B>\n猫', source: '字', kind: i ? 'dialogue' : 'sign',
  }));
  const e = { draft: { cues: rows, ranges: [{ first: 24 }] },
    results: { conform: { clock: { frames: 160000, lead: 400, end: 6400400, fps: [25, 1] } } } };
  const p = { first: 1, last: 6000, shift: 80, scale: 100, snap: 0 };
  assert.equal(retime(e, p).changes.length, 6000);
  assert.equal(retime(e, { ...p, shift: 0, last: 2, snap: 40 }).cues[1].in, 1360);
  assert.equal(retime(e, { ...p, last: 1, scale: 110 }).cues[0].out, 920);
  assert.equal(rows[0].out, 800);
  assert.throws(() => retime(e, { ...p, shift: -1 }));
  assert.throws(() => retime(e, { ...p, last: 2, shift: 700 }));
  assert.match(captions(rows, 'vtt', 'en', true), /^WEBVTT\n\n00:00:00.400 --> 00:00:00.800\nA &amp; &lt;B&gt;\n猫\n$/);
  assert.match(captions(rows, 'ttml', 'en', true), /A &amp; &lt;B&gt;<br\/>猫/);
  assert.match(captions(rows, 'ttml', 'source', true), />字<\/p>/);
}

import { tile, analyze } from '../desk/web/monitor.js';
assert.deepEqual(tile(true, 1920,1440,1,0,0).treatment,[0,720,960,720]);
assert.deepEqual(tile(false, 1920,720,2,100,0).treatment,[1440,0,480,360]);
for (const mode of ['histogram','parade','vector','luma']) {
  const a = analyze([0,0,0,255,255,255,255,255],2,mode);
  assert.equal(a.low,0);
  assert.equal(a.high,255);
  assert.equal(a.bins.reduce((m,v) => m+v), mode === 'parade' ? 6 : 2);
}
import { edl, timeline, timecode } from '../desk/web/cutlist.js';
assert.equal(timecode(1799,[30000,1001]),'00:00:59;29');
assert.equal(timecode(1800,[30000,1001]),'00:01:00;02');
assert.equal(timecode(17982,[30000,1001]),'00:10:00;00');
assert.equal(timecode(107892,[30000,1001]),'01:00:00;00');
assert.throws(()=>timecode(10,[50,1]));
const cuts = {draft:{ranges:[{first:0,end:50},{first:50,end:75}]},
              results:{conform:{clock:{fps:[25,1],frames:75,lead:0}}}};
assert.match(edl(cuts),/00:00:02:00 00:00:03:00/);
assert.equal(JSON.parse(timeline(cuts)).tracks.children[0].children[1].source_range.duration.value,25);
const fractional = {draft:{ranges:[{first:0,end:1800},{first:1800,end:17982}]},
  results:{conform:{clock:{fps:[30000,1001],frames:17982,lead:0}}}};
assert.match(edl(fractional),/FCM: DROP FRAME/);
assert.match(edl(fractional),/00:01:00;02 00:10:00;00/);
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
