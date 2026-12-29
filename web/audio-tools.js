// IndexedDB v1 used the take UUID alone. Keep existing keys when editing old
// takes. New keys include the edition and cut so restoring another edition
// can never replace an original. UI and timing sheets see the logical ID.
function unpack({ localId, ...row }) {
  return localId ? { ...row, id: localId } : row;
}

export async function records(library, task, payload, current = () => true) {
  const db = await new Promise((resolve, reject) => {
    const op = indexedDB.open('restoration-studio-voices', 1);
    op.onupgradeneeded = () =>
      op.result.createObjectStore('tracks', { keyPath: 'id' }).createIndex('library', 'library');
    op.onerror = () => reject(op.error);
    op.onsuccess = () => resolve(op.result);
  });
  try {
    return await new Promise((resolve, reject) => {
      const write = ['save', 'delete', 'restore'].includes(task);
      const tx = db.transaction('tracks', write ? 'readwrite' : 'readonly');
      const store = tx.objectStore('tracks'),
        index = store.index('library');
      let result = [],
        failure;
      tx.oncomplete = () => resolve(result);
      tx.onabort = () => reject(failure || tx.error || Error('Audio update cancelled.'));
      if (task === 'libraries') {
        const keys = index.openKeyCursor(null, 'nextunique');
        keys.onsuccess = () => {
          const cursor = keys.result;
          if (cursor) {
            result.push(cursor.key);
            cursor.continue();
          }
        };
        return;
      }
      const read = index.getAll(library);
      read.onsuccess = () => {
        try {
          if (write && !current()) throw Error('Cut or dialog changed. No update made.');
          const keys = new Map(read.result.map((t) => [t.localId || t.id, t.id]));
          const rows = new Map(read.result.map(unpack).map((t) => [t.id, t]));
          const put = (t) => {
            const id = keys.get(t.id) || library + '/' + t.id;
            store.put({ ...t, library, localId: t.id, id });
            rows.set(t.id, { ...t, library });
          };
          if (task === 'delete') {
            if (!keys.has(payload)) throw Error('This track is already absent.');
            store.delete(keys.get(payload));
            rows.delete(payload);
          } else if (task === 'save') {
            if (payload.library && payload.library !== library) throw Error('Wrong edition for this take.');
            if (payload.kind === 'take' && payload.enabled) {
              for (const t of rows.values()) {
                if (t.id !== payload.id && t.enabled && t.cue === payload.cue) put({ ...t, enabled: false });
              }
            }
            put(payload);
          } else if (task === 'restore') {
            for (const t of payload) {
              if (rows.has(t.id)) throw Error('Tracks changed during restore. Reopen Audio and retry.');
              if (t.enabled && [...rows.values()].some((x) => x.enabled && t.cue === x.cue))
                throw Error('A take is already selected for ' + t.cue + '. Deselect it first.');
              put(t);
            }
          } else if (task !== 'list') throw Error('Unsupported audio action.');
          result = [...rows.values()].sort((a, b) => b.created - a.created);
        } catch (e) {
          failure = e;
          tx.abort();
        }
      };
    });
  } finally {
    db.close();
  }
}

export async function audioDuration(blob, kind) {
  const max = kind === 'mix' ? 1100 : 32;
  if (!blob || !blob.size || blob.size > max * 1024 * 1024)
    throw Error('Select an audio file between 1 byte and ' + max + ' MiB.');
  const url = URL.createObjectURL(blob),
    audio = new Audio();
  try {
    const ms = await new Promise((resolve, reject) => {
      audio.onloadedmetadata = () => resolve(Math.round(audio.duration * 1000));
      audio.onerror = () => reject(Error('Choose audio this browser can play.'));
      audio.preload = 'metadata';
      audio.src = url;
    });
    if (!Number.isFinite(ms) || ms < 60) throw Error('Unknown or empty audio duration.');
    if (kind === 'take' && ms > 60000) throw Error('A cue take must be at most 60 seconds.');
    return ms;
  } finally {
    audio.removeAttribute('src');
    audio.load();
    URL.revokeObjectURL(url);
  }
}

export function wav(samples, rate) {
  const b = new ArrayBuffer(44 + samples.length * 2),
    v = new DataView(b);
  const text = (i, t) => {
    for (let k = 0; k < t.length; k++) v.setUint8(i + k, t.charCodeAt(k));
  };
  const u32 = (i, n) => v.setUint32(i, n, true),
    u16 = (i, n) => v.setUint16(i, n, true);
  text(0, 'RIFF');
  u32(4, b.byteLength - 8);
  text(8, 'WAVE');
  text(12, 'fmt ');
  u32(16, 16);
  u16(20, 1);
  u16(22, 1);
  u32(24, rate);
  u32(28, rate * 2);
  u16(32, 2);
  u16(34, 16);
  text(36, 'data');
  u32(40, samples.length * 2);
  for (let n = 0; n < samples.length; n++)
    v.setInt16(44 + n * 2, Math.round(Math.max(-1, Math.min(1, samples[n])) * 32767), true);
  return new Blob([b], { type: 'audio/wav' });
}

// Coarse first-voice suggestion. Ignore an isolated noisy window and retain the original samples.
export function voiceEdges(buffer) {
  const rate = buffer.sampleRate,
    hop = Math.round(rate * 0.01),
    levels = [];
  for (let off = 0; off < buffer.length; off += hop) {
    let sum = 0;
    for (let ch = 0; ch < buffer.numberOfChannels; ch++) {
      const s = buffer.getChannelData(ch);
      for (let j = off; j < Math.min(s.length, off + hop); j++) sum += s[j] * s[j];
    }
    levels.push(Math.sqrt(sum / (hop * buffer.numberOfChannels)));
  }
  const peaks = [...levels].sort((a, b) => a - b);
  const noise = peaks[Math.floor(peaks.length * 0.1)] || 0,
    peak = peaks.at(-1) || 0;
  if (peak < 0.003 || peak < noise * 1.8) return null;
  const min = Math.max(0.002, Math.min(noise * 3, peak * 0.14), peak * 0.045);
  const a = levels.findIndex((x, i) => x >= min && levels[i + 1] >= min && levels[i + 2] >= min);
  const b = levels.findLastIndex((x, i) => x >= min && levels[i - 1] >= min && levels[i - 2] >= min);
  return a < 0 || b < a ? null : { first: a * 10, last: (b + 1) * 10 };
}

export function validOffset(kind, offset, ms) {
  return Number.isInteger(offset) && offset <= ms &&
    offset >= (kind === 'take' ? -Math.max(ms, 60000) : -ms);
}

// Inspect only the discarded samples. An onset estimate can miss the end
// of a quiet phrase, and continuous speech can have no estimated edges.
export function checkCut(buffer, take, length) {
  const start = Math.round((take.at + take.offset) * buffer.sampleRate / 1000);
  const end = start + buffer.length;
  const label = 'Cue ' + take.cue + ' · ';
  if (start >= length || end <= 0) throw Error(label + 'Take outside this program. Adjust its offset.');
  for (let ch = 0; ch < buffer.numberOfChannels; ch++) {
    const pcm = buffer.getChannelData(ch);
    for (const clipped of [pcm.subarray(0, Math.max(0, -start)), pcm.subarray(length - start)]) {
      if (clipped.some(value => Math.abs(value) >= 0.002))
        throw Error(label + 'Audio extends beyond the program. Adjust timing or trim the original before exporting.');
    }
  }
}

export async function voiceStem(tracks, ms) {
  const rate = 48000,
    n = Math.ceil((ms * rate) / 1000);
  if (n > 120000000) throw Error('Export in shorter sections for this browser.');
  const ctx = new OfflineAudioContext(1, n, rate);
  for (const t of tracks) {
    const decoded = await ctx.decodeAudioData(await t.blob.arrayBuffer());
    const start = t.at + t.offset;
    checkCut(decoded, t, n);
    const source = ctx.createBufferSource(),
      gain = ctx.createGain();
    source.buffer = decoded;
    gain.gain.value = t.gain;
    source.connect(gain).connect(ctx.destination);
    source.start(Math.max(0, start / 1000), Math.max(0, -start / 1000));
  }
  const samples = (await ctx.startRendering()).getChannelData(0);
  for (const v of samples)
    if (Math.abs(v) > 1) throw Error('Mix would clip. Lower the take levels and retry.');
  return wav(samples, rate);
}

export async function recordPCM() {
  if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode)
    throw Error('Recording needs a microphone and HTTPS or localhost.');
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false },
    video: false,
  });
  let ctx;
  const end = () => {
    stream.getTracks().forEach((t) => t.stop());
    ctx?.close().catch(() => {});
  };
  try {
    ctx = new AudioContext({ sampleRate: 48000 });
    await ctx.audioWorklet.addModule('recorder.js');
    await ctx.resume();
    const node = new AudioWorkletNode(ctx, 'take-recorder'),
      inlet = ctx.createMediaStreamSource(stream);
    const parts = [];
    let length = 0;
    node.port.onmessage = ({ data }) => {
      parts.push(data);
      length += data.length;
    };
    // The worklet outputs silence. It never routes microphone sound to the speakers.
    inlet.connect(node).connect(ctx.destination);
    const finish = () => {
      node.disconnect();
      inlet.disconnect();
      end();
      if (length < ctx.sampleRate * 0.12) throw Error('Recording was too short. Try again.');
      const samples = new Float32Array(length);
      let off = 0;
      for (const p of parts) {
        samples.set(p, off);
        off += p.length;
      }
      return wav(samples, ctx.sampleRate);
    };
    finish.reset = () => {
      parts.length = 0;
      length = 0;
    };
    return finish;
  } catch (e) {
    end();
    throw e;
  }
}
