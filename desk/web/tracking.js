// Match original pixels only. A proposal never modifies the caller's motion keys.
const radius = 12;

export async function readPatch(url, box, width, height, signal) {
  const response = await fetch(url, { signal });
  if (!response.ok) throw Error('The verified reference is unavailable.');
  const image = await createImageBitmap(await response.blob());
  try {
    if (image.width !== width || image.height !== height)
      throw Error('Check the reference dimensions before tracking.');
    const left = Math.max(0, box.x - radius);
    const top = Math.max(0, box.y - radius);
    const canvas = document.createElement('canvas');
    canvas.width = Math.min(width, box.x + box.w + radius) - left;
    canvas.height = Math.min(height, box.y + box.h + radius) - top;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(image, -left, -top);
    const { data } = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const pixels = new Uint8Array(data.length / 4);
    for (let i = 0; i < pixels.length; i++) {
      const p = 4 * i;
      pixels[i] = (77 * data[p] + 150 * data[p + 1] + 29 * data[p + 2]) >> 8;
    }
    return { pixels, left, top, width: canvas.width, height: canvas.height };
  } finally {
    image.close();
  }
}

function samples(patch, box) {
  const indices = [];
  // Bound the search to 24 × 24 evenly spaced source samples per candidate.
  for (let y = 0; y < box.h; y += Math.ceil(box.h / 24))
    for (let x = 0; x < box.w; x += Math.ceil(box.w / 24))
      indices.push((box.y - patch.top + y) * patch.width + box.x - patch.left + x);
  return indices;
}

function template(patch, box) {
  return samples(patch, box).map((i) => patch.pixels[i]);
}

function textured(values) {
  const mean = values.reduce((a, b) => a + b, 0) / values.length;
  return values.reduce((a, b) => a + Math.abs(b - mean), 0) >= 8 * values.length;
}

function error(a, b) {
  let sum = 0;
  for (let i = 0; i < a.length; i++) sum += Math.abs(a[i] - b[i]);
  return sum / a.length;
}

function match(reference, patch, box) {
  const candidates = [];
  const indices = samples(patch, box);
  const x0 = Math.max(patch.left, box.x - radius);
  const y0 = Math.max(patch.top, box.y - radius);
  const x1 = Math.min(patch.left + patch.width - box.w, box.x + radius);
  const y1 = Math.min(patch.top + patch.height - box.h, box.y + radius);
  for (let y = y0; y <= y1; y++) {
    for (let x = x0; x <= x1; x++) {
      const offset = (y - box.y) * patch.width + x - box.x;
      let sum = 0;
      for (let i = 0; i < indices.length; i++)
        sum += Math.abs(reference[i] - patch.pixels[indices[i] + offset]);
      candidates.push({ x, y, loss: sum / indices.length });
    }
  }
  candidates.sort((a, b) => a.loss - b.loss);
  const best = candidates[0];
  if (!best || best.loss > 16) return { stop: 'Detail changed or became hidden' };
  if (Math.max(Math.abs(best.x - box.x), Math.abs(best.y - box.y)) === radius)
    return { stop: 'Motion reached the search limit' };
  if (candidates[1]?.loss === best.loss) return { stop: 'Ambiguous match' };
  const other = candidates.find((c) => Math.max(Math.abs(c.x - best.x), Math.abs(c.y - best.y)) > 1);
  if (!other || other.loss - best.loss < 3) return { stop: 'Ambiguous match' };
  return best;
}

export function usedKeys(shot, except) {
  return (shot.areas || []).reduce((n, r) => n + (r === except ? 0 : r.keys?.length || 0), 0);
}

export async function trackForward(region, shot, cuts, read) {
  const { x, y, w, h } = region;
  const previous = region.keys?.length ? region.keys : [{ frame: shot.first, x, y, w, h }];
  const keys = [];
  const elsewhere = usedKeys(shot, region);
  let box = previous.at(-1);
  const stopped = (stop) => ({ previous, keys, stop });
  if (Math.min(box.w, box.h) < 8 || Math.max(box.w, box.h) > 512)
    return stopped('Select a detail between 8 and 512 pixels on each side.');
  let anchor, last;
  while (true) {
    const frame = box.frame + 1;
    if (frame >= shot.end) return stopped('End of this shot.');
    if (cuts.includes(frame)) return stopped('Suggested cut at frame ' + frame + '. Check the boundary.');
    if (previous.length + keys.length >= 16) return stopped('Reached 16 motion keys.');
    if (elsewhere + previous.length + keys.length >= 48) return stopped('Reached 48 keys in this shot.');
    if (!anchor) {
      anchor = last = template(await read(box.frame, box), box);
      if (!textured(anchor)) return stopped('Include more distinctive detail in the starting box.');
    }
    const patch = await read(frame, box);
    const found = match(last, patch, box);
    if (found.stop) return stopped(found.stop + ' at frame ' + frame + '.');
    const next = { frame, x: found.x, y: found.y, w: box.w, h: box.h };
    const values = template(patch, next);
    if (!textured(values) || error(anchor, values) > 22)
      return stopped('Lost the original detail at frame ' + frame + '.');
    keys.push(next);
    last = values;
    box = next;
  }
}
