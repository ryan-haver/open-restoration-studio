export const fc = (e, ms) => {
  const c = e.results.conform.clock;
  return Math.max(0, Math.min(c.frames, Math.round(((ms - c.lead) * c.fps[0]) / (1000 * c.fps[1]))));
};
// The playhead lies inside a frame. Only its presentation timestamp should
// be rounded to the nearest frame index.
export function containingFrame(e, seconds) {
  const c = e.results.conform.clock;
  const position = ((seconds * 1000 - c.lead) * c.fps[0]) / (1000 * c.fps[1]);
  return Math.max(0, Math.min(c.frames - 1, Math.floor(position + 1e-7)));
}

export function at(e, n) {
  const c = e.results.conform.clock;
  return n >= c.frames
    ? c.end
    : Math.max(c.lead, c.lead + Math.round((Math.max(0, n) * 1000 * c.fps[1]) / c.fps[0]));
}

// An imported time may fall between frames. The first step lands on the
// nearest boundary in the chosen direction, without skipping one.
export function adjacentBoundary(e, ms, direction) {
  const k = fc(e, ms),
    nearest = at(e, k);
  return (nearest - ms) * direction > 0 ? nearest : at(e, k + direction);
}

// Keep the live editor and the review queue on the same integer millisecond clock.
// Compare cross products so fractional frame rates do not round away a short gap.
export const scopes = {
  all: 'All cues',
  required: 'Blocks English approval',
  timing: 'Timing & gaps',
  reading: 'Reading speed & lines',
  speakers: 'Missing speaker',
  signs: 'Sign placement',
  flagged: 'Any check',
};

const shortGap = (left, right, num, den) => !!left && !!right && (right.in - left.out) * num < 2000 * den;

function metrics(row, prior, { fps: [num, den] }) {
  const duration = row.out - row.in;
  const lines = row.en
    .trim()
    .split('\n')
    .map((line) => Array.from(line).length);
  const count = lines.reduce((a, b) => a + b, 0);
  const longest = Math.max(...lines);
  const short = duration * num < 1000 * den;
  const gap = shortGap(prior, row, num, den);
  const outside = duration < 833 || duration > 7000;
  const crowded = lines.length > 2 || longest > 42;
  const fast = count * 1000 > 17 * duration;
  return { duration, longest, count, short, gap, outside, crowded, fast };
}

function categories(row, prior, clock, flagged) {
  const m = metrics(row, prior, clock);
  return {
    all: true,
    flagged,
    required: !row.en || row.uncertain || m.short,
    timing: m.short || m.gap || m.outside,
    reading: m.fast || m.crowded,
    speakers: !row.speaker && ['dialogue', 'narration'].includes(row.kind),
    signs: row.kind === 'sign',
  };
}

export const normalize = (s) => s.normalize('NFKC').toLocaleLowerCase().replace(/\s+/gu, ' ').trim();

export function reviewIndex(rows, clock, checks) {
  const flagged = new Set(checks.map((x) => x.id));
  const counts = Object.fromEntries(Object.keys(scopes).map((key) => [key, 0]));
  const entries = rows.map((row, i) => {
    const groups = categories(row, rows[i - 1], clock, flagged.has(row.id));
    for (const key of Object.keys(groups)) if (groups[key]) counts[key]++;
    return { groups, text: normalize([row.speaker, row.en, row.source, row.kind].join(' ')) };
  });
  return { entries, counts };
}

// A cue can be moved past other lines. Check neighbors at its proposed position,
// excluding the saved version of this same cue.
export function feedback(row, rows, clock) {
  if (!Number.isInteger(row.in) || !Number.isInteger(row.out))
    return { error: 'Enter both times in whole milliseconds.' };
  if (row.out <= row.in) return { error: 'Out must follow in.' };
  if (row.in < clock.lead || row.out > clock.end) return { error: 'Keep both times inside the picture.' };
  let prior, next;
  for (const other of rows) {
    if (row.id && row.id === other.id) continue;
    if (other.out > row.in) {
      if (other.in < row.out)
        return {
          error: 'Overlaps cue ' + (rows.indexOf(other) + 1) + ' (' + other.in + '–' + other.out + ' ms).',
        };
      next = other;
      break;
    }
    prior = other;
  }
  const m = metrics(row, prior, clock);
  const notes = [];
  if (m.short) notes.push('Shorter than a frame');
  else if (m.outside) notes.push('Check duration');
  if (m.gap) notes.push('Under two frames before');
  if (shortGap(row, next, ...clock.fps)) notes.push('Under two frames after');
  if (m.crowded) notes.push('Aim for two lines of up to 42 characters');
  if (m.fast) notes.push('Above 17 characters/s');
  return { ...m, notes };
}
