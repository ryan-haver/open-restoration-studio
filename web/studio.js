import { mountView } from './view.js';
import {
  $,
  E,
  btn,
  clock,
  el,
  dialog,
  section,
  field,
  input,
  pop,
  option,
  close,
  dismiss,
  initUI,
  row,
  line,
  toast,
  hint,
  parseClock,
  clamp,
} from './ui.js';
import { Player, frameOf, timeOf } from './player.js';
import { Review } from './review.js';
import { Sound } from './sound.js';

class Studio {
  async api(path, body) {
    const opts =
      body === undefined
        ? {}
        : {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-Review-Revision': this.cat.revision },
            body: JSON.stringify(body),
          };
    const res = await fetch(new URL('.' + path, document.baseURI), opts);
    if (!res.ok) {
      const text = await res.text();
      throw Error(
        (res.status < 500 && text.length < 140 && text) ||
          'Unable to open this item. Check the studio and library.',
      );
    }
    return res.json();
  }
  async boot() {
    initUI();
    mountView(toast);
    $('skipPanel').onclick = (event) => {
      event.preventDefault();
      document.querySelector('#tabs button[aria-pressed=true]').focus();
    };
    try { this.noKeys = localStorage.getItem('studio.noKeys') === 'yes'; } catch { /* session only */ }
    this.cat = await this.api('/api/catalog');
    if (this.cat.protocol !== 2)
      throw Error(
        'An earlier Studio server is running. Save your work, quit the earlier version and reopen Studio.',
      );
    $('project').textContent = this.cat.name;
    if (this.cat.episode || (this.cat.desktop && location.port === '8776')) {
      const jump = document.createElement('a');
      jump.href = this.cat.episode ? '/#episode/' + this.cat.episode : 'http://127.0.0.1:8777/';
      jump.textContent = 'Projects';
      jump.title = 'Open the production desk in a new tab';
      jump.target = '_blank';
      jump.rel = 'noopener';
      jump.className = 'projects-link';
      $('top').insertBefore(jump, $('help'));
    }
    this.panel = 'subs';
    this.serial = 0;
    this.p = new Player(
      (force) => {
        this.review?.update(force);
        if (!this.p.running) this.link();
      },
      () => {
        if (this.review.panel === 'picture') this.review.pictureControls();
        this.link();
      },
    );
    this.audio = new Sound(this);
    this.p.sound = this.audio;
    this.review = new Review(this);
    this.handlers();
    window.addEventListener('hashchange', () => this.openLink().catch((e) => toast(e.message)));
    await this.openLink();
    await this.review.refreshNotes();
    this.review.drawCues();
    document.body.dataset.ready = 'true';
    const older = await this.audio.earlier().catch(() => []);
    const notes = this.cat.earlier?.length || this.cat.unlinked;
    if (notes || older.length)
      toast(
        'Earlier work stays separate. Open Export → ' +
          [notes && 'Import notes', older.length && 'Audio takes and mix'].filter(Boolean).join(' or ') +
          ' to recover it.',
      );
  }
  async openLink() {
    if (document.body.dataset.closed) return;
    if (this.audio.recording || this.audio.saving) {
      this.link();
      toast('Finish the recording before following a frame link.');
      return;
    }
    const params = new URLSearchParams(location.hash.slice(1));
    if ($('modal').open && !dismiss()) {
      this.link();
      return;
    }
    const initial = this.cat.initial;
    const target = this.cat.items.find((i) => i.key === params.get('cut'));
    const key = target?.key || initial.key,
      n = Number(params.get('f'));
    const frame = target ? (params.has('f') && Number.isInteger(n) ? n : target.start) : initial.frame;
    if (['notes', 'subs', 'picture', 'audio'].includes(params.get('panel')))
      this.review.panel = params.get('panel');
    await this.choose(key, frame, target ? params.get('v') : initial.variant);
    if (params.get('cue')) {
      const q = this.p.item.rows.find((x) => x.id === params.get('cue'));
      if (q) this.p.seekCue(q);
    }
    this.link();
  }
  link() {
    if (!this.p.item || this.p.running) return;
    const args = new URLSearchParams({
      cut: this.p.item.key,
      f: this.p.frame,
      v: this.p.b,
      panel: this.review.panel,
    });
    const url = '#' + args.toString();
    if (location.hash !== url) history.replaceState(null, '', url);
  }
  async choose(key, frame, version) {
    if (this.audio.recording || this.audio.saving) {
      toast('Finish recording before changing cuts.');
      return;
    }
    const seq = ++this.serial,
      p = this.p;
    this.p.pause();
    const item = await this.api('/api/item/' + encodeURIComponent(key));
    if (seq !== this.serial) return;
    await this.p.open(item, frame ?? item.start, version);
    const full = item.key === item.parent,
      parts = this.cat.items.some((x) => x.parent === item.key && x.key !== item.key);
    $('origin').textContent = full ? (parts ? 'Restored scenes' : 'Chapters') : 'View in episode';
    $('origin').hidden = full && !parts && !item.chapters.length;
    $('origin').onclick = () =>
      full ? (parts ? this.picker() : this.goto()) : this.choose(item.parent, p.frame);
    document.title = item.title + ' · Restoration Studio';
    this.review.reset();
    this.link();
    await this.audio.open(item);
  }
  picker() {
    const p = this.p;
    p.pause();
    const list = E('div', 'list picker');
    for (const full of this.cat.items.filter((x) => x.key === x.parent)) {
      const set = section('Episode ' + (Number(full.key.slice(1)) || full.key));
      for (const i of this.cat.items.filter((k) => k.parent === full.key)) {
        const home = i.key === i.parent,
          match = i.key === p.item.key;
        const current = p.item.parent === i.parent && p.frame >= i.start && p.frame < i.stop;
        const jump = () => {
          close();
          if (!match) this.choose(i.key, current ? p.frame : i.start);
        };
        const b = option('', jump, match),
          name = E('strong', '', i.title);
        const desc = home ? 'Full episode' : Object.keys(i.variants).length + ' versions';
        b.prepend(
          line(name, hint(desc + ' · ' + clock(i.duration - i.pts, false) + ' · ' + i.cues + ' cues')),
        );
        set.append(b);
      }
      list.append(set);
    }
    dialog(
      'Episodes and scenes',
      section('', list, hint('Switching cuts keeps the source frame when it belongs to both.')),
    );
  }
  goto() {
    const p = this.p,
      i = p.item;
    p.pause();
    const t = input(clock(p.ms)),
      f = input(p.frame, 'number'),
      msg = hint('Time is local to this file. Frame numbers follow the parent episode.');
    f.min = i.start;
    f.max = i.stop - 1;
    t.oninput = () => {
      const ms = parseClock(t.value);
      f.value = Number.isFinite(ms) && ms >= 0 && ms < i.duration ? frameOf(i, ms) : '';
    };
    f.oninput = () => {
      if (Number.isInteger(f.valueAsNumber)) t.value = clock(timeOf(i, f.valueAsNumber));
    };
    const go = () => {
      const n = f.valueAsNumber;
      if (!Number.isInteger(n) || n < i.start || n >= i.stop) {
        msg.textContent = 'Enter a frame from ' + i.start + ' through ' + (i.stop - 1) + '.';
        return;
      }
      close();
      p.seek(n);
    };
    for (const e of [t, f])
      e.onkeydown = (ev) => {
        if (ev.key === 'Enter') go();
      };
    const controls = section(
      '',
      row(field('Time · mm:ss.mmm', t), field('Source frame', f)),
      msg,
      btn('Go to frame', go, 'primary'),
    );
    const entries = i.chapters.length
      ? i.chapters
      : i.shots.map(([n, k]) => [timeOf(i, i.start + n), 'Shot ' + k]);
    if (!entries.length) {
      dialog('Go to frame', controls);
      return;
    }
    const list = E('div', 'list');
    for (const [ms, name] of entries)
      list.append(
        option(clock(ms) + '   ·   ' + name, () => {
          close();
          p.seekMs(ms);
        }),
      );
    dialog('Go to frame', controls, section(i.chapters.length ? 'Chapters' : 'Shots', list));
  }
  guide() {
    this.p.pause();
    const enabled = input('', 'checkbox');
    enabled.checked = !this.noKeys;
    enabled.onchange = () => {
      this.noKeys = !enabled.checked;
      try { localStorage.setItem('studio.noKeys', this.noKeys ? 'yes' : 'no'); } catch { /* session only */ }
    };
    const shortcuts = section('Shortcuts', field('Enable character shortcuts', enabled));
    for (const [k, t] of [
      ['Space', 'Play or pause'],
      [',   .', 'Step one frame'],
      ['←   →', 'Move five seconds'],
      ['E   G', 'Choose a cut or go to a frame'],
      ['C   A', 'Compare or swap pictures'],
      ['S   M', 'Cycle subtitles or mute'],
      ['N   /', 'Add a note or search English'],
      ['[   ]', 'Previous or next matching line in Subtitles'],
      ['F', 'Full screen'],
    ]) {
      shortcuts.append(row(E('kbd', '', k), hint(t)));
    }
    dialog(
      'Review guide',
      section(
        'Start with the picture',
        hint(
          'Easy shows panel guidance. Advanced adds cue navigation, looping and a larger waveform. Choose an episode or scene at the top. Drag the timeline to scrub. Scroll over the picture to zoom, then drag to pan. Choose Picture for side by side or a marked detail. A paused lossless image is a display-size inspection plate.',
        ),
        hint(
          'Select a subtitle to seek. Amber dots mark listening questions. Review cue saves a suggestion against the source frame. Green dots mark your open notes. Use Audio to audition a voice take or a timed mix.',
        ),
      ),
      shortcuts,
      section(
        'Your work',
        hint(
          'Notes are stored in this studio. Audio stays in this browser until you save it to Studio or export it. Keep a separate backup. A resolved note does not approve a master.',
        ),
        hint(
          'Playback uses review copies. Confirm the original sound, subtitle styling, and final delivered files separately.',
        ),
      ),
    );
    if (this.cat.desktop)
      $('content').append(
        section(
          '',
          btn(
            'Quit local studio',
            () => {
              dialog(
                'Close the local server?',
                section(
                  '',
                  hint(
                    'Playback will stop in every tab using this desktop session. Saved notes remain available when you open Studio again.',
                  ),
                  row(
                    btn('Cancel', close),
                    btn(
                      'Close studio',
                      async () => {
                        await this.api('/api/quit', {});
                        this.p.resize.disconnect();
                        this.p.plateSeq++;
                        this.p.serial++;
                        this.p.ready = false;
                        this.p.item = null;
                        this.audio.dispose();
                        this.p.film.removeAttribute('src');
                        this.p.film.load();
                        close();
                        document.body.dataset.closed = 'true';
                        document.body.replaceChildren(
                          section('Studio closed', hint('Reopen the desktop launcher to continue.')),
                        );
                        document.body.style.padding = '40px';
                      },
                      'primary',
                    ),
                  ),
                ),
              );
            },
            'control',
          ),
        ),
      );
  }
  async importNotes() {
    this.review.load();
  }
  handlers() {
    el('cut', () => this.picker());
    el('help', () => this.guide());
    el('position', () => this.goto());
    el('frame', () => this.goto());
    el('loadNotes', () => this.importNotes());
    el('export', () =>
      pop(
        $('export'),
        E('div', 'meta', 'Project'),
        option('Notes and history · JSON', () => this.review.export()),
        option('Import notes', () => this.importNotes()),
        E('div', 'meta', 'Current cut'),
        option('English subtitles · SRT', () => this.review.exportSRT()),
        option('Audio takes and mix', () => this.audio.exportDialog()),
        option('Copy frame link', async () => {
          this.p.pause();
          this.link();
          try {
            await navigator.clipboard.writeText(location.href);
            toast('Private frame link copied');
          } catch {
            const link = input(location.href);
            dialog('Private frame link', section('', field('Link', link)));
            link.select();
          }
        }),
      ),
    );
    window.addEventListener('keydown', (e) => {
      if (document.body.dataset.closed) return;
      if (
        $('modal').open ||
        $('menu').matches(':popover-open') ||
        e.ctrlKey ||
        e.altKey ||
        e.metaKey ||
        e.defaultPrevented ||
        e.isComposing ||
        e.target.isContentEditable ||
        e.target.closest('input,textarea,select,audio,video,summary,[role=slider]') ||
        (e.key === ' ' && e.target.closest('button,a,[role=button]'))
      )
        return;
      const k = e.key.toLowerCase(),
        p = this.p;
      if (!p.item || this.audio.recording || (this.noKeys && k.length === 1 && k !== ' ')) return;
      if ((k === '[' || k === ']') && this.review.panel === 'subs' && !document.fullscreenElement) {
        e.preventDefault();
        this.review.moveCue(k === '[' ? -1 : 1);
        return;
      }
      if (
        document.fullscreenElement &&
        ![' ', 'f', ',', '.', 'arrowleft', 'arrowright', 'm', 's', 'a', 'c'].includes(k)
      )
        return;
      const cmd = {
        ' ': () => {
          $('play').click();
        },
        ',': () => p.step(-1),
        '.': () => p.step(1),
        arrowleft: () => p.seekMs(p.ms - 5000),
        arrowright: () => p.seekMs(p.ms + 5000),
        s: () => p.setCC({ English: 'Below', Plain: 'Off', Below: 'Off', Off: 'English' }[p.cc]),
        f: () => $('expand').click(),
        n: () => this.review.add({ subs: 'subtitle', audio: 'audio', picture: 'picture' }[this.review.panel]),
        '?': () => this.guide(),
        c: () => {
          if (p.a) $('compare').click();
        },
        a: () => p.swap(),
        e: () => this.picker(),
        g: () => this.goto(),
        '/': () => {
          this.review.setPanel('subs');
          $('search').focus();
        },
        m: () => p.mute(),
      };
      if (cmd[k]) {
        e.preventDefault();
        cmd[k]();
      }
    });
    window.addEventListener('pagehide', () => this.audio.dispose());
  }
}
const studio = new Studio();
studio.boot().catch((e) => {
  console.error(e);
  $('busy').hidden = false;
  $('busy').textContent = 'Could not open the review project. ' + e.message;
});
