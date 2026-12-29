// Portable and workspace saves share this format. A UTF-8 timing sheet and the original, unmodified files.
// The first 8 bytes are ASCII "RSV2" followed by uint32le header length.
import { records, audioDuration, validOffset } from './audio-tools.js';
import {
  E,
  btn,
  row,
  section,
  field,
  input,
  hint,
  saveFile,
  saveJSON,
  toast,
  dialog,
  close,
  busy,
} from './ui.js';

const chunkSize = 4 * 1024 * 1024;
const maxSheet = 16 * 1024 * 1024;
const check = (ok, message) => {
  if (!ok) throw Error(message);
};
async function fingerprints(blob) {
  const hashes = [];
  for (let start = 0; start < blob.size; start += chunkSize) {
    const part = await blob.slice(start, start + chunkSize).arrayBuffer();
    const digest = await crypto.subtle.digest('SHA-256', part);
    hashes.push(Array.from(new Uint8Array(digest), (x) => x.toString(16).padStart(2, '0')).join(''));
  }
  return hashes;
}

export function audioName(key, track) {
  const original = track.blob.name || (track.cue || 'mix') + '.wav';
  return key + '-' + track.id.slice(0, 12) + '-' + original.replace(/[\\/:*?"<>|]/g, '_').slice(-110);
}

export function reference(sound) {
  const { item } = sound;
  return {
    project: sound.app.cat.id,
    revision: sound.app.cat.revision,
    key: item.key,
    binding: item.binding,
    durationMs: item.duration,
    firstPictureMs: item.pts,
  };
}

export async function makeArchive(ref, tracks, sheetOnly = false) {
  check(tracks.length, 'No tracks to export.');
  const sheet = { schema: 2, ...ref, tracks: [] };
  for (const track of tracks) {
    const { blob, library, context, ...entry } = track;
    sheet.tracks.push({
      ...entry,
      file: audioName(ref.key, track),
      original: blob.name || '',
      type: blob.type,
      bytes: blob.size,
      sha256_4MiB: await fingerprints(blob),
    });
  }
  if (sheetOnly) return sheet;
  const bytes = new TextEncoder().encode(JSON.stringify(sheet));
  check(bytes.length <= maxSheet, 'Audio index too large. Save the takes separately.');
  const prefix = new Uint8Array([82, 83, 86, 50, 0, 0, 0, 0]);
  new DataView(prefix.buffer).setUint32(4, bytes.length, true);
  return new Blob([prefix, bytes, ...tracks.map((t) => t.blob)], { type: 'application/octet-stream' });
}

async function decode(files) {
  const all = [...files];
  const bundle = all.find((f) => /\.rsv$/i.test(f.name));
  let sheet,
    at = 0;
  if (bundle) {
    check(all.length === 1, 'Choose one audio backup, or one timing sheet with all its files.');
    const view = new DataView(await bundle.slice(0, 8).arrayBuffer());
    check(view.byteLength === 8 && view.getUint32(0) === 0x52535632, 'Unrecognized Studio backup.');
    const n = view.getUint32(4, true);
    at = 8 + n;
    check(n && n <= maxSheet && at <= bundle.size, 'Incomplete backup index.');
    sheet = JSON.parse(await bundle.slice(8, at).text());
    check(sheet.schema === 2, 'Unsupported backup version.');
  } else {
    const indexes = all.filter((f) => /\.json$/i.test(f.name));
    check(
      indexes.length === 1 && indexes[0].size <= maxSheet,
      'Select one timing sheet and all matching originals.',
    );
    sheet = JSON.parse(await indexes[0].text());
    check(sheet.schema === 2 || sheet.schema === undefined, 'Unknown timing sheet version.');
  }
  check(Array.isArray(sheet.tracks) && sheet.tracks.length, 'No audio found.');
  check(typeof sheet.key === 'string' && sheet.key.length, 'Missing cut ID.');
  const used = new Set();
  const tracks = [];
  for (const info of sheet.tracks) {
    check(typeof info?.id === 'string' && info.id.length, 'Missing track ID.');
    let blob;
    if (bundle) {
      check(
        Number.isSafeInteger(info.bytes) && info.bytes > 0 && at + info.bytes <= bundle.size,
        'Incomplete audio backup.',
      );
      const part = bundle.slice(at, at + info.bytes);
      blob = info.original
        ? new File([part], info.original, { type: info.type })
        : part.slice(0, part.size, info.type);
      at += info.bytes;
    } else {
      const matches = all.filter((f) => f.name === info.file);
      check(matches.length === 1 && !used.has(info.file), 'Missing or ambiguous file for ' + info.name);
      used.add(info.file);
      blob = matches[0];
      if (sheet.schema === 2)
        blob = info.original
          ? new File([blob], info.original, { type: info.type })
          : blob.slice(0, blob.size, info.type);
    }
    check(['take', 'mix'].includes(info.kind), 'Unknown audio category.');
    const duration = await audioDuration(blob, info.kind);
    check(Math.abs(info.duration - duration) <= 1, 'File length changed for ' + info.name);
    if (sheet.schema === 2) {
      check(
        info.bytes === blob.size &&
          JSON.stringify(await fingerprints(blob)) === JSON.stringify(info.sha256_4MiB),
        'File verification failed for ' + info.name,
      );
    }
    tracks.push({ info, blob, duration });
  }
  if (bundle) check(at === bundle.size, 'Unexpected extra data in backup.');
  return { sheet, tracks };
}

async function restoreTracks(sound, ctx, { sheet, tracks }, migrate) {
  check(sound.current(ctx), 'Cut changed. Reopen the intended cut.');
  const ref = reference(sound);
  const same = sheet.revision === ref.revision;
  check(
    sheet.key === ref.key &&
      (same || (migrate && sheet.project === ref.project && ref.binding && ref.binding === sheet.binding)),
    'Use the original cut or explicitly transfer a matching edition. You can inspect the backup to save originals.',
  );
  if (sheet.schema === 2 && sheet.project) check(sheet.project === ref.project, 'Different project.');
  if (sheet.durationMs !== undefined)
    check(
      sheet.durationMs === ref.durationMs && sheet.firstPictureMs === ref.firstPictureMs,
      'Picture timing changed.',
    );
  const existing = await records(ctx.library, 'list');
  const pending = [],
    ids = new Set();
  for (const { info: t, blob, duration } of tracks) {
    check(
      typeof t.id === 'string' &&
        /^[\w-]{1,80}$/.test(t.id) &&
        !['studio', 'original'].includes(t.id) &&
        !ids.has(t.id),
      'Invalid or repeated track ID.',
    );
    ids.add(t.id);
    check(
      typeof t.name === 'string' &&
        t.name.length <= 96 &&
        typeof t.actor === 'string' &&
        t.actor.length <= 64 &&
        Number.isFinite(t.gain) &&
        t.gain >= 0 &&
        t.gain <= 1 &&
        validOffset(t.kind, t.offset, ref.durationMs) &&
        Number.isSafeInteger(t.created) &&
        typeof t.enabled === 'boolean',
      'Invalid timing sheet entry.',
    );
    if (t.kind === 'take') {
      const cue = ctx.item.rows.find((q) => q.id === t.cue);
      if (!same || t.cueBinding)
        check(
          t.cueBinding && t.cueBinding === ctx.item.cueBindings?.[t.cue],
          'The line or speaker changed. Recheck this cue in the original edition.',
        );
      check(
        cue && cue.in === t.at && cue.out === t.out &&
          t.at + t.offset < ref.durationMs && t.at + t.offset + duration > 0,
        'Cue changed or missing. Review ' + t.cue + ' before restoring.',
      );
    } else check(!t.cue && t.at === 0 && t.out === 0 && !t.enabled, 'Invalid mix timing.');
    const track = {
      id: t.id,
      created: t.created,
      name: t.name,
      kind: t.kind,
      cue: t.cue,
      cueBinding: ctx.item.cueBindings?.[t.cue],
      actor: t.actor,
      at: t.at,
      out: t.out,
      offset: t.offset,
      gain: t.gain,
      enabled: t.enabled,
      blob,
      duration,
      context: ref,
    };
    if (t.edges && Number.isFinite(t.edges.first) && Number.isFinite(t.edges.last))
      track.edges = { first: t.edges.first, last: t.edges.last };
    const old = existing.find((x) => x.id === t.id);
    if (old) {
      const keys = ['kind', 'name', 'actor', 'cue', 'at', 'out', 'offset', 'gain', 'enabled'];
      check(
        keys.every((k) => old[k] === track[k]) &&
          old.blob.size === blob.size &&
          JSON.stringify(await fingerprints(old.blob)) === JSON.stringify(await fingerprints(blob)),
        'A different version of ' + t.name + ' exists. Back it up before reconciling.',
      );
    } else pending.push(track);
  }
  check(sound.current(ctx), 'Cut changed. No restore was started.');
  const saved = pending.length
    ? await records(ctx.library, 'restore', pending, () => sound.current(ctx))
    : existing;
  if (sound.current(ctx)) {
    sound.tracks = saved;
    sound.buffers.clear();
    await sound.activate('original');
  }
  return pending.length;
}

export async function exportAudio(ref, tracks, sheet, status, button) {
  button.disabled = true;
  try {
    status.textContent = 'Verifying audio for export…';
    const data = await makeArchive(ref, tracks, sheet);
    const name = ref.key + '-' + ref.revision.slice(0, 8);
    if (sheet) saveJSON(name + '.voices.json', data);
    else saveFile(name + '.rsv', data);
    status.textContent = 'Export prepared. Check the download before closing.';
  } catch (e) {
    status.textContent = e.message;
  } finally {
    button.disabled = false;
  }
}

export function restoreDialog(sound) {
  sound.p.pause();
  const ctx = sound.context(),
    files = input('', 'file'),
    migrate = input('', 'checkbox'),
    entries = E('div', 'stack');
  files.multiple = true;
  const msg = hint(
    'Select a Studio backup (.rsv) or select a timing sheet and all its original audio files together.',
  );
  msg.setAttribute('role', 'status');
  const run = async (action, selected) => {
    if (!files.files.length) {
      msg.textContent = 'Choose a backup first.';
      return;
    }
    if (files.disabled) return;
    files.disabled = migrate.disabled = submit.disabled = inspect.disabled = true;
    busy(true);
    try {
      msg.textContent = 'Checking track contents and cue timing…';
      const backup = selected || (await decode(files.files));
      if (!files.isConnected || !sound.current(ctx)) return;
      if (action === 'inspect') {
        entries.replaceChildren();
        const { sheet, tracks } = backup;
        msg.textContent =
          'Files found · ' +
          tracks.length +
          '. Save an original or restore one track with the same edition and cue checks as the full backup.';
        for (const track of tracks) {
          const { info, blob } = track;
          const label = (info.cue || 'Mix') + ' · ' + info.name + ' · ' + String(info.id).slice(0, 8);
          const original = btn(
            'Save original',
            () => saveFile(audioName(sheet.key, { ...info, blob }), blob),
            'link',
          );
          original.setAttribute('aria-label', 'Save original · ' + label);
          const single = btn(
            'Restore this track',
            () => run('restore', { sheet, tracks: [track] }),
            'control',
          );
          single.setAttribute('aria-label', 'Restore this track · ' + label);
          entries.append(section(label, row(original, single)));
        }
        return;
      }
      const n = await restoreTracks(sound, ctx, backup, migrate.checked);
      if (submit.isConnected) close();
      toast(n ? 'Restored ' + n + (n === 1 ? ' audio track.' : ' audio tracks.') : 'Audio already present.');
    } catch (err) {
      msg.textContent = err.message;
    } finally {
      files.disabled = migrate.disabled = submit.disabled = inspect.disabled = false;
      busy(false);
    }
  };
  const submit = btn('Restore audio', () => run('restore'), 'primary'),
    inspect = btn('Inspect backup', () => run('inspect'), 'control');
  files.onchange = () => {
    entries.replaceChildren();
    msg.textContent = 'Restore all tracks, or inspect the backup to save or restore one.';
  };
  dialog(
    'Restore audio',
    section(
      '',
      msg,
      field('Backup or timing sheet and originals', files),
      field('Allow a different edition with the same media, line, speaker and cue times', migrate),
      row(submit, inspect),
      entries,
    ),
  );
}

// Saving to the workspace is explicit. Browser-only projects retain their privacy.
const blockBytes = 1024 * 1024;
async function blockHash(blob) {
  const data = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer());
  return Array.from(new Uint8Array(data), (x) => x.toString(16).padStart(2, '0')).join('');
}

export function studioAudio(sound) {
  sound.p.pause();
  const ctx = sound.context();
  const ref = reference(sound);
  const list = E('div', 'stack');
  const status = hint('Looking for saved audio…');
  status.setAttribute('role', 'status');
  const save = btn('Save to Studio', () => run(upload), 'primary');
  const active = () => status.isConnected && sound.current(ctx);
  let working = false;
  const canSave = sound.tracks.length > 0 && sound.app.cat.savePermission !== false;
  save.disabled = true;

  async function request(suffix = '', body) {
    check(active(), 'Cut changed. Reopen Studio audio.');
    const binary = body instanceof Blob;
    const headers = { 'X-Review-Revision': ref.revision };
    const options = { headers, cache: 'no-store' };
    if (body !== undefined) {
      options.method = 'POST';
      headers['Content-Type'] = binary ? 'application/octet-stream' : 'application/json';
      options.body = binary ? body : JSON.stringify(body);
    }
    const url = new URL('./api/audio/' + encodeURIComponent(ref.key) + suffix, document.baseURI);
    const response = await fetch(url, options);
    if (!response.ok) {
      const reason = {
        403: 'Your workspace role does not allow this operation.',
        409: 'The edition changed. Reopen the cut.',
        507: 'Studio storage is low. Free space before retrying.',
      };
      throw Error(reason[response.status] || 'Audio verification or transfer failed. Keep your originals and retry.');
    }
    return suffix && !body ? response.blob() : response.json();
  }
  async function upload() {
    status.textContent = 'Checking original files…';
    const bundle = await makeArchive(ref, sound.tracks);
    check(bundle.size <= 1024 * blockBytes, 'For more than 1 GiB, use the portable audio export.');
    const block = (n) => bundle.slice(n * blockBytes, (n + 1) * blockBytes);
    const hashes = [];
    for (let i = 0; i * blockBytes < bundle.size; ++i) hashes.push(await blockHash(block(i)));
    const metadata = { bytes: bundle.size, hashes };
    const { id, missing } = await request('', { op: 'start', ...metadata });
    for (const [index, n] of missing.entries()) {
      status.textContent = 'Saving audio · ' + (index + 1) + ' of ' + missing.length;
      await request('/' + id + '/' + n, block(n));
    }
    const result = await request('', { op: 'finish', ...metadata });
    check(result.id === id, 'Check the saved version before leaving.');
    status.textContent = 'Saved and verified in Studio · ' + result.tracks + (result.tracks === 1 ? ' track' : ' tracks');
    await refresh();
  }
  async function restore(entry) {
    const blocks = [];
    for (const [i, hash] of entry.hashes.entries()) {
      status.textContent = 'Checking audio · ' + (i + 1) + ' of ' + entry.hashes.length;
      const block = await request('/' + entry.id + '/' + i);
      check((await blockHash(block)) === hash, 'The saved audio failed verification.');
      blocks.push(block);
    }
    const file = new File(blocks, 'studio.rsv', { type: 'application/octet-stream' });
    check(file.size === entry.bytes, 'Incomplete Studio save.');
    const backup = await decode([file]);
    check(active(), 'Reopen the cut before restoring.');
    const count = await restoreTracks(sound, ctx, backup, false);
    if (active()) close();
    toast(count ? 'Audio restored from Studio.' : 'Audio already present.');
  }
  async function refresh() {
    const entries = await request();
    if (!active()) return;
    list.replaceChildren();
    for (const entry of entries) {
      const label = new Date(entry.created * 1000).toLocaleString();
      const button = btn('Restore version', () => run(() => restore(entry)), 'control');
      list.append(section(label, hint(entry.author + ' · ' + entry.tracks + (entry.tracks === 1 ? ' track · ' : ' tracks · ') + entry.id.slice(0, 8)), button));
    }
    if (!entries.length) status.textContent = 'No Studio saves for this edition.';
    else if (status.textContent.startsWith('Looking')) status.textContent = 'Latest saves for this edition';
  }
  async function run(work) {
    if (working) return;
    working = true;
    save.disabled = true;
    try {
      await work();
    } catch (error) {
      status.textContent = error.message + ' Your browser copy is unchanged.';
    } finally {
      working = false;
      save.disabled = !canSave;
    }
  }
  dialog(
    'Studio audio',
    section(
      '',
      hint('Save this cut’s takes, mix and timing to the workspace. People with access can restore them. Retry interrupted saves to resume.'),
      ...(canSave ? [save] : []),
      status,
      list,
    ),
  );
  run(refresh);
}
