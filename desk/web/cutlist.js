// Record zero is the first picture. Refuse leads and unsupported rate conventions.
import { at } from './cue-review.js';

export function timecode(index, fps) {
  const rate = fps.join('/');
  const nominal = { '24/1': 24, '24000/1001': 24, '25/1': 25, '30/1': 30, '30000/1001': 30 }[rate];
  if (!nominal || !Number.isSafeInteger(index) || index < 0) throw Error('Unsupported EDL clock.');
  let frames = index;
  if (rate === '30000/1001') {
    const cycles = Math.floor(index / 17982),
      partial = index % 17982;
    frames += cycles * 18 + 2 * Math.max(0, Math.floor((partial - 2) / 1798));
  }
  if (frames >= nominal * 86400) throw Error('The EDL would wrap midnight.');
  const seconds = Math.floor(frames / nominal);
  const hms = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map((x) => String(x).padStart(2, '0'))
    .join(':');
  // CMX readers may use the separator even when FCM declares drop frame.
  return hms + (rate === '30000/1001' ? ';' : ':') + String(frames % nominal).padStart(2, '0');
}

export function edl(e) {
  const c = e.results.conform.clock;
  const ranges = e.draft.ranges.length ? e.draft.ranges : [{ first: 0, end: c.frames }];
  if (c.lead || ranges.length > 999) throw Error('EDL export needs zero lead and at most 999 events.');
  const drop = c.fps.join('/') === '30000/1001';
  const rows = ['TITLE: REFERENCE', 'FCM: ' + (drop ? 'DROP' : 'NON-DROP') + ' FRAME', ''];
  for (const [i, r] of ranges.entries()) {
    const a = timecode(r.first, c.fps),
      b = timecode(r.end, c.fps);
    rows.push(
      `${String(i + 1).padStart(3, '0')}  AX       V     C        ${a} ${b} ${a} ${b}`,
      '* FROM CLIP NAME: reference.mkv',
      '',
    );
  }
  return rows.join('\r\n');
}

export function timeline(e) {
  const c = e.results.conform.clock;
  const cuts = e.draft.ranges.length ? e.draft.ranges : [{ first: 0, end: c.frames }];
  const rate = c.fps[0] / c.fps[1];
  const time = (value) => ({ OTIO_SCHEMA: 'RationalTime.1', value, rate });
  const range = (start, end) => ({
    OTIO_SCHEMA: 'TimeRange.1',
    start_time: time(start),
    duration: time(end - start),
  });
  const item = (kind, name, children) => ({
    OTIO_SCHEMA: kind,
    name,
    metadata: {},
    source_range: null,
    effects: [],
    markers: [],
    children,
  });
  const shots = item(
    'Track.1',
    'Reference',
    cuts.map((r, i) => ({
      OTIO_SCHEMA: 'Clip.2',
      name: 'Shot ' + (i + 1),
      source_range: range(r.first, r.end),
      metadata: { frame: r.first, programMs: at(e, r.first) },
      markers: [],
      effects: [],
      active_media_reference_key: 'DEFAULT_MEDIA',
      media_references: {
        DEFAULT_MEDIA: {
          OTIO_SCHEMA: 'ExternalReference.1',
          target_url: 'reference.mkv',
          available_range: range(0, c.frames),
          metadata: {},
        },
      },
    })),
  );
  shots.kind = 'Video';
  return JSON.stringify(
    {
      OTIO_SCHEMA: 'Timeline.1',
      name: 'Reference cuts',
      global_start_time: time(0),
      metadata: { fps: c.fps, leadMs: c.lead },
      tracks: item('Stack.1', 'Tracks', [shots]),
    },
    null,
    2,
  );
}
