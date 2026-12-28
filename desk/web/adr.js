import { $, button, check, input, toast } from './ui.js';

export function direction() {
  return (
    '<details class="stack"><summary>Actor rehearsal</summary>' +
    '<small>Use headphones. Beeps play during rehearsal only. Recording uses a silent picture and visual count.</small>' +
    input('Lead in ms', 'preRoll', 3000, 'type="number" min="0" max="10000"') +
    input('Tail in ms', 'postRoll', 750, 'type="number" min="0" max="10000"') +
    check('Three rehearsal beeps', 'countBeeps') +
    check('Repeat rehearsal', 'rehearseLoop') +
    check('Stop recording after the tail', 'punchOut') +
    '<div class="actions">' +
    button('Rehearse line', 'rehearse') +
    button('Stop rehearsal', 'stopRehearsal') +
    button('Actor screen', 'actorScreen') +
    '</div></details>' +
    '<div id="streamer" hidden><progress max="1" value="0" aria-label="Cue lead"></progress> <strong></strong></div>'
  );
}

export function roll(row) {
  const read = (name) => {
    const el = $('[name=' + name + ']');
    if (!el?.value || !el.checkValidity()) throw Error('Choose a lead and tail between 0 and 10000 ms.');
    return Number(el.value);
  };
  return {
    start: Math.max(0, row.in - read('preRoll')),
    end: row.out + read('postRoll'),
    punch: $('[name=punchOut]').checked,
  };
}

export function cueIndicator(row, start, time) {
  const bar = $('#streamer');
  if (!bar) return;
  bar.hidden = false;
  bar.querySelector('progress').value =
    time >= row.in ? 1 : Math.max(0, (time - start) / Math.max(1, row.in - start));
  bar.querySelector('strong').textContent =
    time < row.in ? Math.ceil((row.in - time) / 1000) : time < row.out ? 'Speak' : 'Tail';
}

let stop = () => {};
export function stopRehearsal() {
  stop();
}

export async function rehearse(row) {
  stop();
  const v = $('#actorVideo'),
    { start, end } = roll(row);
  const beep = $('[name=countBeeps]').checked;
  if (beep && row.in - start < 3000)
    throw Error('Three beeps need three seconds of picture before the line.');
  const ctx = beep ? new AudioContext() : null;
  let raf,
    closed = false,
    last = 4;
  const muted = v.muted;
  v.pause();
  v.muted = true;
  stop = () => {
    if (closed) return;
    closed = true;
    v.removeEventListener('pause', paused);
    cancelAnimationFrame(raf);
    ctx?.close().catch(() => {});
    v.pause();
    v.muted = muted;
    if ($('#streamer')) $('#streamer').hidden = true;
    stop = () => {};
  };
  function paused() {
    if (!v.ended) stop();
  }
  const fail = () => {
    if (closed) return;
    stop();
    toast('Unable to play rehearsal.');
  };
  const begin = () => {
    last = 4;
    v.currentTime = start / 1000;
    v.play().catch(fail);
  };
  const tick = () => {
    if (closed) return;
    if (!v.isConnected || document.hidden) return stop();
    if (!v.seeking && v.readyState >= 2) {
      const time = v.currentTime * 1000;
      cueIndicator(row, start, time);
      const left = Math.ceil((row.in - time) / 1000);
      if (ctx && left > 0 && left < last) {
        const tone = ctx.createOscillator(),
          gain = ctx.createGain(),
          t = ctx.currentTime;
        tone.frequency.value = 880;
        gain.gain.setValueAtTime(0, t);
        gain.gain.linearRampToValueAtTime(0.04, t + 0.005);
        gain.gain.linearRampToValueAtTime(0, t + 0.073);
        tone.connect(gain).connect(ctx.destination);
        tone.start(t);
        tone.stop(t + 0.08);
        last = left;
      }
      if (time >= end || v.ended) {
        if (!$('[name=rehearseLoop]').checked) return stop();
        begin();
      }
    }
    raf = requestAnimationFrame(tick);
  };
  try {
    await ctx?.resume();
    if (closed) return;
    begin();
    v.addEventListener(
      'playing',
      () => {
        if (!closed) v.addEventListener('pause', paused);
      },
      { once: true },
    );
    tick();
  } catch {
    fail();
  }
}
