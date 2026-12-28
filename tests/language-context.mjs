import assert from 'node:assert/strict';
import { initNotes } from '../desk/web/notes.js';
import { state } from '../desk/web/ui.js';
import { guide, audit } from '../desk/web/continuity.js';
const entries = [{ source: '師父', english: 'Elder', address: 'Master, Sir', aliases: 'Teacher, 师父' }];
const lookup = guide(entries);
assert.equal(lookup({ source: '師父好', en: 'Sir!' })[0].warning, false);
assert.equal(lookup({ source: '师父好', en: 'Mercy!' })[0].warning, true);
assert.equal(lookup({ source: 'TEACHER!', en: 'Master.' })[0].warning, false);
assert.equal(lookup({ source: 'TEACHERS!', en: 'Master.' }).length, 0);
assert.equal(lookup({ source: '師父', en: 'Sire' })[0].warning, true);
assert.equal(lookup({ speaker: 'Elder' })[0].warning, false);

const common = { kind: 'dialogue', speaker: 'A', source: 'Here', en: 'Here' };
const cues = [
  { ...common, id: 'a', in: 500, out: 1300, source: '師父', en: 'Hello' },
  { ...common, id: 'b', in: 1600, out: 2400 },
  { ...common, id: 'c', in: 2700, out: 3500, en: 'Welcome' },
  { ...common, id: 'd', in: 3800, out: 4500, speaker: 'B', en: 'Wait' },
  { ...common, id: 'e', in: 4800, out: 5600, kind: 'sign', sdh: '[Birds outside]', en: 'Stop\nTurn' },
];
const rows = [
  { in: 250, out: 1050, source: '師父' },
  { in: 1100, out: 2200, source: 'Here' },
  { in: 4800, out: 5600, source: 'Quiet' },
];
const e = { id: 'episode', rev: 6, draft: { mode: 'assisted', cues },
  results: { transcript: { rows } }, versions: { transcript: 'job' }, bible: { rev: 3, entries } };
const before = structuredClone(e);
const first = audit(e, 250);
assert.deepEqual(first.findings.map(x => [x.category, x.cue]), [
  ['term', 'a'], ['variant', 'c'], ['sdh', 'e'], ['speech', null],
]);
assert.equal(first.dictionaryRevision, 3);
assert.equal(first.transcript, 'job');
const drift = audit(e, 249).findings.filter(x => x.category === 'drift');
assert.deepEqual(drift.map(x => x.cue), ['a']);
assert.throws(() => audit(e, -1));
assert.deepEqual(e, before);
e.draft.mode = 'manual';
assert.deepEqual(audit(e, 0).findings.map(x => x.category), ['term', 'variant', 'sdh']);

// Never copy an example withdrawn after an initial search.
const item = { episodeId: 'old', revision: 2, episode: 'Pilot', edition: 'accepted',
  cue: 'line', number: 1, start: 0, speaker: 'A', kind: 'dialogue', source: '甲', english: 'Hello', warnings: [] };
const field = Object.assign(new EventTarget(), { value: '', focus() {} });
const form = { elements: { source: { value: '甲' }, speaker: { value: 'A' }, kind: { value: 'dialogue' },
  en: field, uncertain: { checked: false } } };
const target = { isConnected: true, replaceChildren() {} };
const elements = { '#matches': target, '#matchCount': {}, '[data-form=line]': form, '#toast': {} };
globalThis.document = Object.assign(new EventTarget(), {
  querySelector: (s) => elements[s],
  querySelectorAll: () => [],
});
globalThis.window = new EventTarget();
globalThis.setTimeout = () => 0;
state.ep = e;
state.desk = { guard: 'local' };
let examples = [item];
globalThis.fetch = async (_url, options) => {
  const p = JSON.parse(options.body);
  assert.equal(p.speaker, 'A');
  assert.equal(p.kind, 'dialogue');
  return { ok: true, json: async () => ({ matches: examples }) };
};
const handlers = {};
initNotes({ handlers, forms: {} });
await handlers.findTranslation();
assert.match(target.innerHTML, /Pilot/);
examples = [];
await assert.rejects(handlers.draftTranslation(0), /approved example changed/);
assert.equal(field.value, '');
examples = [item];
await handlers.findTranslation();
await handlers.draftTranslation(0);
assert.equal(field.value, 'Hello');
assert.equal(form.elements.uncertain.checked, true);
