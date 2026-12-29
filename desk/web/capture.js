import { roll, cueIndicator, stopRehearsal } from './adr.js';
// Private, origin-bound recovery until the server accepts the original WAV.
// A browser copy is a safety net only. Production always uses a hashed server asset.
import { $, state, h, button, select, showError, toast, running } from './ui.js';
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
  await uploadTake(new File([r.wav], r.name, { type: r.wav.type }), 'take', r.cue);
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
// Keep device IDs in the active tab only. Never send them with the take.
let devices = {}, chosen = '';
export function inputPanel() {
  return `<details class="stack small" ${chosen ? 'open' : ''}><summary>Recording input</summary>
    ${select('Microphone', 'microphone', { '': 'System default', ...devices }, chosen)}
    ${button('Find microphones', 'findInputs', '', 'tight')}
    <small>Device names may appear only after granting microphone access. Check the input level and listen to a test take before recording the session.</small>
  </details>
  <div id="inputLevel" hidden><label>Input peak <meter id="inputMeter" min="-60" max="0" low="-36" high="-3" optimum="-12" value="-60"></meter></label>
  <span id="inputPeak"></span></div>`;
}
async function findInputs() {
  if (!navigator.mediaDevices?.enumerateDevices) throw Error('Choose a microphone in browser settings.');
  const input = $('[name=microphone]');
  const available = await navigator.mediaDevices.enumerateDevices();
  if (!input?.isConnected) return;
  const choices = available.filter((d) => d.kind === 'audioinput' && d.deviceId && d.deviceId !== 'default');
  devices = Object.fromEntries(choices.map((d, i) => [d.deviceId, d.label || 'Microphone ' + (i + 1)]));
  if (chosen && !Object.hasOwn(devices, chosen)) {
    devices[chosen] = 'Unavailable · choose another microphone';
  }
  input.replaceChildren(new Option('System default', ''));
  for (const [id, label] of Object.entries(devices)) input.add(new Option(label, id));
  input.value = chosen;
  toast(choices.length ? 'Choose a microphone for this tab.' : 'Use the system default or allow access and try again.');
}

function disable(yes) {
  document.body.toggleAttribute('data-recording', yes);
  if ($('[name=microphone]')) $('[name=microphone]').disabled = yes;
  if ($('#inputLevel')) $('#inputLevel').hidden = !yes;
  if ($('#inputMeter')) $('#inputMeter').value = -60;
  if ($('#inputPeak')) $('#inputPeak').textContent = '';
  if ($('#startMic')) $('#startMic').hidden = yes;
  if ($('#stopMic')) {
    $('#stopMic').hidden = !yes;
    $('#stopMic').textContent = yes ? 'Cancel microphone' : 'Stop & save';
  }
  for (const input of document.querySelectorAll('[name=preRoll],[name=postRoll],[name=punchOut],#allowMic,#takeInput'))
    input.disabled = yes;
  if ($('#voiceDuration')) $('#voiceDuration').textContent = yes ? 'Opening microphone…' : '';
}
function release(m) {
  m.events.abort();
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
async function start(id, cancelPreview) {
  if (active || busy || running()) throw Error('Wait for the current task to finish before recording.');
  if (!$('#allowMic')?.checked) throw Error('Confirm permission to record this performer.');
  if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode || !isSecureContext)
    throw Error('Record on localhost or a trusted HTTPS connection, or import your studio WAV.');
  const row = state.ep.draft.cues.find((x) => x.id === id);
  if (!row || state.ep.draft.cast[row.speaker]?.kind !== 'actor')
    throw Error('Choose an approved actor for this line.');
  cancelPreview();
  stopRehearsal();
  const bounds = roll(row);
  const m = { opening:true, events:new AbortController(), owner: slot(), v: $('#actorVideo'), buffers: [], count: 0, row, peak: 0, clipped: false };
  active = m;
  disable(true);
  try {
    m.muted = m.v?.muted;
    m.ctx = new AudioContext({ sampleRate: 48000 });
    await m.ctx.resume();
    if (active !== m) return;
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        ...(chosen ? { deviceId: { exact: chosen } } : {}),
        channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false,
      },
    });
    if (active !== m) {
      stream.getTracks().forEach(t => t.stop());
      return;
    }
    m.stream = stream;
    if (!m.ctx.audioWorklet || m.ctx.sampleRate !== 48000 || m.owner !== slot() || !$('#stopMic'))
      throw Error('Open the original episode in a 48 kHz capable browser.');
    await m.ctx.audioWorklet.addModule('/ui/recorder.js');
    if (active !== m) return;
    m.node = new AudioWorkletNode(m.ctx, 'take-recorder', { channelCount: 1, channelCountMode: 'explicit' });
    m.src = m.ctx.createMediaStreamSource(m.stream);
    m.node.port.onmessage = ({ data }) => {
      if (active !== m || !(data instanceof Float32Array)) return;
      const block = data.subarray(0, Math.min(data.length, 48000 * 119 - m.count));
      if (block.length) {
        for (const sample of block) m.peak = Math.max(m.peak, Math.abs(sample));
        if (m.peak >= 0.999) m.clipped = true;
        m.count += block.length;
        m.buffers.push(block);
      }
    };
    const zero = m.ctx.createGain();
    zero.gain.value = 0;
    m.src.connect(m.node).connect(zero).connect(m.ctx.destination);
    m.stream.getAudioTracks()[0].onended = () => {
      if (active === m) {
        m.interrupted = true;
        finish().catch(showError);
      }
    };
    m.opening = false;
    $('#stopMic').textContent = 'Stop & save';
    const interrupted = () => {
      if (active !== m || !bounds.punch) return;
      m.interrupted = true;
      finish().catch(showError);
    };
    let lastProgress = performance.now(), position = bounds.start / 1000;
    m.timer = setInterval(() => {
      if (active !== m) return;
      if (bounds.punch) {
        if (m.v && !m.v.seeking && m.v.currentTime > position) {
          position = m.v.currentTime;
          lastProgress = performance.now();
        } else if (performance.now() - lastProgress >= 3000) {
          interrupted();
          return;
        }
      }
      if ($('#voiceDuration'))
        $('#voiceDuration').textContent = 'Recording · ' + (m.count / 48000).toFixed(1) + ' s';
      const db = Math.max(-60, 20 * Math.log10(m.peak));
      m.peak = 0;
      if ($('#inputMeter')) $('#inputMeter').value = db;
      if ($('#inputPeak'))
        $('#inputPeak').textContent = m.clipped ? 'Clipped · record at a lower level' : db.toFixed(1) + ' dBFS';
      if (m.v && !m.v.seeking) {
        const ms = m.v.currentTime*1000;
        cueIndicator(row,bounds.start,ms);
        if (bounds.punch && (ms >= bounds.end || m.v.ended)) {
          finish().catch(showError);
          return;
        }
      }
      if (m.count >= 119 * 48000) bounds.punch ? interrupted() : finish().catch(showError);
    }, 120);
    m.limit = setTimeout(() => bounds.punch ? interrupted() : finish().catch(showError), 120000);
    if (m.v) {
      m.v.muted = true;
      m.v.currentTime = bounds.start / 1000;
      m.v.play().then(() => {
        if (active !== m || !bounds.punch) return;
        for (const event of ['pause','waiting','seeking','error'])
          m.v.addEventListener(event, () => {
            if (active !== m) return;
            if (event === 'seeking' || event === 'error') return interrupted();
            if (m.v.ended || m.v.currentTime * 1000 >= bounds.end) finish().catch(showError);
            else interrupted();
          }, {signal:m.events.signal});
      }).catch(() => {
        if (bounds.punch) return interrupted();
        if (active === m) toast('Picture unavailable. Stop and check the recording before continuing.');
      });
    }
  } catch (err) {
    if (active !== m) return;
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
  if (m.opening) {
    release(m);
    toast('Microphone request cancelled. No recording started.');
    return;
  }
  busy = true;
  try {
    release(m);
    if (!m.count) throw Error('No samples recorded. Check the input device.');
    const id = m.owner + '/' + crypto.randomUUID();
    const name = 'Take-' + m.row.id.slice(0, 6) + '-' + Date.now() + '-' + ++counter +
      (m.interrupted ? '-interrupted' : '') + '.wav';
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
    if (m.interrupted) {
      toast('Recording interrupted. Check the partial WAV in Recordings to recover.');
      return;
    }
    await file(r);
  } finally {
    busy = false;
  }
}
export function initCapture({ handlers, upload }, cancelPreview) {
  uploadTake = upload;
  document.addEventListener('change', (event) => {
    if (event.target.name === 'microphone' && !active) chosen = event.target.value;
  });
  Object.assign(handlers, {
    findInputs,
    // Do not hold the general command lock during the browser permission prompt.
    recordLine: id => { start(id, cancelPreview).catch(showError); },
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
