import { state, h, link, button, bytes, openDialog, facts } from './ui.js';
export const labels = {
  anime6b: 'Anime6B',
  animevideo: 'AnimeVideo',
  whisper: 'Whisper',
  qwen: 'Qwen',
  kokoro: 'Kokoro',
};
export function availability() {
  const b = state.desk,
    c = b.features;
  const registry = Object.entries(labels)
    .filter(([id]) => b.providers?.[id]?.available)
    .map(([, title]) => title);
  const missing = Object.entries(c.unavailableFormats || {});
  return `<details class="capabilities"><summary>Local tools · ${bytes(b.available)} free</summary><p>Manual works on the CPU. ${c.dvd ? 'DVD navigation is installed. Choose a title and angle before processing.' : 'For DVDs, use a prepared movie or a workstation with DVD navigation.'}</p>
 ${facts({ FFmpeg: c.ffmpeg, FFprobe: c.ffprobe, Python: c.python, Registered: registry.join(', ') || 'No local AI models' })}
 ${missing.length ? '<p>For more delivery options, install an FFmpeg build with these tools and restart Studio.</p>' +
   facts(Object.fromEntries(missing)) : '<p>All six conversion profiles have local encoders and muxers. Check each release for stream compatibility.</p>'}
 ${!registry.length ? '<p>Choose Manual or try the sample to work without models.</p>' : ''}
 <small>Model files are checked again at use. GPU picture, speech and translation run one job at a time. Registration does not approve output or voice rights.</small>
 </details>`;
}
export function guide() {
  const b = state.desk;
  openDialog(
    'Studio guide',
    `<div class="stack">
 <p>Easy gives step-by-step guidance. Advanced shows technical details and shortcuts. Your view is saved in this browser. Only the operating mode controls automation.</p>
 <p>For a quick trial, start a Manual project and select a short progressive movie with sound. Choose Restored picture and original sound.</p>
 <div class="actions">${button('Try a sample', 'practiceInfo', '', 'tight')}<small>Open a local practice project without your own media.</small></div>
 <ol class="guide">
 <li><strong>Source</strong> · Analyze the program, listen, check motion and build the reference.</li>
 <li><strong>Picture</strong> · Try five seconds first. Open Review shots, check faces at 100% and in motion, and record repairs. Approve the sample and repeat the checks on the full render.</li>
 <li><strong>Delivery</strong> · Stage the MKV. Check the downloaded copy in two players before approving.</li>
 </ol>
 <details><summary>English, voices and automation</summary><p>Choose English or dub in Delivery settings. In English, filter by check and use Preview cue to hear an edit before saving. Save &amp; next moves through the matching lines. Review timed English before casting. Reserve performance approval for an authorized listener.</p><p>In Automated mode, save the treatment and choose Review automation after confirming the reference. Each episode stops for its own decisions. Open Activity to pause, retry or create a private backup.</p></details>
 ${availability()}
 <details><summary>Shortcuts</summary><p>Press Ctrl or Command + K to find a project or episode. Tab moves between controls. Enter selects the focused action. Escape closes a dialog. Use the buttons beside a timeline for frame marks and exact entry.</p></details>
 ${b.desktop ? `<div class="actions">${link('Review library', 'http://127.0.0.1:8776/', '', true)}${button('Quit projects', 'quit', '', 'plain')}</div><small>The local review library opens separately when running on port 8776. Quit stops only this production desk.</small>` : ''}
 </div>`,
  );
}
export function statusText(e) {
  if (!e.signatures.release) return '';
  return (
    ' · ' +
    new Date(e.signatures.release.when).toLocaleDateString() +
    ' · ' +
    h(e.versions.master.slice(0, 8))
  );
}
