import { timeline, edl } from './cutlist.js';
import { at, fc } from './cue-review.js';
import { $, button, clock, form, h, input, openDialog, select, state, submit } from './ui.js';

// Cue numbers are one-based in the UI. Merge repeated or overlapping ranges
// without expanding every range into a copy of the episode.
function cueSelection(p, total) {
  const list = p.list?.trim();
  if (list?.length > 1000) throw Error('Choose a shorter cue list.');
  const ranges = list
    ? list.split(',').map((entry) => {
        const match = /^\s*(\d+)(?:\s*[-–]\s*(\d+))?\s*$/.exec(entry);
        if (!match) throw Error('Enter cue numbers or ranges, such as 1, 3–5, 8.');
        return [+match[1], +(match[2] ?? match[1])];
      })
    : [[+p.first, +p.last]];
  const selected = new Set();
  let through = 0;
  for (const [first, last] of ranges.sort(([a], [b]) => a - b)) {
    if (![first, last].every(Number.isSafeInteger) || first < 1 || last < first || last > total)
      throw Error('Check the first and last cue of each range.');
    for (let i = Math.max(through, first - 1); i < last; i++) selected.add(i);
    through = Math.max(through, last);
  }
  return { selected, first: ranges[0][0] - 1 };
}

export function retime(e, p) {
  const rows = e.draft.cues,
    c = e.results.conform.clock;
  const { selected, first } = cueSelection(p, rows.length);
  const shift = +p.shift,
    speed = +p.scale,
    tolerance = +p.snap;
  if (
    ![shift, tolerance].every(Number.isSafeInteger) ||
    !(speed >= 10 && speed <= 1000) ||
    tolerance < 0 ||
    tolerance > 500
  )
    throw Error('Check the selection, shift and time scale.');
  const anchor = rows[first].in;
  const cuts = [...new Set([c.lead, ...e.draft.ranges.map((r) => at(e, r.first)), c.end])].sort(
    (a, b) => a - b,
  );
  const move = (t) => {
    let m = anchor + shift + Math.round(((t - anchor) * speed) / 100);
    if (p.frames && m >= c.lead && m <= c.end) m = at(e, fc(e, m));
    if (!tolerance) return m;
    let lo = 0,
      hi = cuts.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (cuts[mid] < m) lo = mid + 1;
      else hi = mid;
    }
    const near = lo === cuts.length || (lo && m - cuts[lo - 1] <= cuts[lo] - m) ? cuts[lo - 1] : cuts[lo];
    return Math.abs(m - near) <= tolerance ? near : m;
  };
  let previous = c.lead;
  const changes = [];
  const cues = rows.map((row, i) => {
    const a = selected.has(i) ? move(row.in) : row.in;
    const b = selected.has(i) ? move(row.out) : row.out;
    if (a < previous || b <= a || b > c.end)
      throw Error(`Cue ${i + 1} overlaps, collapses or leaves the program. Adjust the timing.`);
    previous = b;
    if (a !== row.in || b !== row.out) changes.push({ n: i + 1, old: row, a, b });
    return { ...row, in: a, out: b };
  });
  return { cues, changes, count: selected.size };
}

const escape = (s) => s.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
export function captions(rows, format, column, signs) {
  if (signs) rows = rows.filter((r) => r.kind === 'sign');
  if (!rows.length) throw Error('No matching cues.');
  const xml = format === 'ttml';
  const accessible = format === 'sdh';
  if (accessible && column !== 'en') throw Error('Choose English for the accessible WebVTT draft.');
  const parts = rows.map((r, i) => {
    const text = r[column]?.trim();
    if (!text || /\n\s*\n|[\x00-\x08\x0b-\x1f]/.test(text))
      throw Error(`Check missing wording, blank lines or control characters at cue ${i + 1}.`);
    const a = clock(r.in),
      b = clock(r.out);
    if (r.out >= 86400000) throw Error('Choose an episode shorter than 24 hours.');
    const label = accessible && r.sdh ? r.sdh + '\n' : '';
    const placement = accessible ? { top: ' line:10%', bottom: ' line:80%' }[r.position] || '' : '';
    const words = label + text;
    if (
      accessible &&
      (words.split('\n').length > 2 ||
        words.split('\n').some((line) => [...line].length > 42) ||
        [...words.replaceAll('\n', '')].length * 1000 > 20 * (r.out - r.in))
    )
      throw Error(
        `Review accessible cue ${i + 1}. Allow two lines, 42 characters per line and 20 characters per second.`,
      );
    return xml
      ? `<p begin="${a}" end="${b}">${escape(text).replaceAll('\n', '<br/>')}</p>`
      : `${a} --> ${b}${placement}\n${escape(words)}`;
  });
  return xml
    ? `<?xml version="1.0" encoding="UTF-8"?>\n<tt xmlns="http://www.w3.org/ns/ttml" xml:lang="${column === 'en' ? 'en' : 'und'}"><body><div xml:space="preserve">${parts.join('')}</div></body></tt>\n`
    : 'WEBVTT\n\n' + parts.join('\n\n') + '\n';
}

export function download(name, text) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([text], { type: 'application/octet-stream' }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}

export const timingTools = () =>
  '<details class="stack"><summary>Timing &amp; draft exports</summary>' +
  button('Retime selection', 'retime') +
  form(
    'captions',
    select('Wording', 'column', { en: 'English', source: 'Source' }, 'en') +
      select('Included lines', 'rows', { all: 'All', signs: 'Signs only' }, 'all') +
      select(
        'Caption format',
        'format',
        { vtt: 'WebVTT', ttml: 'TTML', sdh: 'Accessible WebVTT · English' },
        'vtt',
      ) +
      '<small>Working copy only. The accessible draft includes your public sound labels and placement. Check every cue before distribution.</small>' +
      submit('Download draft', ''),
  ) +
  '</details>';

export function initTiming(handlers, forms, change) {
  handlers.cuts = (format) => {
    const content = format === 'edl' ? edl(state.ep) : timeline(state.ep);
    download('reference-cuts.' + format, content);
  };
  let preview;
  handlers.retime = () => {
    const total = state.ep.draft.cues.length;
    const num = (label, name, value, min, max, step = 1) =>
      input(label, name, value, `type="number" min="${min}" max="${max}" step="${step}" required`);
    preview = null;
    openDialog(
      'Retime selection',
      form(
        'timePreview',
        num('First cue', 'first', 1, 1, total) +
          num('Last cue', 'last', total, 1, total) +
          input(
            'Cue list instead of range (optional)',
            'list',
            '',
            'maxlength="1000" placeholder="1, 3-5, 8"',
          ) +
          '<small>Use commas for separate cues or ranges. Scaling starts at the earliest selected cue.</small>' +
          num('Shift in milliseconds', 'shift', 0, -86400000, 86400000) +
          num('Scale from first cue (%)', 'scale', 100, 10, 1000, 0.000001) +
          select('Frame alignment', 'frames', { '': 'Keep milliseconds', yes: 'Nearest frame' }, '') +
          num('Snap to saved cuts and program ends within ms (0 disables)', 'snap', 0, 0, 500) +
          submit('Preview timing'),
      ) + '<div id="timeStatus" role="status"></div><div id="timeDelta" class="stack"></div>',
    );
    const dialog = $('[data-form=timePreview]');
    dialog.oninput = () => {
      const custom = Boolean(dialog.elements.list.value.trim());
      dialog.elements.first.disabled = dialog.elements.last.disabled = custom;
      preview = null;
      $('#timeStatus').replaceChildren();
      $('#timeDelta').replaceChildren();
    };
  };
  forms.timePreview = (p) => {
    const e = state.ep;
    preview = null;
    const { cues, changes, count } = retime(e, p);
    preview = { e, cues };
    $('#timeStatus').textContent = changes.length
      ? `${changes.length} of ${count} selected cues changed. Recheck language, takes, mix and delivery.`
      : 'No timing changes.';
    $('#timeDelta').innerHTML = changes.length
      ? `<div class="cues">${changes
          .map(
            (x) =>
              `<p>#${x.n} ${h(x.old.en || x.old.source)}<br>${clock(x.old.in)} – ${clock(x.old.out)}<br>→ ${clock(x.a)} – ${clock(x.b)}</p>`,
          )
          .join('')}</div>` + button('Apply timing', 'timeApply')
      : '';
  };
  handlers.timeApply = () => {
    if (preview?.e !== state.ep) throw Error('Preview this revision again.');
    return change(preview.cues);
  };
  forms.captions = (p) => {
    const e = state.ep;
    download(
      `draft-${e.id}-r${e.rev}-${p.column}-${p.rows}.${p.format === 'sdh' ? 'sdh.vtt' : p.format}`,
      captions(e.draft.cues, p.format, p.column, p.rows === 'signs'),
    );
  };
}
