import {
  $,
  E,
  btn,
  clock,
  section,
  field,
  input,
  saveFile,
  busy,
  select,
  dialog,
  close,
  protectDraft,
  line,
  row,
  hint,
  toast,
  clamp,
  option,
} from './ui.js';
import { records, voiceEdges, recordPCM, voiceStem, audioDuration, validOffset } from './audio-tools.js';

import { audioName, reference, restoreDialog, exportAudio, studioAudio } from './voice-archive.js';

export class Sound {
  constructor(app) {
    this.app = app;
    this.p = app.p;
    this.mode = 'original';
    this.tracks = [];
    this.sources = new Map();
    this.buffers = new Map();
    this.recording = false;
    this.epoch = 0;
    this.preview = 0;
    this.bed = null;
    this.urls = [];
    this.saving = false;
  }
  get library() {
    return this.app.cat.revision + '/' + this.item.key;
  }
  context() {
    return { item: this.item, library: this.library, epoch: this.epoch };
  }
  current(ctx) {
    return (
      ctx.item === this.item &&
      this.p.item === ctx.item &&
      ctx.epoch === this.epoch &&
      ctx.library === this.library
    );
  }
  get active() {
    return this.tracks.find((t) => t.id === this.mode);
  }
  bound(t) {
    return this.item.rows.find((q) => q.id === t.cue && q.in === t.at && q.out === t.out);
  }
  get takes() {
    return this.tracks.filter((t) => t.kind === 'take' && t.enabled && this.bound(t));
  }
  get stem() {
    return this.mode === 'studio';
  }
  get mixId() {
    if (this.stem) return this.selectionId;
    return this.active ? [this.mode,this.active.offset,this.active.gain].join(':') : 'original';
  }
  async recallMix(identity) {
    if (!identity) return false;
    if (this.mixId === identity) return true;
    const id = identity.split(':')[0];
    let mode;
    if (identity === 'original') mode = 'original';
    else if (identity.startsWith('studio-') && this.takes.length) mode = 'studio';
    else if (this.tracks.some(t => t.kind === 'mix' && t.id === id &&
             [id,t.offset,t.gain].join(':') === identity)) mode = id;
    else return false;
    await this.activate(mode);
    return this.mixId === identity;
  }
  mixName() {
    return this.stem ? 'Voice takes' : this.active?.name || this.item.audio;
  }
  async open(item) {
    const seq = ++this.epoch;
    this.preview++;
    this.stopPreview();
    this.mode = 'original';
    this.item = item;
    this.tracks = [];
    this.buffers.clear();
    this.useAudio(null);
    this.p.film.muted = false;
    try {
      const loaded = await records(this.library, 'list');
      if (seq !== this.epoch) return;
      this.tracks = loaded.sort((a, b) => b.created - a.created);
    } catch {
      toast('Browser audio storage is unavailable. The original track still works.');
    }
    if (this.app.review.panel === 'audio') this.draw();
  }
  dispose() {
    this.epoch++;
    this.preview++;
    this.stopPreview();
    this.useAudio(null);
    if (this.recordEnd) {
      try {
        this.recordEnd();
      } catch {}
      this.recordEnd = null;
    }
    for (const u of this.urls) URL.revokeObjectURL(u);
    this.urls = [];
  }
  useAudio(track) {
    if (this.bed) {
      this.streamNode?.disconnect();
      this.mixGain?.disconnect();
      this.streamNode = this.mixGain = null;
      this.bed.pause();
      this.bed.removeAttribute('src');
      this.bed.load();
      this.bed = null;
    }
    if (this.mixURL) URL.revokeObjectURL(this.mixURL);
    if (track) {
      const a = new Audio();
      this.bed = a;
      a.preservesPitch = false;
      this.mixURL = URL.createObjectURL(track.blob);
      a.onloadedmetadata = () => {
        if (this.bed === a) this.sync(true);
      };
      a.onerror = () => {
        if (this.bed === a) {
          this.activate('original');
          toast('Audio unavailable. Restored original sound.');
        }
      };
      a.preload = 'auto';
      a.src = this.mixURL;
    }
  }
  async unlock() {
    if (!this.stem && !this.bed) return;
    if (!this.ctx) {
      this.ctx = new AudioContext({ latencyHint: 'interactive' });
      this.gain = this.ctx.createGain();
      this.gain.connect(this.ctx.destination);
    }
    // Stream long mixes without decoding the whole program into memory.
    // Initialize the same low-latency output used for takes before playback.
    if (this.bed && !this.streamNode) {
      this.streamNode = this.ctx.createMediaElementSource(this.bed);
      this.mixGain = this.ctx.createGain();
      this.streamNode.connect(this.mixGain).connect(this.gain);
    }
    const seq = this.preview;
    await this.ctx.resume();
    if (seq !== this.preview) return;
    this.volume();
    if (!this.stem) return;
    for (const r of this.takes)
      if (!this.buffers.has(r.id)) {
        const decoded = await this.ctx.decodeAudioData(await r.blob.arrayBuffer());
        if (seq !== this.preview) return;
        this.buffers.set(r.id, decoded);
      }
  }
  volume() {
    if (this.gain) this.gain.gain.value = this.p.masterVolume;
    if (this.mixGain) this.mixGain.gain.value = clamp(this.active?.gain ?? 1, 0, 1);
  }
  stopPreview() {
    clearInterval(this.watch);
    this.watch = null;
    this.anchor = null;
    this.bed?.pause();
    for (const src of this.sources.values()) {
      try {
        src.stop();
      } catch {}
      src.disconnect();
    }
    this.sources.clear();
  }
  sync(restart = false) {
    const p = this.p,
      v = p.film;
    if (
      !this.item ||
      this.recording ||
      p.item !== this.item ||
      p.buffering ||
      v.seeking ||
      !p.running ||
      this.mode === 'original'
    ) {
      this.stopPreview();
      return;
    }
    const time = v.currentTime * 1000;
    if (restart) this.stopPreview();
    // A missing frame callback is possible during a network stall. Watch the
    // media clock too, independently of the browser's waiting event.
    if (!this.watch) {
      let last = v.currentTime;
      this.watch = setInterval(() => {
        if (!p.running || v.seeking || p.buffering || last === v.currentTime) this.stopPreview();
        last = v.currentTime;
      }, 38);
    }
    if (this.bed && this.active && this.streamNode && this.bed.readyState >= 1) {
      const a = this.bed,
        t = (time - this.active.offset) / 1000;
      if (t < 0 || t >= a.duration) {
        if (!a.paused) a.pause();
        return;
      }
      // A hard seek interrupts a playing stream. Match the varispeed of
      // scheduled takes, avoiding pitch processing latency at slow speeds.
      const drift = t - a.currentTime;
      if (a.playbackRate !== p.rate) a.playbackRate = p.rate;
      if (!a.seeking && (restart || Math.abs(drift) > 0.024)) a.currentTime = t;
      this.volume();
      if (p.running && a.paused)
        a.play().catch((e) => {
          if (e.name !== 'AbortError' && this.bed === a) {
            this.activate('original');
            toast('Cannot audition this file. Original sound restored.');
          }
        });
      if (!p.running) a.pause();
    }
    if (!this.stem || !this.ctx) return;
    const stamp = this.ctx.currentTime;
    if (
      this.anchor &&
      Math.abs((stamp - this.anchor.stamp) * 1000 * p.rate - (time - this.anchor.time)) > 25
    ) {
      this.sync(true);
      return;
    }
    this.anchor ||= { time, stamp };
    for (const r of this.takes) {
      const b = this.buffers.get(r.id),
        delta = (r.at + r.offset - time) / 1000;
      if (!b || delta > 1 || delta <= -b.duration || this.sources.has(r.id)) continue;
      const src = this.ctx.createBufferSource(),
        g = this.ctx.createGain();
      src.buffer = b;
      src.playbackRate.value = p.rate;
      g.gain.value = r.gain;
      src.connect(g).connect(this.gain);
      this.sources.set(r.id, src);
      src.start(this.ctx.currentTime + Math.max(0, delta / p.rate), Math.max(0, -delta));
    }
  }
  tick() {
    if (this.mode !== 'original') this.sync();
  }
  async activate(mode) {
    const seq = ++this.preview;
    this.stopPreview();
    this.mode = mode;
    this.selectionId = null;
    if (!this.active && !this.stem) this.mode = 'original';
    this.p.film.muted = this.mode !== 'original';
    this.useAudio(this.active);
    try {
      if (this.stem) {
        const selection = this.takes
          .map((t) => [t.id, t.offset, t.gain])
          .sort(([a], [b]) => a.localeCompare(b));
        const digest = await crypto.subtle.digest(
          'SHA-256',
          new TextEncoder().encode(JSON.stringify(selection)),
        );
        if (seq !== this.preview) return;
        this.selectionId =
          'studio-' + Array.from(new Uint8Array(digest), (x) => x.toString(16).padStart(2, '0')).join('');
      }
      await this.unlock();
      if (seq !== this.preview) return;
      this.sync(true);
    } catch {
      if (seq !== this.preview) return;
      this.mode = 'original';
      this.stopPreview();
      this.useAudio(null);
      this.p.film.muted = false;
      toast('Unable to decode this audio. Playing the original.');
    }
    if (this.app.review.panel === 'audio') this.draw();
    $('details').textContent = [
      this.item.edition + ' · Preview',
      Number((this.item.fps[0] / this.item.fps[1]).toFixed(3)) + ' fps',
      this.item.aspect.join('∶'),
      this.mixName(),
    ].join('   ·   ');
  }
  async store(t, ctx, pending = () => true) {
    if (!this.current(ctx)) throw Error('Cut changed. Save or import the take on the original cut.');
    const tracks = await records(ctx.library, 'save', t, () => this.current(ctx) && pending());
    if (!this.current(ctx)) return false;
    this.tracks = tracks;
    return true;
  }
  async ingest(blob, name, kind, cue, actor, pending = () => true) {
    const ctx = this.context();
    if (kind === 'take' && !ctx.item.rows.includes(cue)) throw Error('Select a subtitle on this cut.');
    const ref = reference(this);
    const duration = await audioDuration(blob, kind);
    if (!pending() || !this.current(ctx)) return null;
    const oneFrame = Math.ceil((1000 * ctx.item.fps[1]) / ctx.item.fps[0]);
    if (kind === 'mix' && Math.abs(duration - ctx.item.duration) > oneFrame)
      throw Error(
        'Mix length differs from picture by ' +
          (duration - ctx.item.duration) +
          ' ms. Conform the full mix or import dialogue as individual takes.',
      );
    const id = crypto.randomUUID(),
      track = {
        id,
        context: ref,
        created: Date.now(),
        name: name.trim().slice(0, 96) || 'Untitled',
        blob,
        kind,
        duration,
        cue: cue?.id || '',
        actor: actor?.slice(0, 64) || '',
        at: cue?.in || 0,
        out: cue?.out || 0,
        offset: 0,
        gain: 1,
        enabled: false,
      };
    if (kind === 'take') {
      if (!cue || duration > 60000) throw Error('A cue take must be at most 60 seconds.');
      const decoder = new OfflineAudioContext(1, 1, 48000);
      const decoded = await decoder.decodeAudioData(await blob.arrayBuffer());
      const edges = voiceEdges(decoded);
      track.cueBinding = ctx.item.cueBindings?.[cue.id];
      track.edges = edges;
      track.offset = edges ? -edges.first : 0;
      track.enabled = !this.takes.some((t) => t.cue === cue.id);
    }
    if (!pending() || !this.current(ctx)) return null;
    if (!(await this.store(track, ctx, pending)) || !pending()) return null;
    await this.activate(kind === 'take' ? 'studio' : id);
    return this.current(ctx) && pending() ? track : null;
  }
  fileDialog(kind) {
    this.p.pause();
    const take = kind === 'take',
      q = take ? this.p.q : null;
    if (take && !q) {
      toast('Select a subtitle before attaching a take.');
      return;
    }
    const f = input('', 'file');
    f.accept = 'audio/*,.wav,.flac,.aac,.m4a,.mp3,.ogg,.webm';
    const label = input();
    label.dataset.draft = '';
    label.maxLength = 96;
    label.placeholder = take ? 'Take name' : 'Mix name';
    const actor = input(q?.who || '');
    actor.dataset.draft = '';
    actor.maxLength = 64;
    f.onchange = () => {
      if (!label.value) label.value = f.files[0]?.name || '';
    };
    const msg = hint(
      take
        ? 'Attach a studio or authorized synthetic take to ' +
            q.id +
            '. Check the suggested first-voice alignment by ear. Maximum 60 seconds.'
        : 'Use a complete mix timed to this cut’s file clock. You can adjust the delay after import. Up to 1,100 MB.',
    );
    const submit = btn(
      'Add to this cut',
      async () => {
        submit.disabled = true;
        const seq = this.epoch;
        try {
          const t = await this.ingest(
            f.files[0],
            label.value,
            kind,
            q,
            actor.value,
            () => submit.isConnected && $('modal').open,
          );
          if (!t || seq !== this.epoch) return;
          if (take) this.settings(t);
          else {
            close();
            toast('Mix added to this browser.');
          }
        } catch (e) {
          msg.textContent = e.message;
          submit.disabled = false;
        }
      },
      'primary',
    );
    const form = section('', msg, field('Audio file', f), field(label.placeholder, label));
    if (take) form.append(field('Character or performer label', actor));
    form.append(
      hint('Files stay in this browser until you save to Studio or export them. Keep the originals separately.'),
      submit,
    );
    dialog(take ? 'Import a voice take' : 'Import a dub mix', form);
  }
  async record() {
    const q = this.p.q;
    if (!q) {
      toast('Select a subtitle first.');
      return;
    }
    this.p.pause();
    const actor = input(q.who);
    actor.maxLength = 64;
    const msg = hint(
      'Use headphones and allow the microphone when prompted. You have a three-second count-in. Stop when the line is complete.',
    );
    const control = btn(
      'Start recording',
      async () => {
        if (this.recording) {
          await finish();
          return;
        }
        control.disabled = true;
        try {
          this.recording = true;
          protectDraft();
          const token = ++this.epoch;
          actor.disabled = true;
          msg.textContent = 'Waiting for microphone permission…';
          const stop = await recordPCM();
          if (!this.recording || this.epoch !== token) {
            stop();
            return;
          }
          this.recordEnd = stop;
          let n = 3;
          msg.textContent = 'Ready in ' + n;
          control.textContent = 'Count in…';
          control.disabled = true;
          this.countdown = setInterval(() => {
            if (--n > 0) {
              msg.textContent = 'Ready in ' + n;
              return;
            }
            clearInterval(this.countdown);
            this.recordEnd.reset();
            msg.textContent = 'Recording… Read the line, then press Stop.';
            control.textContent = 'Stop';
            control.disabled = false;
            $('rec').hidden = false;
            this.safety = setTimeout(finish, 50000);
          }, 1000);
        } catch (e) {
          if (!control.isConnected) return;
          this.recording = false;
          protectDraft(false);
          actor.disabled = false;
          control.disabled = false;
          msg.textContent = e.message;
        }
      },
      'primary',
      'mic',
    );
    const reset = () => {
      clearTimeout(this.safety);
      clearInterval(this.countdown);
      this.recording = false;
      $('rec').hidden = true;
      const fn = this.recordEnd;
      this.recordEnd = null;
      return fn;
    };
    let pending;
    const recovery = E('div', 'row');
    const commit = async () => {
      if (this.saving || !pending) return;
      control.disabled = this.saving = true;
      busy(true);
      recovery.replaceChildren();
      msg.textContent = 'Saving the take…';
      try {
        const take = await this.ingest(
          pending,
          (actor.value || 'Voice') + ' · ' + q.id,
          'take',
          q,
          actor.value,
        );
        if (!take) throw Error('The active cut changed. Download this recording.');
        pending = null;
        this.settings(take);
      } catch (err) {
        const message = err.name === 'QuotaExceededError' ? 'Browser storage is full. ' : '';
        msg.textContent = message + err.message + ' The recording is still in memory.';
        control.disabled = false;
        control.textContent = 'Retry save';
        control.onclick = commit;
        recovery.append(
          btn('Download unsaved WAV', () => saveFile(q.id + '-unsaved.wav', pending), 'control', 'export'),
        );
      } finally {
        this.saving = false;
        busy(false);
      }
    };
    const finish = async () => {
      if (!this.recording) return;
      try {
        pending = reset()();
        await commit();
      } catch (e) {
        msg.textContent = e.message;
        control.disabled = false;
        actor.disabled = false;
        control.textContent = 'Start recording';
        protectDraft(false);
      }
    };
    dialog(
      'Record a voice take',
      section(
        q.id + ' · ' + clock(q.in),
        E('p', '', q.en),
        field('Character', actor),
        msg,
        control,
        recovery,
        hint('Closing this window discards an unfinished recording. Saved takes live in this browser.'),
      ),
    );
    $('modal').addEventListener(
      'close',
      () => {
        if (this.recording) {
          try {
            reset()?.();
          } catch {}
        }
      },
      { once: true },
    );
  }
  settings(track) {
    const ctx = this.context();
    const t = { ...track };
    this.p.pause();
    const take = t.kind === 'take',
      a = E('audio');
    a.controls = true;
    const url = URL.createObjectURL(t.blob);
    a.src = url;
    a.style.maxWidth = '100%';
    $('modal').addEventListener(
      'close',
      () => {
        a.pause();
        a.removeAttribute('src');
        a.load();
        URL.revokeObjectURL(url);
      },
      { once: true },
    );
    const offset = input(t.offset, 'number'),
      level = input(t.gain * 100, 'range'),
      name = input(t.name);
    name.maxLength = 96;
    level.min = 0;
    level.max = 100;
    level.value = t.gain * 100;
    const status = hint(''),
      active = input('', 'checkbox');
    active.checked = t.enabled;
    const update = () => {
      const d = offset.valueAsNumber;
      if (!validOffset(t.kind, d, this.item.duration)) {
        status.textContent =
          'Enter a whole millisecond offset. Takes allow up to 60 seconds of preroll on short cuts. If blank, ±40 ms starts from the saved delay.';
        return false;
      }
      const start = t.at + d,
        end = start + (t.edges?.last || t.duration);
      const warnings = [];
      if (start + (t.edges?.first || 0) >= this.item.duration || end <= 0) {
        status.textContent = 'This audio is outside the cut.';
        return false;
      }
      if (start < 0) warnings.push('Preroll is trimmed in preview.');
      if (take && !t.edges) warnings.push('No reliable onset. Align this take by ear.');
      if (take && end > t.out)
        warnings.push('Speech may extend ' + (end - t.out) + ' ms beyond the cue. Review the next line.');
      if (
        !take &&
        Math.abs(end - this.item.duration) > Math.ceil((1000 * this.item.fps[1]) / this.item.fps[0])
      )
        warnings.push(
          'Mix differs from the program end by ' + (end - this.item.duration) + ' ms. Check both ends.',
        );
      status.textContent =
        (take ? 'File start ' + clock(start) + ' · ' : '') + level.value + '% level. ' + warnings.join(' ');
      status.className = 'muted ' + (warnings.length ? 'warn' : '');
      return true;
    };
    offset.oninput = level.oninput = update;
    update();
    const adjust = (n) => {
      const entered = offset.valueAsNumber;
      offset.value = (Number.isFinite(entered) ? entered : track.offset) + n;
      protectDraft();
      update();
    };
    const save = btn(
      'Save and audition',
      async () => {
        if (!update()) return;
        t.name = name.value.trim() || t.name;
        t.gain = Number(level.value) / 100;
        t.offset = offset.valueAsNumber;
        t.enabled = take && active.checked;
        save.disabled = true;
        busy(true);
        try {
          if (!(await this.store(t, ctx))) return;
          close();
          await this.activate(take ? (this.takes.length ? 'studio' : 'original') : t.id);
          this.p.seekMs(Math.max(0, take ? t.at - 400 : this.p.ms), true);
        } catch (e) {
          status.textContent = e.message;
        } finally {
          busy(false);
          save.disabled = false;
        }
      },
      'primary',
    );
    const form = section(
      '',
      field('Name', name),
      a,
      field('Delay in milliseconds · positive plays later', offset),
      row(
        btn('−40 ms', () => adjust(-40)),
        btn('+40 ms', () => adjust(40)),
        btn('Reset', () => {
          offset.value = t.edges ? -t.edges.first : 0;
          protectDraft();
          update();
        }),
      ),
      field('Level', level),
      status,
    );
    if (take && !this.bound(t)) {
      save.disabled = true;
      form.append(hint('Unmatched cue. Save the original and import it on the correct cut.'));
    } else if (take)
      form.append(field('Use this take for ' + t.cue + '. Keep the other takes as alternatives.', active));
    form.append(
      row(
        save,
        btn('Save original file', () => this.download(t), 'link', 'export'),
      ),
    );
    form.dataset.draft = '';
    form.append(
      btn(
        'Remove from this browser',
        async () => {
          if (
            !this.current(ctx) ||
            !confirm('Remove “' + t.name + '” from this browser? Keep a separate copy first.')
          )
            return;
          try {
            const tracks = await records(ctx.library, 'delete', t.id);
            if (!this.current(ctx)) return;
            this.tracks = tracks;
            this.buffers.delete(t.id);
            close();
            await this.activate('original');
          } catch (err) {
            status.textContent = err.message;
          }
        },
        'link',
      ),
    );
    dialog(take ? 'Voice take · ' + t.cue : 'Dub mix', form);
  }
  download(t, key = this.item.key) {
    saveFile(audioName(key, t), t.blob);
  }
  async earlier() {
    const revisions = (await records(null, 'libraries')).filter(
      (x) => !x.startsWith(this.app.cat.revision + '/'),
    );
    return revisions;
  }
  async exportDialog() {
    this.p.pause();
    const ctx = this.context(),
      ref = reference(this),
      snapshot = this.tracks.map((t) =>
        t.kind === 'take' && this.bound(t)
          ? { ...t, cueBinding: t.cueBinding || this.item.cueBindings?.[t.cue] }
          : t,
      );
    const form = section(
      'Audio for ' + this.item.title,
      hint(
        'The voice stem contains selected takes on this file clock. It leaves space for music and effects and never includes the original soundtrack.',
      ),
    );
    const status = hint('');
    if (this.takes.length) {
      const render = btn(
        'Export voice stem · WAV',
        async () => {
          render.disabled = true;
          status.textContent = 'Rendering a 48 kHz mono preview…';
          try {
            saveFile(ref.key + '.dialogue.wav', await voiceStem(this.takes, ref.durationMs));
            status.textContent = 'Exported selected takes.';
          } catch (e) {
            status.textContent = e.message;
          } finally {
            render.disabled = false;
          }
        },
        'primary',
        'export',
      );
      form.append(render);
    }
    if (this.tracks.length) {
      form.append(
        btn(
          'Back up takes and timing',
          (e) => exportAudio(ref, snapshot, false, status, e.currentTarget),
          'control',
          'export',
        ),
        btn(
          'Save timing sheet · JSON',
          (e) => exportAudio(ref, snapshot, true, status, e.currentTarget),
          'link',
          'export',
        ),
      );
      const list = E('div', 'list');
      for (const t of this.tracks) list.append(option('Save original · ' + t.name, () => this.download(t)));
      form.append(list);
    } else
      form.append(
        btn(
          'Open Audio to add a recording',
          () => {
            close();
            this.app.review.setPanel('audio');
          },
          'primary',
        ),
      );
    form.append(
      btn('Restore audio', () => restoreDialog(this), 'control'),
      status,
    );
    dialog('Export audio', form);
    try {
      const earlier = await this.earlier();
      if (!this.current(ctx) || !form.isConnected || !earlier.length) return;
      const list = section(
        'Earlier editions',
        hint(
          'Open an edition to save its originals. Backups stay separate until you restore a verified match.',
        ),
      );
      for (const library of earlier) {
        const [revision, key] = library.split('/');
        if (!key) continue;
        const group = E('details', 'archive'),
          title = E('summary', '', key + ' · ' + revision.slice(0, 8)),
          body = E('div', 'stack');
        group.append(title, body);
        // Read blobs only for the selected edition. This path never activates,
        // relabels or migrates a take, even when the original catalog is gone.
        let turn = 0;
        group.ontoggle = async () => {
          const ticket = ++turn;
          body.replaceChildren();
          if (!group.open) return;
          body.append(hint('Reading earlier files…'));
          try {
            const rows = await records(library, 'list');
            if (!group.isConnected || ticket !== turn || !this.current(ctx)) return;
            const context = rows.find((t) => t.context?.revision === revision && t.context.key === key)
              ?.context || { key, revision };
            const message = hint('');
            body.replaceChildren(
              btn('Back up this edition', (e) => exportAudio(context, rows, false, message, e.currentTarget)),
              btn(
                'Save earlier timing sheet',
                (e) => exportAudio(context, rows, true, message, e.currentTarget),
                'link',
              ),
              message,
            );
            if (!context.binding || rows.some((t) => t.kind === 'take' && !t.cueBinding))
              body.append(
                hint(
                  'Older audio lacks comparison data. Reopen the exact catalog here and export again to transfer it. You can save originals now.',
                ),
              );
            for (const t of rows)
              body.append(
                btn(
                  'Save original · ' + (t.cue || 'Mix') + ' · ' + t.name + ' · ' + t.id.slice(0, 8),
                  () => this.download(t, key),
                  'option',
                ),
              );
          } catch (err) {
            if (ticket === turn) body.replaceChildren(hint(err.message));
          }
        };
        list.append(group);
      }
      form.append(list);
    } catch (err) {
      status.textContent = err.message;
    }
  }
  cueChanged() {
    const box = $('cueTake');
    if (!box || !this.item) return;
    box.replaceChildren();
    const q = this.p.q;
    if (q) {
      box.append(
        hint(q.id + '  ·  ' + q.who),
        E('p', '', q.en),
        row(
          btn('Record', () => this.record(), 'control', 'mic'),
          btn('Import take', () => this.fileDialog('take'), 'control', 'import'),
        ),
      );
    } else if (this.item.rows.length) {
      const next = this.item.rows.find((t) => t.in > this.p.ms) || this.item.rows.at(-1);
      box.append(
        hint('Select a subtitle or jump to a line to attach a take.'),
        btn('Go to ' + next.id, () => this.p.seekCue(next), 'control'),
      );
    } else box.append(hint('This cut has no cue list. Add a complete mix above.'));
  }
  draw() {
    if (!this.item) return;
    const box = $('sound');
    box.replaceChildren();
    const tracks = section('Playback');
    const choose = (id, label) => {
      const b = btn(label, () => this.activate(id), 'track control', this.mode === id ? 'check' : 'wave');
      b.setAttribute('aria-pressed', String(id === this.mode));
      tracks.append(b);
    };
    choose('original', this.item.audio + ' · Original');
    for (const t of this.tracks.filter((x) => x.kind === 'mix')) choose(t.id, t.name + ' · Dub');
    if (this.takes.length) choose('studio', 'Dialogue · ' + this.takes.length + ' selected takes');
    tracks.append(btn('Import dub mix', () => this.fileDialog('mix'), 'control', 'plus'));
    if (this.active)
      tracks.append(btn('Adjust delay and level', () => this.settings(this.active), 'link', 'filter'));
    const cue = E('div', 'stack');
    cue.id = 'cueTake';
    box.append(tracks, section('Voice takes', cue));
    this.cueChanged();
    const takes = this.tracks.filter((x) => x.kind === 'take');
    if (takes.length) {
      const list = section('Takes on this cut');
      for (const t of takes) {
        const b = btn(t.name, () => this.settings(t), 'jump');
        const card = E('div', 'entry');
        card.append(
          b,
          hint(
            [
              t.cue,
              !this.bound(t) ? 'Unmatched · muted' : t.enabled ? 'Selected' : 'Alternate',
              t.offset + ' ms',
            ].join(' · '),
          ),
          btn('Go to line', () => (this.bound(t) ? this.p.seekCue(this.bound(t)) : this.settings(t)), 'link'),
        );
        list.append(card);
      }
      box.append(list);
    }
    box.append(
      section(
        '',
        ...(this.app.cat.audioSaves ? [btn('Studio audio', () => studioAudio(this), 'control')] : []),
        btn('Add audio note', () => this.app.review.add('audio'), 'link', 'plus'),
        hint(
          this.app.cat.audioSaves
            ? 'New audio stays in this browser until you save it to Studio or export it.'
            : 'Export recordings before clearing browser data.',
        ),
      ),
    );
  }
}
