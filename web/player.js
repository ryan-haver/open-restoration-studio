import { $, clock, clamp, pressed, glyph, pop, option, toast, btn, E, field, el, input } from './ui.js';

export const step = (i) => (1000 * i.fps[1]) / i.fps[0];
export const timeOf = (i, frame) => i.pts + Math.round(((frame - i.start) * 1000 * i.fps[1]) / i.fps[0]);
// File positions, decoded timestamps and subtitle boundaries have different rounding rules.
const position = (i, ms) => ((ms - i.pts) * i.fps[0]) / (1000 * i.fps[1]);
const bounded = (i, f) => clamp(i.start + f, i.start, i.stop - 1);
export function frameOf(i, ms) {
  const f = position(i, ms),
    nearest = Math.round(f);
  // A user can type back the exact millisecond string just displayed by the player.
  return bounded(i, timeOf(i, i.start + nearest) === ms ? nearest : Math.floor(f));
}
export const presentedFrame = (i, ms) => bounded(i, Math.round(position(i, ms)));
export function firstAt(i, ms) {
  // Binary search the displayed clock, including its exclusive end sentinel.
  let first = i.start,
    end = i.stop;
  while (first < end) {
    const middle = Math.floor((first + end) / 2);
    if (timeOf(i, middle) < ms) first = middle + 1;
    else end = middle;
  }
  return first;
}
export function cueFrame(i, q) {
  const f = firstAt(i, q.in);
  return f < i.stop && timeOf(i, f) < q.out ? f : null;
}
export function cueAt(rows, ms) {
  let lo = 0,
    hi = rows.length;
  while (lo < hi) {
    const k = (lo + hi) >> 1;
    if (rows[k].in <= ms) lo = k + 1;
    else hi = k;
  }
  return lo && ms < rows[lo - 1].out ? lo - 1 : -1;
}
const loadImage = (url) =>
  new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = reject;
    image.src = url;
  });
export class Player {
  constructor(onChange, refresh) {
    this.notify = onChange;
    this.refresh = refresh;
    this.film = $('film');
    this.canvas = $('image');
    this.box = $('picture');
    this.notes = [];
    this.item = null;
    this.compare = 'off';
    this.wipe = 50;
    this.cc = 'English';
    this.rate = 1;
    this.epoch = 0;
    this.plateSeq = 0;
    this.serial = 0;
    this.zoom = 1;
    this.loop = null;
    this.masterVolume = 0.8;
    this.cache = new Map();
    this.sound = null;
    this.active = -1;
    this.film.volume = this.masterVolume;
    this.controls();
    this.events();
    this.resize = new ResizeObserver(() => this.layout());
    this.resize.observe($('screen'));
    this.resize.observe($('scrub'));
  }
  get ms() {
    return this.item ? timeOf(this.item, this.frame) : 0;
  }
  get q() {
    return this.item?.rows[this.active];
  }
  get local() {
    return this.frame - this.item.start;
  }
  get codes() {
    return this.compare === 'off' ? [this.b] : [this.a, this.b];
  }
  get shot() {
    return this.item.shots.findLast(([f]) => f <= this.local)?.[1] || 0;
  }
  get center() {
    return this.item.pts + this.local * step(this.item) + 0.3 * step(this.item);
  }
  get running() {
    return !this.film.paused && !this.film.ended;
  }
  async open(item, frame, version) {
    this.pause();
    this.buffering = false;
    this.serial++;
    this.loop = null;
    this.cache.clear();
    this.plateSeq++;
    this.epoch++;
    this.item = item;
    this.frame = clamp(frame, item.start, item.stop - 1);
    this.active = -1;
    this.exact = null;
    this.b = Object.hasOwn(item.variants, version) ? version : item.primary;
    this.a = Object.keys(item.variants).find((k) => k !== this.b);
    this.compare = 'off';
    this.pan = [0.5, 0.5];
    this.zoom = 1;
    this.ready = false;
    $('busy').hidden = false;
    $('busy').textContent = 'Opening picture…';
    this.box.hidden = true;
    $('seek').max = item.stop - item.start - 1;
    $('end').textContent = clock(item.duration, false);
    $('episode').textContent = 'EP ' + (Number(item.parent.slice(1)) || item.parent);
    $('cutTitle').textContent = item.title;
    $('details').textContent = [
      item.edition + ' · Preview',
      Number((item.fps[0] / item.fps[1]).toFixed(3)) + ' fps',
      item.aspect.join('∶'),
      item.audio,
    ].join('   ·   ');
    this.setButtons();
    this.layout();
    this.showFrame(this.frame, true);
    const v = this.film;
    v.src = './api/media/' + item.key;
    v.load();
    this.urlFrame = this.frame;
  }
  setButtons() {
    const many = !!this.a;
    $('compare').hidden = !many;
    $('variant').hidden = !many;
    $('variantTitle').textContent = this.item.variants[this.b];
    pressed($('compare'), this.compare !== 'off');
    pressed($('cc'), this.cc !== 'Off');
    $('labelA').textContent = this.item.variants[this.a] || '';
    $('labelB').textContent = this.item.variants[this.b];
    $('labelA').hidden = $('labelB').hidden = this.compare === 'off';
    $('divider').hidden = this.compare !== 'wipe';
    $('below').hidden = !(this.cc === 'Below' || (this.cc !== 'Off' && this.compare === 'pair'));
    $('zoomReset').hidden = this.zoom <= 1;
    this.box.classList.toggle('zoomed', this.zoom > 1);
  }
  layout() {
    if (!this.item) return;
    const area = $('screen'),
      ratio = (this.item.aspect[0] / this.item.aspect[1]) * (this.compare === 'pair' ? 2 : 1);
    const w = Math.max(1, Math.floor(Math.min(area.clientWidth, area.clientHeight * ratio)));
    const h = Math.max(1, Math.round(w / ratio)),
      dpr = Math.min(2, devicePixelRatio || 1);
    this.box.style.width = w + 'px';
    this.box.style.height = h + 'px';
    const cw = Math.round(w * dpr),
      ch = Math.round(h * dpr);
    if (cw !== this.canvas.width || ch !== this.canvas.height) {
      this.canvas.width = cw;
      this.canvas.height = ch;
    }
    this.setWipe(this.wipe);
    this.drawWave();
    this.caption();
  }
  setWipe(value) {
    this.wipe = clamp(value, 1, 99);
    $('divider').style.left = this.wipe + '%';
    $('handle').setAttribute('aria-valuenow', Math.round(this.wipe));
    this.paint();
  }
  setCompare(mode) {
    this.compare = this.a ? mode : 'off';
    this.repaint();
  }
  swap() {
    if (!this.a) return;
    [this.a, this.b] = [this.b, this.a];
    this.repaint();
  }
  variant(k, left = false) {
    if (!Object.hasOwn(this.item.variants, k)) return;
    if (left) {
      if (this.b === k) this.b = this.a;
      this.a = k;
    } else {
      if (this.a === k) this.a = this.b;
      this.b = k;
    }
    this.repaint();
  }
  repaint() {
    this.exact = null;
    this.setButtons();
    this.layout();
    this.inspect();
    this.refresh();
  }
  zoomAt(zoom, x = 0.5, y = 0.5) {
    this.zoom = clamp(zoom, 1, 10);
    this.pan = [clamp(x, 0, 1), clamp(y, 0, 1)];
    this.setButtons();
    this.paint();
  }
  sourceAt(x, y) {
    if (this.compare === 'pair') x = (x * 2) % 1;
    const k = 1 / this.zoom;
    return [x, y].map((z, i) => clamp(this.pan[i] - k / 2, 0, 1 - k) + z * k);
  }
  paint() {
    const v = this.film;
    if (!this.item || !this.ready || v.readyState < 2 || !v.videoWidth || this.box.hidden) return;
    const c = this.canvas,
      ctx = c.getContext('2d', { alpha: false }),
      w = c.width,
      h = c.height;
    const codes = this.codes,
      grid = Object.keys(this.item.variants),
      cols = this.item.columns;
    const tw = v.videoWidth / cols,
      th = v.videoHeight / Math.ceil(grid.length / cols);
    const still = this.exact && this.exact.frame === this.frame && !this.running ? this.exact.pics : null;
    const span = 1 / this.zoom,
      [u, z] = this.pan.map((x) => clamp(x - span / 2, 0, 1 - span));
    codes.forEach((code, index) => {
      ctx.save();
      const tile = grid.indexOf(code),
        original = still?.[code],
        pair = this.compare === 'pair';
      if (this.compare === 'wipe' && index === 1) {
        const edge = Math.round((w * this.wipe) / 100);
        ctx.beginPath();
        ctx.rect(edge, 0, w - edge, h);
        ctx.clip();
      }
      const source = original || v,
        sx = original ? 0 : (tile % cols) * tw,
        sy = original ? 0 : Math.floor(tile / cols) * th;
      const sw = original ? original.naturalWidth : tw,
        sh = original ? original.naturalHeight : th;
      ctx.imageSmoothingEnabled = !this.pixels;
      ctx.drawImage(
        source,
        sx + u * sw,
        sy + z * sh,
        span * sw,
        span * sh,
        pair ? (index * w) / 2 : 0,
        0,
        pair ? w / 2 : w,
        h,
      );
      ctx.restore();
    });
    if (this.compare === 'pair') {
      ctx.fillStyle = '#15171b';
      ctx.fillRect(w / 2 - 1, 0, 2, h);
    }
  }
  async inspect() {
    const seq = ++this.plateSeq;
    if (!this.item?.exact || this.running || !this.ready || this.film.seeking) return;
    const f = this.frame,
      pics = {},
      codes = this.codes;
    try {
      await Promise.all(
        codes.map(async (code) => {
          const url = './api/frame/' + this.item.key + '/' + this.local + '/' + code;
          if (!this.cache.has(url)) {
            this.cache.set(url, loadImage(url));
            if (this.cache.size > 24) this.cache.delete(this.cache.keys().next().value);
          }
          pics[code] = await this.cache.get(url);
        }),
      );
      if (this.plateSeq !== seq || this.frame !== f || this.running) return;
      this.exact = { frame: f, pics };
      $('plateStatus').textContent = 'Lossless frame';
      this.paint();
    } catch {
      if (this.plateSeq === seq) {
        this.cache.clear();
        $('plateStatus').textContent = 'Preview only';
        toast('Inspection image unavailable. Showing the video preview.');
      }
    }
  }
  caption() {
    if (!this.item) return;
    const q = this.q,
      style = q?.style || '',
      text = q?.en || '';
    const sub = $('caption'),
      below = $('below');
    sub.classList.toggle('top', this.cc !== 'Plain' && (style === 'Lyrics' || style.startsWith('High')));
    sub.style.fontSize = (['Credits', 'Credit', 'Lyrics', 'Sign'].includes(style) ? 3.12 : 3.5) + 'cqw';
    sub.textContent = below.hidden && this.cc !== 'Off' ? text : '';
    below.textContent = below.hidden ? '' : text;
    if (sub.scrollWidth > this.box.clientWidth * 0.94 && this.box.clientWidth) {
      sub.style.fontSize =
        (parseFloat(getComputedStyle(sub).fontSize) * this.box.clientWidth * 0.94) / sub.scrollWidth + 'px';
    }
    if (!below.hidden) {
      below.style.fontSize = '';
      if (below.scrollWidth > below.clientWidth && below.clientWidth)
        below.style.fontSize =
          (parseFloat(getComputedStyle(below).fontSize) * below.clientWidth * 0.95) / below.scrollWidth +
          'px';
    }
  }
  setCC(mode) {
    this.cc = mode;
    this.setButtons();
    this.caption();
    $('cc').title = 'Subtitles · ' + mode + ' (S)';
  }
  showFrame(frame, force = false) {
    if (!this.item) return;
    frame = clamp(frame, this.item.start, this.item.stop - 1);
    const changed = frame !== this.frame || force;
    if (changed) {
      this.frame = frame;
      this.exact = null;
      $('plateStatus').textContent = 'Video preview';
      const old = this.active;
      this.active = cueAt(this.item.rows, this.ms);
      if (this.active !== old || force) this.caption();
      $('now').textContent = clock(this.ms);
      $('frame').textContent = 'F ' + frame.toLocaleString('en-US');
      $('seek').value = this.local;
      $('seek').setAttribute('aria-valuetext', clock(this.ms) + ', source frame ' + frame);
      this.drawWave();
      this.notify(old !== this.active || force);
    }
    this.paint();
  }
  seek(frame, play = false, keepLoop = false) {
    if (!this.item || !Number.isFinite(frame)) return;
    if (!keepLoop) this.loop = null;
    if (!play) this.pause();
    this.showFrame(Math.round(frame), true);
    if (this.film.readyState >= 1) {
      this.film.currentTime = this.center / 1000;
      if (play) this.play();
    } else this.urlFrame = this.frame;
  }
  seekMs(ms, play = false) {
    this.seek(frameOf(this.item, ms), play);
  }
  seekCue(q, loop = false) {
    const f = cueFrame(this.item, q);
    if (f === null) {
      toast('This subtitle has no displayed frame. Open the line to adjust its timing.');
      return false;
    }
    this.loop = loop ? [f, firstAt(this.item, q.out)] : null;
    this.seek(f, loop, loop);
    return true;
  }
  step(n) {
    this.seek(this.frame + n);
  }
  async play() {
    if (!this.ready) return;
    if (this.local >= this.item.stop - this.item.start - 1 && !this.loop) this.seek(this.item.start);
    try {
      if (this.local === 0 && this.film.currentTime <= this.item.pts / 1000 + 0.025 && !this.loop)
        this.film.currentTime = 0;
      await this.sound?.unlock();
      await this.film.play();
    } catch (e) {
      if (e.name !== 'AbortError') toast('Playback failed. Check the available video and audio formats.');
    }
  }
  pause() {
    this.film.pause();
    this.sound?.stopPreview();
  }
  toggle() {
    if (this.running) this.pause();
    else this.play();
  }
  loopCue(q) {
    return q && this.seekCue(q, true);
  }
  drawWave() {
    const i = this.item;
    if (!i) return;
    const canvas = $('wave'),
      w = canvas.clientWidth,
      h = canvas.clientHeight;
    if (w < 1 || h < 1) return;
    const dpr = Math.min(2, devicePixelRatio || 1);
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    const ctx = canvas.getContext('2d'),
      n = i.stop - i.start,
      x = (f) => (f / Math.max(1, n - 1)) * (w - 2) + 1;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    // The file can start before picture. The scrubber runs from the first
    // picture to the last frame. Keep the end of that frame in the final bar.
    const progress = x(this.local),
      peaks = i.waveform || [],
      cols = Math.ceil(w / 3),
      span = n > 1 ? (n - 1) * step(i) : i.duration - i.pts,
      timeX = (ms) => ((ms - i.pts) / span) * (w - 2) + 1;
    // review_media.peaks groups 8 kHz PCM, including one partial final bin.
    // A legacy or custom envelope can instead be uniformly sampled.
    const size = Math.max(320, Math.ceil((i.duration * 8) / 6400)),
      binMs =
        Math.ceil((i.duration * 8) / size) === peaks.length
          ? size / 8
          : i.duration / Math.max(1, peaks.length),
      at = (pixel) => (i.pts + clamp((pixel - 1) / Math.max(1, w - 2), 0, 1) * span) / binMs;
    for (let j = 0; j < cols; j++) {
      const u = Math.floor(at(j * 3)),
        v = j + 1 === cols ? peaks.length : Math.min(peaks.length, Math.ceil(at((j + 1) * 3)));
      let p = 0;
      for (let z = u; z < v; z++) p = Math.max(p, peaks[z] || 0);
      const amp = Math.max(1.5, (p * (h - 15)) / 100);
      ctx.fillStyle = j * 3 <= progress ? '#7cd5bb' : '#57616c';
      ctx.fillRect(j * 3, (h - 6 - amp) / 2, 1.9, amp);
    }
    for (const q of i.rows) {
      const left = timeX(q.in);
      ctx.fillStyle = q === this.q ? '#9ff4d6' : '#436d66';
      ctx.fillRect(left, h - 5, Math.max(0.6, timeX(q.out) - left - 1.5), 3);
    }
    for (const r of this.notes) {
      if (r.key !== i.key || r.state !== 'open') continue;
      ctx.fillStyle = '#f4b46b';
      ctx.beginPath();
      ctx.arc(x(r.frame - i.start), 5, 3, 0, 2 * Math.PI);
      ctx.fill();
    }
    ctx.fillStyle = '#f2fff9';
    ctx.fillRect(progress - 1, 1, 2, h - 2);
    ctx.beginPath();
    ctx.arc(progress, 3, 3, 0, 2 * Math.PI);
    ctx.fill();
  }
  events() {
    const v = this.film;
    const listen = (name, fn) => v.addEventListener(name, fn);
    const suspend = () => {
      this.buffering = true;
      this.sound?.stopPreview();
    };
    listen('seeking', suspend);
    listen('emptied', suspend);
    listen('loadedmetadata', () => {
      v.playbackRate = this.rate;
      v.currentTime = this.center / 1000;
    });
    listen('error', () => {
      suspend();
      this.ready = false;
      $('busy').hidden = false;
      $('busy').textContent = 'Video unavailable. Check this project’s media mount and browser codec.';
    });
    listen('waiting', () => {
      suspend();
      if (this.ready && this.running) {
        $('busy').textContent = 'Buffering…';
        $('busy').hidden = false;
      }
    });
    listen('canplay', () => {
      if (this.ready) $('busy').hidden = true;
    });
    listen('seeked', () => {
      if (!this.item || v.seeking) return;
      this.buffering = !v.paused && v.readyState < 3;
      this.ready = true;
      $('busy').hidden = true;
      this.box.hidden = false;
      const ms = v.currentTime * 1000;
      this.showFrame(frameOf(this.item, ms), true);
      this.layout();
      this.inspect();
      // The decoder can present the sought frame on the next paint. Never
      // let that repaint overwrite a newer seek, playback or a lossless plate.
      if (v.paused) {
        const generation = this.plateSeq;
        requestAnimationFrame(() => {
          if (generation === this.plateSeq && v.paused && !v.seeking && !this.exact && this.ready)
            this.paint();
        });
      }
      this.sound?.sync(true);
    });
    listen('playing', () => {
      if (!this.item || v.seeking || v.paused) return;
      this.buffering = false;
      this.exact = null;
      this.plateSeq++;
      this.serial++;
      const serial = this.serial;
      glyph($('play'), 'pause');
      $('play').setAttribute('aria-label', 'Pause');
      this.sound?.sync(true);
      const next = (now, meta) => {
        if (serial !== this.serial || v.paused) return;
        if (!v.seeking && !this.buffering && (meta || !v.requestVideoFrameCallback)) {
          const f = meta
            ? presentedFrame(this.item, meta.mediaTime * 1000)
            : frameOf(this.item, v.currentTime * 1000);
          if (this.loop && f >= this.loop[1]) this.seek(this.loop[0], true, true);
          else this.showFrame(f);
          this.sound?.tick();
        }
        if (v.requestVideoFrameCallback) v.requestVideoFrameCallback(next);
        else requestAnimationFrame(next);
      };
      next();
    });
    listen('pause', () => {
      if (!v.paused) return;
      this.serial++;
      glyph($('play'), 'play');
      $('play').setAttribute('aria-label', 'Play');
      this.sound?.stopPreview();
      if (!this.item) return;
      this.notify(true);
      // Freeze the last presented frame. currentTime can lag the composited
      // picture by a frame, particularly when the audio clock stops first.
      if (!v.seeking && this.ready && !v.ended && !this.buffering) {
        const target = this.center / 1000;
        if (Math.abs(v.currentTime - target) > 0.0005) v.currentTime = target;
        else this.inspect();
      }
    });
    listen('ended', () => {
      if (this.loop) {
        this.seek(this.loop[0], true, true);
        return;
      }
      this.showFrame(this.item.stop - 1, true);
      this.inspect();
    });
    listen('ratechange', () => this.sound?.sync(true));
    let moving;
    const showBar = () => {
      $('player').classList.remove('idle');
      clearTimeout(moving);
      if (document.fullscreenElement && this.running)
        moving = setTimeout(() => {
          if (this.running) $('player').classList.add('idle');
        }, 2600);
    };
    $('player').addEventListener('pointermove', showBar);
    listen('pause', showBar);
    listen('playing', showBar);
    document.addEventListener('fullscreenchange', () => {
      glyph($('expand'), document.fullscreenElement ? 'shrink' : 'expand');
      showBar();
      this.layout();
    });
  }
  setVolume(value) {
    this.masterVolume = clamp(value, 0, 1);
    this.film.volume = this.masterVolume;
    if (this.masterVolume) this.lastVolume = this.masterVolume;
    glyph($('volume'), this.masterVolume ? 'volume' : 'mute');
    this.sound?.volume();
  }
  mute() {
    this.setVolume(this.masterVolume ? 0 : this.lastVolume || 0.8);
  }
  controls() {
    const v = this.film;
    el('play', () => {
      this.loop = null;
      this.toggle();
    });
    el('back', () => this.step(-1));
    el('forward', () => this.step(1));
    el('variant', () =>
      pop(
        $('variant'),
        E('div', 'meta', 'Picture version'),
        ...Object.entries(this.item.variants).map(([k, label]) =>
          option(label, () => this.variant(k), this.b === k),
        ),
      ),
    );
    el('compare', () => this.setCompare(this.compare === 'off' ? 'wipe' : 'off'));
    el('zoomReset', () => {
      this.zoomAt(1);
      this.refresh();
    });
    const div = $('divider');
    const wipe = (e) => {
      const r = this.box.getBoundingClientRect();
      this.setWipe((100 * (e.clientX - r.left)) / r.width);
    };
    div.onpointerdown = (e) => {
      div.setPointerCapture(e.pointerId);
      wipe(e);
    };
    div.onpointermove = (e) => {
      if (div.hasPointerCapture(e.pointerId)) wipe(e);
    };
    $('handle').onkeydown = (e) => {
      if (['ArrowLeft', 'ArrowRight'].includes(e.key)) {
        e.stopPropagation();
        e.preventDefault();
        this.setWipe(this.wipe + (e.key === 'ArrowLeft' ? -3 : 3));
      }
    };
    const seek = $('seek');
    let resume = false;
    seek.onpointerdown = () => {
      resume = this.running;
      this.pause();
    };
    seek.oninput = () => this.seek(this.item.start + Number(seek.value));
    seek.onpointerup = () => {
      if (resume) this.play();
      resume = false;
    };
    seek.onpointermove = (e) => {
      const b = seek.getBoundingClientRect(),
        x = clamp(e.clientX - b.left, 0, b.width);
      const t = timeOf(this.item, this.item.start + Math.round((x / b.width) * Number(seek.max)));
      const ch = this.item.chapters.findLast(([ms]) => ms <= t);
      const tip = $('tip');
      tip.hidden = false;
      tip.textContent = clock(t) + (ch ? ' · ' + ch[1] : '');
      tip.style.left = clamp(x - tip.offsetWidth / 2, 0, b.width - tip.offsetWidth) + 'px';
    };
    seek.onpointerleave = () => ($('tip').hidden = true);
    let drag = null;
    const at = (e) => {
      const rect = this.box.getBoundingClientRect();
      return [(e.clientX - rect.left) / rect.width, (e.clientY - rect.top) / rect.height];
    };
    this.canvas.onpointerdown = (e) => {
      if (e.button !== 0) return;
      drag = { xy: at(e), pan: this.pan.slice(), moved: false };
      this.canvas.setPointerCapture(e.pointerId);
    };
    this.canvas.onpointermove = (e) => {
      if (!drag || this.zoom <= 1) return;
      const pos = at(e);
      const diff = pos.map((p, i) => (drag.xy[i] - p) * (!i && this.compare === 'pair' ? 2 : 1));
      if (Math.max(...diff.map(Math.abs)) < 0.008 && !drag.moved) return;
      drag.moved = true;
      const bound = 0.5 / this.zoom;
      this.pan = diff.map((v, i) => clamp(drag.pan[i] + v / this.zoom, bound, 1 - bound));
      this.paint();
    };
    this.canvas.onpointerup = (e) => {
      if (drag && !drag.moved) this.toggle();
      drag = null;
    };
    this.canvas.onpointercancel = () => (drag = null);
    this.canvas.onwheel = (e) => {
      e.preventDefault();
      const [x, y] = this.sourceAt(...at(e));
      this.zoomAt(this.zoom * (e.deltaY < 0 ? 1.25 : 0.8), x, y);
      this.refresh();
    };
    el('cc', () =>
      pop(
        $('cc'),
        E('div', 'meta', 'English subtitles'),
        ...['English', 'Below', 'Plain', 'Off'].map((x) =>
          option(
            { English: 'Authored position', Below: 'Below the picture', Plain: 'Plain bottom', Off: 'Off' }[
              x
            ],
            () => this.setCC(x),
            this.cc === x,
          ),
        ),
      ),
    );
    el('rate', () =>
      pop(
        $('rate'),
        ...[0.25, 0.5, 0.75, 1, 1.25, 1.5, 2].map((x) =>
          option(
            x + '×',
            () => {
              this.rate = x;
              v.playbackRate = x;
              $('rate').textContent = x + '×';
            },
            this.rate === x,
          ),
        ),
      ),
    );
    el('volume', () => {
      const slider = input(this.masterVolume * 100, 'range');
      slider.min = 0;
      slider.max = 100;
      slider.value = this.masterVolume * 100;
      slider.oninput = () => this.setVolume(Number(slider.value) / 100);
      pop(
        $('volume'),
        field('Volume', slider),
        option(this.masterVolume ? 'Mute' : 'Unmute', () => this.mute()),
      );
    });
    el('expand', async () => {
      try {
        if (document.fullscreenElement) await document.exitFullscreen();
        else await $('player').requestFullscreen();
      } catch {
        toast('Full screen is unavailable in this browser.');
      }
    });
  }
}
