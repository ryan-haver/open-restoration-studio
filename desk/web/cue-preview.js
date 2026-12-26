import { clock } from './ui.js';

// Use a separate decoder so auditioning a draft never moves the spotting
// playhead. In and out remain on the original, half-open millisecond clock.
export function bindPreview(form, src, bounds) {
  const dialog = form.closest('dialog');
  const clip = form.querySelector('#cuePreview');
  const video = clip.querySelector('video');
  const caption = clip.querySelector('.live-sub');
  const label = form.querySelector('#clipTime');
  const button = form.querySelector('[data-act=previewCue]');
  const hint = label.textContent;
  let version = 0,
    frame,
    timer;

  function stop() {
    version++;
    video.pause();
    clearTimeout(timer);
    if (frame != null) {
      if (video.cancelVideoFrameCallback) video.cancelVideoFrameCallback(frame);
      else cancelAnimationFrame(frame);
      frame = undefined;
    }
    clip.hidden = true;
    button.textContent = 'Preview cue';
    label.textContent = hint;
  }
  function toggle(row) {
    if (!clip.hidden) return stop();
    const id = ++version;
    const start = Math.max(bounds.lead, row.in - 500),
      end = Math.min(bounds.end, row.out + 500);
    const active = () => id === version && dialog.open && clip.isConnected;
    const fail = () => {
      if (!active()) return;
      stop();
      label.textContent = 'Preview unavailable. Check playback on the timeline.';
    };
    // Recheck media time after stalls. A background tab can suspend frame callbacks.
    const limit = () => {
      if (!active()) return;
      const remaining = end - video.currentTime * 1000;
      if (remaining <= 0) return stop();
      timer = setTimeout(limit, Math.max(10, remaining));
    };
    function paint(_, meta) {
      if (!active()) return;
      const ms = Math.round((meta?.mediaTime ?? video.currentTime) * 1000);
      if (ms >= end) return stop();
      const text = ms >= row.in && ms < row.out ? row.en || row.source : '';
      if (caption.textContent !== text) caption.textContent = text;
      label.textContent = clock(ms);
      frame = video.requestVideoFrameCallback
        ? video.requestVideoFrameCallback(paint)
        : requestAnimationFrame(paint);
    }
    clip.hidden = false;
    button.textContent = 'Stop preview';
    caption.textContent = '';
    video.onerror = fail;
    if (!video.hasAttribute('src')) video.src = src;
    video.currentTime = start / 1000;
    video.play().then(() => {
      if (active()) {
        paint();
        limit();
      }
    }, fail);
    clip.scrollIntoView({ block: 'nearest' });
  }
  form.preview = { toggle, stop };
  form.addEventListener('input', stop);
  form.addEventListener('submit', stop);
  video.addEventListener('ended', stop);
  dialog.addEventListener(
    'close',
    () => {
      stop();
      video.removeAttribute('src');
      video.load();
    },
    { once: true },
  );
}
