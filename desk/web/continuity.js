import { $, button, clock, h, input, openDialog, select, state } from './ui.js';
import { download } from './timing.js';

const normalize = (value) => (value || '').normalize('NFKC').toLowerCase().replace(/\s+/gu, ' ').trim();
const list = (s) => (s || '').split(/[,，]/u).map(normalize).filter(Boolean);
const speech = (r) => ['dialogue', 'narration'].includes(r.kind);
const word = (c) => /[\p{Script=Latin}\p{Number}_]/u.test(c || '');

// Match unspaced scripts literally. Avoid treating short Latin names as parts of other words.
function contains(text, name) {
  if (!name) return false;
  let i = text.indexOf(name);
  while (i !== -1) {
    if (!(word(name[0]) && word(text[i-1])) && !(word(name.at(-1)) && word(text[i+name.length]))) return true;
    i = text.indexOf(name, i + 1);
  }
  return false;
}

export function guide(entries) {
  const index = new Map();
  for (const term of entries) {
    const names = [...new Set([normalize(term.source), ...list(term.aliases)].filter(Boolean))];
    const allowed = [normalize(term.english), ...list(term.address)];
    const item = { term, names, allowed };
    for (const first of new Set([...names, allowed[0]].filter(Boolean).map(n => n[0]))) {
      if (!index.has(first)) index.set(first, []);
      index.get(first).push(item);
    }
  }
  return (row) => {
    const source = normalize(row.source);
    const who = normalize(row.speaker);
    const english = normalize(row.en);
    const candidates = new Set();
    for (const char of new Set(source + who)) {
      for (const item of index.get(char[0]) || []) candidates.add(item);
    }
    const result = [];
    for (const { term, names, allowed } of candidates) {
      const mentioned = names.some((name) => contains(source, name));
      if (mentioned || (who && (names.includes(who) || allowed[0] === who)))
        result.push({ term, warning: mentioned && !allowed.some((form) => contains(english, form)) });
    }
    return result;
  };
}

export function cueGuide(entries, form) {
  const lookup = guide(entries);
  const target = form.querySelector('#termGuide');
  let rendered;
  const update = () => {
    const { source, speaker, en } = form.elements;
    const terms = lookup({ source: source.value, speaker: speaker.value, en: en.value });
    const key = JSON.stringify(terms.map(x => [x.term.id, x.warning]));
    if (key === rendered) return;
    rendered = key;
    if (!terms.length) return target.replaceChildren();
    const opened = target.querySelector('details')?.open;
    target.innerHTML = '<details' + (opened ? ' open' : '') + '><summary>Names and pronunciation · ' +
      terms.length + (terms.some(x => x.warning) ? ' · Check wording' : '') + '</summary>' +
      terms.map(({ term: t, warning }) =>
        '<p><strong>' + h(t.source) + ' · ' + h(t.english) + '</strong>' +
        (warning ? '<br>Check the chosen name or form of address.' : '') +
        [['Pronunciation', t.pronunciation], ['Forms of address', t.address], ['Dialect', t.dialect],
          ['Relationships', t.relations], ['Register', t.usage], ['Context', t.context]]
          .filter(([, v]) => v).map(([k, v]) => '<br>' + k + ' · ' + h(v)).join('') + '</p>').join('') + '</details>';
  };
  update();
  form.addEventListener('input', (ev) => {
    if (['source', 'speaker', 'en'].includes(ev.target.name)) update();
  });
}

function unique(rows) {
  const result = new Map();
  for (const row of rows) {
    const key = normalize(row.source);
    if (key) result.set(key, result.has(key) ? null : row);
  }
  return result;
}

export const categories = {
  all: 'All checks',
  term: 'Names and forms of address',
  variant: 'Wording changes',
  speech: 'Speech coverage',
  drift: 'Timing difference',
  sdh: 'Accessible captions',
};

export function audit(e, tolerance) {
  if (!Number.isInteger(tolerance) || tolerance < 0 || tolerance > 5000)
    throw Error('Choose a timing tolerance between 0 and 5,000 ms.');
  const rows = e.draft.cues;
  const lookup = guide(e.bible.entries);
  const transcript = e.draft.mode !== 'manual' && e.results.transcript?.rows;
  const findings = [];
  const seen = new Map();
  const add = (category, row, message) =>
    findings.push({ category, start: row.in, end: row.out, cue: row.id || null, message });
  for (const [index, row] of rows.entries()) {
    const terms = lookup(row).filter(x => x.warning).map(x => x.term.english);
    if (terms.length) add('term', row, 'Check against ' + terms.slice(0, 4).join(', ') +
      (terms.length > 4 ? ' and ' + (terms.length - 4) + ' more' : ''));
    if (row.source && row.en && row.speaker && speech(row)) {
      const key = JSON.stringify([row.kind, normalize(row.speaker), normalize(row.source)]);
      const prior = seen.get(key);
      if (!prior) seen.set(key, { index, en: normalize(row.en) });
      else if (prior.en !== normalize(row.en))
        add('variant', row, 'Same speaker and source as cue ' + (prior.index + 1) + '. Compare meaning.');
    }
    if (row.sdh) {
      const lines = (row.sdh + '\n' + row.en).split('\n');
      if (lines.length > 2 || lines.some(line => [...line].length > 42) ||
          [...lines.join('')].length * 1000 > (row.out - row.in) * 20)
        add('sdh', row, 'Check accessible line breaks and reading speed.');
    }
  }
  if (transcript) {
    const spoken = rows.filter(speech);
    const lines = unique(spoken), refs = unique(transcript);
    let cursor = 0;
    for (const ref of transcript) {
      while (cursor < spoken.length && spoken[cursor].out <= ref.in) cursor++;
      let coverage = 0;
      for (let j = cursor; j < spoken.length && spoken[j].in < ref.out; j++)
        coverage += Math.min(spoken[j].out, ref.out) - Math.max(spoken[j].in, ref.in);
      if (coverage * 2 < ref.out - ref.in)
        add('speech', { in: ref.in, out: ref.out }, 'Less than half of this recognized interval has dialogue captions.');
      const key = normalize(ref.source);
      const match = lines.get(key);
      if (!match || refs.get(key) !== ref) continue;
      const a = match.in - ref.in, b = match.out - ref.out;
      if (Math.max(Math.abs(a), Math.abs(b)) > tolerance)
        add('drift', match, 'Cue minus speech in ' + a + ' ms · out ' + b + ' ms.');
    }
  }
  return {
    episode: e.id,
    revision: e.rev,
    dictionaryRevision: e.bible.rev,
    transcript: transcript ? e.versions.transcript : null,
    toleranceMs: tolerance,
    findings: findings.sort((a, b) => a.start - b.start),
  };
}

export function initContinuity(handlers, navigate) {
  let report, episode, page, visible;
  function render() {
    const selected = $('#continuityOptions [name=scope]').value;
    visible = report.findings.filter(x => selected === 'all' || x.category === selected);
    const first = page * 30;
    const items = visible.slice(first, first + 30);
    $('#continuityCount').textContent = visible.length
      ? (first + 1) + '–' + (first + items.length) + ' of ' + visible.length + ' to review.'
      : 'No matches for this check.';
    $('#continuityResults').innerHTML = items.map((x, i) =>
      '<article>' + button(clock(x.start) + (x.cue ? ' · Edit cue' : ' · Go to speech'), 'goContinuity', i + first, 'tight') +
      '<p>' + h(categories[x.category]) + ' · ' + h(x.message) + '</p></article>').join('');
    $('#continuityResults').scrollTop = 0;
    $('[data-act=continuityBack]').disabled = first === 0;
    $('[data-act=continuityNext]').disabled = first + items.length >= visible.length;
  }
  handlers.checkContinuity = () => {
    episode = state.ep;
    report = audit(episode, 250);
    page = 0;
    openDialog('Check wording and speech',
      '<p>Suggestions only. Confirm the meaning, speaker and timing before editing.</p>' +
      (report.transcript
        ? '<small>Compares local speech intervals and uniquely matched source lines. Recognition may miss speech or mistake background sounds for speech.</small>'
        : '<small>No current speech reference. Listen to the original and check timing by ear.</small>') +
      '<div id="continuityOptions">' +
      select('Show checks', 'scope', categories, 'all') +
      (report.transcript ? input('Timing tolerance (ms)', 'tolerance', 250, 'type="number" min="0" max="5000" required') +
        button('Recheck timing', 'recheckContinuity') : '') + '</div>' +
      '<p id="continuityCount" role="status"></p><div class="cues" id="continuityResults"></div>' +
      '<div class="actions">' + button('Previous checks', 'continuityBack') + button('Next checks', 'continuityNext') +
      button('Export all checks', 'exportContinuity') + '</div>');
    $('#continuityOptions').oninput = (ev) => {
      ev.stopPropagation();
      if (ev.target.name === 'tolerance') {
        $('[data-act=exportContinuity]').disabled = ev.target.valueAsNumber !== report.toleranceMs;
      }
    };
    $('#continuityOptions [name=scope]').onchange = () => { page = 0; render(); };
    render();
  };
  handlers.recheckContinuity = () => {
    report = audit(episode, $('#continuityOptions [name=tolerance]').valueAsNumber);
    $('[data-act=exportContinuity]').disabled = false;
    page = 0;
    render();
  };
  handlers.continuityBack = () => { page--; render(); };
  handlers.continuityNext = () => { page++; render(); };
  handlers.exportContinuity = () => download('continuity-' + episode.id + '-r' + episode.rev + '.json',
    JSON.stringify(report, null, 2));
  handlers.goContinuity = (i) => {
    if (state.ep !== episode) throw Error('Reopen checks for the current revision.');
    navigate(visible[i]);
  };
}
