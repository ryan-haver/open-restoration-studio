import assert from 'node:assert/strict';
import { at, fc } from '../desk/web/cue-review.js';
import { bindTransport, overview } from '../desk/web/wave.js';
import { compareDraft, resolveDraft } from '../desk/web/draft-compare.js';
const baseline = { id: 'cue', in: 1, out: 201, en: 'Old', sdh: 'sound', speaker: 'Guest' };
const other = { ...baseline, speaker: 'Announcer', en: 'Other' };
const local = { ...baseline, in: 41, en: 'Proposed', sdh: undefined };
const blank = compareDraft(baseline, {...baseline,speaker:'Host'}, {...baseline,in:'',en:'Recover'});
assert.throws(()=>resolveDraft(blank,{}));
assert.deepEqual(resolveDraft(blank,{in:'episode'}), {...baseline,speaker:'Host',en:'Recover',uncertain:true});
const comparison = compareDraft(baseline, other, local);
assert.deepEqual(comparison.differences.filter(x=>!x.choice).map(x=>x.key), ['en']);
assert.throws(()=>resolveDraft(comparison, {}));
assert.deepEqual(resolveDraft(comparison,{en:'draft'}), {...local, speaker:'Announcer', uncertain:true});
assert.equal(resolveDraft(comparison,{en:'episode'}).en, 'Other');
assert.throws(()=>compareDraft(baseline, {...other,id:'wrong'}, local));
assert.throws(()=>resolveDraft(compareDraft(null, other, local), {en:'draft'}));
assert.throws(()=>resolveDraft(compareDraft(baseline, {...baseline,out:30}, {...baseline,in:41}), {}));
assert.equal(other.en, 'Other');
import { changesSince } from '../desk/web/changes.js';
const priorCut = { cues:[{id:'a',en:'old'}, {id:'b'}], ranges:[{first:0,end:10}], selected:{a:{job:'1'}} };
const revised = { cues:[{en:'old',id:'a'}, {id:'c'}], ranges:[{first:0,end:5},{first:5,end:10}], selected:{c:{job:'2'}} };
assert.deepEqual(changesSince(priorCut,revised).map(x=>[x.kind,x.state,x.restore]), [
  ['cue','Removed',true],['cue','Added',false],['shot','Removed',false],
  ['shot','Added',false],['shot','Added',false],['take','Removed',true],['take','Added',false],
]);
assert.deepEqual(changesSince(priorCut,structuredClone(priorCut)),[]);
import { parseMap } from '../desk/web/cut-map.js';
assert.deepEqual(parseMap(' 0, 50, 2\r\n51,100,65'), [[0,50,2],[51,100,65]]);
assert.equal(parseMap(''),null);
assert.throws(()=>parseMap('1,2,3.1'));
import { retime } from '../desk/web/timing.js';

function fixture(fps = [25, 1]) {
  const lead = 513,
    frames = 150000,
    end = lead + Math.round((frames * 1000 * fps[1]) / fps[0]);
  return {
    results: { conform: { clock: { fps, lead, frames, end } } },
    draft: {
      cues: Array.from({ length: 6000 }, (_, i) => ({
        id: i, in: lead + 1000 * i, out: lead + 1000 * i + 500, en: String(i),
      })),
      ranges: [],
    },
  };
}

const e = fixture();
const move = (list, opts = {}) => retime(e, { list, shift: 40, scale: 100, snap: 0, ...opts });
const edit = move('6000, 3–5, 1, 4-6, 4, 6');
assert.deepEqual(edit.changes.map((row) => row.n), [1, 3, 4, 5, 6, 6000]);
assert.equal(edit.count, 6);
assert.equal(edit.cues[0].in, 553);
assert.equal(edit.cues[5999].out, 6000053);
assert.deepEqual(edit.cues[1], e.draft.cues[1]);
assert.equal(e.draft.cues[0].in, 513);
assert.equal(move('4,1', { scale: 110, shift: 0 }).cues[3].in, 3813);
assert.equal(move('', { first: 2, last: 3 }).count, 2);
assert.equal(move('1,3', { shift: 500 }).cues[0].out, 1513);
assert.throws(() => move('1,3', { shift: 501 }), /overlaps/);
assert.throws(() => move('1,3', { shift: -1 }), /leaves/);
for (const invalid of ['2-', '1e3', '1,', '0', '4-2', '1.2', '6001', '2,,4', '1,'.repeat(500) + '1'])
  assert.throws(() => move(invalid), /cue/i);

// Simulate a paused decoder and the animation clock. Reject multiple pending
// animation callbacks so repeated key events cannot create another shuttle.
const doubles = ['document', 'window', 'performance', 'requestAnimationFrame', 'cancelAnimationFrame', 'ResizeObserver'];
const original = new Map(doubles.map((key) => [key, Object.getOwnPropertyDescriptor(globalThis, key)]));
globalThis.document = Object.assign(new EventTarget(), { hidden: false });
let now = 0, pending;
globalThis.performance = { now: () => now };
globalThis.requestAnimationFrame = (fn) => {
  assert.equal(pending, undefined);
  pending = fn;
  return 1;
};
globalThis.cancelAnimationFrame = () => { pending = undefined; };
function tick(ms) {
  now += ms;
  const next = pending;
  pending = undefined;
  next(now);
}

const rates = [[24, 1], [25, 1], [30, 1], [24000, 1001], [30000, 1001], [60000, 1001]];
for (const rate of rates) {
  const ep = fixture(rate), c = ep.results.conform.clock;
  const node = Object.assign(new EventTarget(), { dataset: {}, isConnected: true });
  const video = Object.assign(new EventTarget(), {
    paused: true,
    currentTime: c.lead / 1000,
    pause() { this.paused = true; },
    async play() { this.paused = false; this.dispatchEvent(new Event('play')); },
  });
  let frame;
  bindTransport(ep, node, video, (ms) => {
    frame = fc(ep, ms);
    assert.equal(ms, at(ep, frame));
    video.pause();
    video.presented = null;
    video.currentTime = c.lead / 1000 + (frame * rate[1]) / rate[0] + 0.0001;
  });
  const press = (key, opts = {}) => {
    const event = Object.assign(new Event('keydown', { cancelable: true }), { key, ...opts });
    node.dispatchEvent(event);
    return event.defaultPrevented;
  };
  assert.equal(press('J', { ctrlKey: true }), false);
  assert.equal(press('j', { isComposing: true }), false);
  press('End');
  assert.equal(frame, c.frames - 1);
  press('ArrowRight');
  assert.equal(frame, c.frames - 1);
  press('L');
  assert(!video.paused);
  assert(press('J'));
  assert(video.paused);
  assert.equal(frame, c.frames - 2);
  // A delayed native play event must not cancel the newer reverse command.
  video.dispatchEvent(new Event('play'));
  press('J', { repeat: true });
  video.seeking = true;
  tick(100);
  assert.equal(frame, c.frames - 2);
  video.seeking = false;
  tick(900);
  assert.equal(frame, c.frames - 2 - Math.floor(rate[0] / rate[1]));
  press('k');
  assert.equal(pending, undefined);
  press('Home');
  press('ArrowLeft');
  assert.equal(frame, 0);
  press('ArrowRight', { shiftKey: true });
  assert.equal(frame, Math.round(rate[0] / rate[1]));
  node.dataset.keys = 'asd';
  assert.equal(press('j'), false);
  press('a');
  node.dispatchEvent(new Event('blur'));
  assert.equal(pending, undefined);
  press('a');
  tick(2000);
  assert.equal(frame, 0);
  assert.equal(pending, undefined);
  press('End');
  press('a');
  document.dispatchEvent(new Event('visibilitychange'));
  assert.equal(pending, undefined);
  press('a');
  node.isConnected = false;
  tick(10);
  assert.equal(pending, undefined);
}

// Missing envelopes must leave the tracks visible and keyboard-accessible.
const labels = [], attributes = {};
const tracks = Object.assign(new EventTarget(), {
  dataset: {}, isConnected: true, hidden: true, clientWidth: 400, clientHeight: 116,
  getContext: () => ({ setTransform() {}, clearRect() {}, fillRect() {}, fillText(label) { labels.push(label); } }),
  setAttribute(key, value) { attributes[key] = value; },
});
document.querySelector = (s) => (s === '#waveform' ? tracks : {});
globalThis.window = { devicePixelRatio: 1 };
globalThis.ResizeObserver = class { observe() {} };
e.draft.selected = {};
let ms;
overview(e, new EventTarget(), (next) => { ms = next; });
assert.equal(tracks.hidden, false);
assert(labels.includes('No waveform'));
assert.equal(attributes['aria-valuemin'], 513);
tracks.dispatchEvent(Object.assign(new Event('keydown'), { key: 'End' }));
assert.equal(ms, attributes['aria-valuemax']);
assert.equal(ms, at(e, e.results.conform.clock.frames - 1));
for (const [key, descriptor] of original) {
  if (descriptor) Object.defineProperty(globalThis, key, descriptor);
  else delete globalThis[key];
}
console.log('Reverse shuttle, focus and seek pressure passed at', rates.length, 'rates. Cue lists and missing audio passed.');
