import { roll, cueIndicator, stopRehearsal } from './adr.js';
// Private, origin-bound recovery until the server accepts the original WAV.
// A browser copy is a safety net only. Production always uses a hashed server asset.
import { $, state, h, button, showError, toast, running } from './ui.js';
const memory = new Map();
let active = null,
  uploadTake,
  busy = false,
  counter = 0;
const dbName = 'restoration-studio.unfiled.1';
const slot = () => (state.ep ? state.desk.workspace + '/' + state.ep.id : '');
export const capturing = () => !!active || busy;
export function wave24(parts, rate) {
  const frames = parts.reduce((s, v) => s + v.length, 0);
  const data = new DataView(new ArrayBuffer(44 + frames * 3 + (frames & 1)));
  const chars = (a, s) => Array.from(s, (v, i) => data.setUint8(a + i, v.charCodeAt(0)));
  const short = (a, n) => data.setUint16(a, n, true),
    word = (a, n) => data.setUint32(a, n, true);
  chars(0, 'RIFF');
  word(4, data.byteLength - 8);
  chars(8, 'WAVEfmt ');
  word(16, 16);
  short(20, 1);
  short(22, 1);
  word(24, rate);
  word(28, rate * 3);
  short(32, 3);
  short(34, 24);
  chars(36, 'data');
  word(40, frames * 3);
  let p = 44;
  for (const chunk of parts)
    for (const f of chunk) {
      const n = Math.max(-8388608, Math.min(8388607, Math.round(f * 8388608)));
      data.setUint8(p++, n);
      data.setUint8(p++, n >> 8);
      data.setUint8(p++, n >> 16);
    }
  return new Blob([data.buffer], { type: 'audio/wav' });
}
async function local(op) {
  const db = await new Promise((done, fail) => {
    const opening = indexedDB.open(dbName, 1);
    opening.onupgradeneeded = () => opening.result.createObjectStore('recordings', { keyPath: 'id' });
    opening.onsuccess = () => done(opening.result);
    opening.onerror = () => fail(opening.error);
    opening.onblocked = () => fail(Error('Recovery storage busy.'));
  });
  try {
    return await new Promise((done, fail) => {
      const tx = db.transaction('recordings', 'readwrite');
      const req = op(tx.objectStore('recordings'));
      tx.oncomplete = () => done(req.result);
      tx.onabort = () => fail(tx.error);
    });
  } finally {
    db.close();
  }
}
function renderRecovery() {
  const box = $('#recovery');
  if (!box) return;
  const rows = Array.from(memory.values()).filter((v) => v.owner === slot());
  box.hidden = !rows.length;
  box.innerHTML = rows.length
    ? `<h3>Recordings to recover</h3><small>Save a copy before closing this browser. A failed upload stays here until you retry.</small>` +
      rows
        .map(
          (
            r,
          ) => `<article class="stack small"><p>${h(r.name)} · ${h(r.character)}</p>${!r.saved ? '<strong class="warn">Memory only. Download this recording now.</strong>' : ''}
 <div class="actions">${button('Download WAV', 'recoverFile', r.id)}${button('Retry upload', 'recoverUpload', r.id)}${button('Discard copy', 'recoverRemove', r.id, 'plain danger tight')}</div></article>`,
        )
        .join('')
    : '';
}
function item(id) {
  const r = memory.get(id);
  if (!r || r.owner !== slot()) throw Error('Reopen the recording in its own episode.');
  return r;
}
async function clear(r) {
  if (r.saved) await local((s) => s.delete(r.id));
  memory.delete(r.id);
  renderRecovery();
}
async function file(r) {
  if (slot() !== r.owner || state.panel !== 'voice')
    throw Error('Return to the recording episode and retry the saved take.');
  await uploadTake(new File([r.wav], r.name, { type: r.wav.type }), 'take');
  try {
    await clear(r);
  } catch {
    throw Error('Original accepted. A browser copy remains. Check the original before discarding the copy.');
  }
  toast('Original WAV saved. Choose the session and prepare the take.');
}
export async function loadRecovery() {
  if (!$('#recovery')) return;
  renderRecovery();
  try {
    const owner = slot(),
      ids = await local((s) => s.getAllKeys());
    for (const id of ids.filter((x) => typeof x === 'string' && x.startsWith(owner + '/'))) {
      if (memory.has(id) || slot() !== owner) continue;
      const r = await local((s) => s.get(id));
      if (r?.owner === owner && r.wav instanceof Blob) memory.set(id, r);
    }
    renderRecovery();
  } catch {
    if ($('#recordHelp'))
      $('#recordHelp').textContent =
        'Browser recovery storage unavailable. Download the WAV if an upload fails.';
  }
}
function disable(yes) {
  document.body.toggleAttribute('data-recording', yes);
  if ($('#startMic')) $('#startMic').hidden = yes;
  if ($('#stopMic')) $('#stopMic').hidden = !yes;
  if ($('#voiceDuration')) $('#voiceDuration').textContent = yes ? 'Opening microphone…' : '';
}
function release(m) {
  clearTimeout(m.limit);
  if ($('#streamer')) $('#streamer').hidden = true;
  clearInterval(m.timer);
  if (m.node) {
    m.node.port.onmessage = null;
    m.node.disconnect();
  }
  m.src?.disconnect();
  m.stream?.getTracks().forEach((t) => t.stop());
  m.ctx?.close().catch(() => {});
  if (m.v) {
    m.v.pause();
    m.v.muted = m.muted;
  }
  active = null;
  disable(false);
}
async function start(id) {
  if (active || busy || running()) throw Error('Wait for the current task to finish before recording.');
  if (!$('#allowMic')?.checked) throw Error('Confirm permission to record this performer.');
  if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode || !isSecureContext)
    throw Error('Record on localhost or a trusted HTTPS connection, or import your studio WAV.');
  const row = state.ep.draft.cues.find((x) => x.id === id);
  if (!row || state.ep.draft.cast[row.speaker]?.kind !== 'actor')
    throw Error('Choose an approved actor for this line.');
  stopRehearsal();
  const bounds = roll(row);
  const m = { owner: slot(), v: $('#actorVideo'), buffers: [], count: 0, row };
  active = m;
  disable(true);
  try {
    m.muted = m.v?.muted;
    m.ctx = new AudioContext({ sampleRate: 48000 });
    await m.ctx.resume();
    m.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false },
    });
    if (!m.ctx.audioWorklet || m.ctx.sampleRate !== 48000 || m.owner !== slot() || !$('#stopMic'))
      throw Error('Open the original episode in a 48 kHz capable browser.');
    await m.ctx.audioWorklet.addModule('/ui/recorder.js');
    m.node = new AudioWorkletNode(m.ctx, 'take-recorder', { channelCount: 1, channelCountMode: 'explicit' });
    m.src = m.ctx.createMediaStreamSource(m.stream);
    m.node.port.onmessage = ({ data }) => {
      if (active !== m || !(data instanceof Float32Array)) return;
      const block = data.subarray(0, Math.min(data.length, 48000 * 119 - m.count));
      if (block.length) {
        m.count += block.length;
        m.buffers.push(block);
      }
    };
    const zero = m.ctx.createGain();
    zero.gain.value = 0;
    m.src.connect(m.node).connect(zero).connect(m.ctx.destination);
    m.stream.getAudioTracks()[0].onended = () => {
      if (active === m) finish().catch(showError);
    };
    m.timer = setInterval(() => {
      if ($('#voiceDuration'))
        $('#voiceDuration').textContent = 'Recording · ' + (m.count / 48000).toFixed(1) + ' s';
      if (m.v && !m.v.seeking) {
        const ms = m.v.currentTime*1000;
        cueIndicator(row,bounds.start,ms);
        if (bounds.punch && (ms >= bounds.end || m.v.ended)) {
          finish().catch(showError);
          return;
        }
      }
      if (m.count >= 119 * 48000) finish().catch(showError);
    }, 120);
    m.limit = setTimeout(() => finish().catch(showError), 120000);
    if (m.v) {
      m.v.muted = true;
      m.v.currentTime = bounds.start / 1000;
      m.v.play().catch(() => {});
    }
  } catch (err) {
    release(m);
    throw Error(
      err.name === 'NotAllowedError'
        ? 'Microphone permission was declined. Import a file or allow it and try again.'
        : err.message || 'Cannot start the microphone. Import a studio recording instead.',
    );
  }
}
async function finish() {
  const m = active;
  if (!m || busy) return;
  busy = true;
  try {
    release(m);
    if (!m.count) throw Error('No samples recorded. Check the input device.');
    const id = m.owner + '/' + crypto.randomUUID();
    const name = 'Take-' + m.row.id.slice(0, 6) + '-' + Date.now() + '-' + ++counter + '.wav';
    const r = {
      id,
      name,
      owner: m.owner,
      character: m.row.speaker,
      cue: m.row.id,
      wav: wave24(m.buffers, 48000),
      saved: true,
    };
    memory.set(id, r);
    try {
      await local((s) => s.put(r));
    } catch {
      r.saved = false;
    }
    renderRecovery();
    await file(r);
  } finally {
    busy = false;
  }
}
export function initCapture({ handlers, upload }) {
  uploadTake = upload;
  Object.assign(handlers, {
    recordLine: start,
    stopLine: finish,
    recoverFile: (id) => {
      const r = item(id),
        url = URL.createObjectURL(r.wav),
        a = document.createElement('a');
      a.href = url;
      a.download = r.name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    },
    recoverUpload: (id) => file(item(id)),
    recoverRemove: (id) =>
      confirm('Discard this browser recovery copy? This cannot be undone.') && clear(item(id)),
  });
}
