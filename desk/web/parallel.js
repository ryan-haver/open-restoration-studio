import { $, button, clock, form, h, openDialog, select, state, submit } from './ui.js';

// Accept the plain-text subset emitted by Studio. Never discard positioning,
// styling, overlapping cues or other information silently.
export function parseSidecar(raw, c, allowOverlap = false) {
  const body = raw
    .replace(/^\uFEFF/, '')
    .replace(/\r\n?/g, '\n')
    .trim();
  const blocks = body.split(/\n[ \t]*\n+/);
  const vtt = blocks[0] === 'WEBVTT';
  if (vtt) blocks.shift();
  if (!blocks.length || blocks.length > 6000) throw Error('Choose a plain SRT or WebVTT with 1–6,000 cues.');
  let previous = c.lead;
  return blocks.map((part, i) => {
    const lines = part.split('\n');
    if (/^\d+$/.test(lines[0])) lines.shift();
    const bad = () => Error('Check plain text, clock, order and placement at cue ' + (i + 1) + '.');
    if (!lines.length) throw bad();
    const times = lines.shift().split(' --> ');
    if (times.length !== 2) throw bad();
    let position = 'bottom';
    if (allowOverlap && vtt) {
      const lane = times[1].match(/ line:(10|80|85)%$/);
      if (lane) {
        position = lane[1] === '10' ? 'top' : 'bottom';
        times[1] = times[1].slice(0, lane.index);
      }
    }
    const [a, b] = times.map((value) => {
      const match = /^(\d\d):([0-5]\d):([0-5]\d)([.,])(\d{3})$/.exec(value);
      if (!match || match[4] !== (vtt ? '.' : ',')) throw bad();
      return ((+match[1] * 60 + +match[2]) * 60 + +match[3]) * 1000 + +match[5];
    });
    const wording = lines.join('\n').trim();
    if (
      !wording ||
      a < previous ||
      a >= b ||
      b > c.end ||
      /[\x00-\x09\x0b-\x1f<>\u2028\u2029]|-->|\{\\|\\[Nnh]/.test(wording)
    )
      throw bad();
    if (vtt && /&(?!(?:lt|gt|amp);)/.test(wording)) throw bad();
    previous = allowOverlap ? a : b;
    const text = vtt
      ? wording.replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&amp;', '&')
      : wording;
    if (allowOverlap) {
      if ([...text].length > 500 || /[{}]|<[^>]+>|-->/.test(text) ||
          text.split('\n').some(line=>!line.trim())) throw bad();
      return { in:a, out:b, text, position };
    }
    if (text.length > 800) throw bad();
    return { in: a, out: b, text };
  });
}

const normalized = (s) => s?.normalize('NFC').trim().replace(/\s+/gu, ' ');
function unique(rows, field) {
  const byText = new Map();
  for (const row of rows) {
    if (row.kind && !['dialogue', 'narration'].includes(row.kind)) continue;
    const key = normalized(row[field]);
    if (key) byText.set(key, byText.has(key) ? null : row);
  }
  return byText;
}

export function compareTrack(e, track, mode) {
  const original = e.draft.cues;
  const speech = mode === 'speech';
  const byStart = new Map(track.map((r) => [r.in, r]));
  const input = original.length ? original : track.map((r) => ({ in: r.in, out: r.out }));
  const spoken = unique(input, 'source'),
    reference = unique(track, 'text');
  const changes = [];
  let skipped = 0;
  if (speech && !original.length) throw Error('Enter source dialogue to align first.');
  if (!speech && (input.length !== track.length || !['source', 'en'].includes(mode)))
    throw Error('Line counts differ. Check the cut and subtitle segmentation.');
  const cues = input.map((r, i) => {
    let next;
    if (speech) {
      const key = normalized(r.source);
      const match = spoken.get(key) === r && reference.get(key);
      if (!match) {
        skipped++;
        return r;
      }
      if (match.in === r.in && match.out === r.out) {
        return r;
      }
      next = { ...r, in: match.in, out: match.out, uncertain: true };
    } else {
      const match = byStart.get(r.in);
      if (!match || match.out !== r.out)
        throw Error('Cue ' + (i + 1) + ' differs in time. No lines were paired.');
      if (r[mode] === match.text) {
        return r;
      }
      if (r[mode])
        throw Error('Cue ' + (i + 1) + ' already has different wording. Resolve it before pairing.');
      if (mode === 'en' && (match.text.length > 500 || /<[^>]+>|[{}\u2028\u2029]|\\[Nnh]/.test(match.text)))
        throw Error('Check English length or formatting at cue ' + (i + 1) + '.');
      next = { ...r, [mode]: match.text, uncertain: true };
    }
    changes.push({ n: i + 1, old: r, next });
    return next;
  });
  let previous = e.results.conform.clock.lead;
  for (const [i, r] of cues.entries()) {
    if (
      !Number.isSafeInteger(r.in) ||
      !Number.isSafeInteger(r.out) ||
      r.in < previous ||
      r.out <= r.in ||
      r.out > e.results.conform.clock.end
    )
      throw Error('Cue ' + (i + 1) + ' conflicts with its neighbors or the program. Adjust by hand.');
    previous = r.out;
  }
  return { cues, changes, skipped };
}

export function trackTools(e) {
  const canAlign = e.draft.mode !== 'manual' && e.results.transcript?.rows?.length && e.draft.cues.length;
  return (
    '<details class="stack"><summary>Pair subtitles or align speech</summary>' +
    '<small>Start a draft or fill a matching column from plain UTF-8 SRT or WebVTT. Matching requires identical cue times. Each new line needs review.</small>' +
    form(
      'pairTrack',
      select('File wording', 'column', { source: 'Source dialogue', en: 'English' }, 'source') +
        '<label>Plain subtitle file<input name="sidecar" type="file" accept=".vtt,.srt" required></label>' +
        submit('Preview pairing', ''),
    ) +
    (canAlign ? button('Preview speech timing', 'alignSpeech') : '') +
    '</details>'
  );
}

export function initTracks(handlers, forms, change) {
  let preview;
  const span = (r) => clock(r.in) + ' – ' + clock(r.out);
  function inspect(e, track, mode) {
    if (state.ep !== e) throw Error('Reload this edition before comparing.');
    const result = compareTrack(e, track, mode);
    const speech = mode === 'speech';
    const flags = speech ? e.results.transcript.review || [] : [];
    const warnings = flags.length ? '<details open><summary>Speech ranges to review · '+flags.length+
      '</summary><div class="cues">'+flags.map(([a,b,reason]) =>
      '<p>'+clock(a)+' – '+clock(b)+' · '+h(reason)+'</p>').join('')+'</div></details>' : '';
    const rows = result.changes.map(
      ({ n, old, next }) =>
        '<article><strong>#' +
        n +
        ' · ' +
        (speech ? span(old) + ' → ' : '') +
        span(next) +
        '</strong><p>' +
        h(next.source) +
        '</p><p>' +
        h(next.en) +
        '</p></article>',
    );
    openDialog(
      speech ? 'Review speech alignment' : 'Review paired subtitles',
      '<p>' +
        rows.length +
        ' changes. ' +
        (speech
          ? result.skipped +
            ' skipped. Only unique verbatim dialogue or narration is matched. '
          : '') +
        'Changed cues require review. Recheck dependent takes, mix and delivery.</p>' + warnings + '<div class="cues">' +
        rows.join('') +
        '</div>' +
        (rows.length ? button('Apply to working draft', 'acceptTrack') : ''),
    );
    preview = { e, rev: e.rev, cues: result.cues, transcript: speech ? e.versions.transcript : undefined };
  }
  forms.pairTrack = async ({ sidecar, column }) => {
    const e = state.ep;
    if (!sidecar?.size || sidecar.size > 4000000) throw Error('Choose a subtitle file up to 4 MB.');
    const raw = new TextDecoder('utf-8', { fatal: true }).decode(await sidecar.arrayBuffer());
    inspect(e, parseSidecar(raw, e.results.conform.clock), column);
  };
  handlers.alignSpeech = () => {
    const e = state.ep;
    inspect(
      e,
      e.results.transcript.rows.map((r) => ({ ...r, text: r.source })),
      'speech',
    );
  };
  handlers.acceptTrack = () => {
    if (!preview || preview.e !== state.ep || preview.rev !== state.ep.rev)
      throw Error('Preview this revision again.');
    return change(preview.cues, preview.transcript);
  };
}
