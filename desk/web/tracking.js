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

// Use only interior pixels. Box corners outside a narrow mark often belong
// to a static background and can overwhelm motion of the protected detail.
function interior(region, box) {
  if (region.ellipse)
    return (x, y) => ((2 * x + 1 - box.w) / box.w) ** 2 + ((2 * y + 1 - box.h) / box.h) ** 2 < 1;
  if (!region.polygon) return () => true;
  const mx = Math.max(...region.polygon.map(p => p[0]));
  const my = Math.max(...region.polygon.map(p => p[1]));
  const points = region.polygon.map(([x, y]) => [x * (box.w - 1) / mx, y * (box.h - 1) / my]);
  return (x, y) => {
    let inside = false;
    let [a, b] = points.at(-1);
    for (const [c, d] of points) {
      if ((d > y) !== (b > y) && x < a + (c - a) * (y - b) / (d - b)) inside = !inside;
      a = c;
      b = d;
    }
    return inside;
  };
}

function samples(patch, box, include) {
  const indices = [];
  // Bound the search to 24 × 24 evenly spaced source samples per candidate.
  for (let y = 0; y < box.h; y += Math.ceil(box.h / 24))
    for (let x = 0; x < box.w; x += Math.ceil(box.w / 24))
      if (include(x, y)) indices.push((box.y - patch.top + y) * patch.width + box.x - patch.left + x);
  return indices;
}

function template(patch, box, include) {
  return samples(patch, box, include).map((i) => patch.pixels[i]);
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

function match(reference, patch, box, include) {
  const candidates = [];
  const indices = samples(patch, box, include);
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
  return { ...best, separation: other.loss - best.loss };
}

export function verticesAt(region, box) {
  const points = box.polygon || region.polygon;
  const xmax = Math.max(...points.map(p=>p[0]));
  const ymax = Math.max(...points.map(p=>p[1]));
  return points.map(([x,y]) => [
    box.x + Math.round(x * (box.w - 1) / xmax),
    box.y + Math.round(y * (box.h - 1) / ymax),
  ]);
}

export function regionAt(r, frame) {
  if (!r.keys?.length) return r;
  const next = r.keys.findIndex(k => k.frame >= frame);
  if (next <= 0) return r.keys.at(next);
  const a = r.keys[next-1], b = r.keys[next];
  const lerp = (l,r) => Math.round(l + (r-l)*(frame-a.frame)/(b.frame-a.frame));
  if (a.polygon || b.polygon) {
    const end = verticesAt(r,b);
    const points = verticesAt(r,a).map((p,i)=>p.map((n,j)=>lerp(n,end[i][j])));
    const xs = points.map(p=>p[0]), ys = points.map(p=>p[1]);
    const x = Math.min(...xs), y = Math.min(...ys);
    return { x, y, w:Math.max(...xs)-x+1, h:Math.max(...ys)-y+1,
      polygon:points.map(([u,v])=>[u-x,v-y]) };
  }
  const x = lerp(a.x,b.x), y = lerp(a.y,b.y);
  return {x,y,w:lerp(a.x+a.w,b.x+b.w)-x,h:lerp(a.y+a.h,b.y+b.h)-y};
}
export function polygonInput(value, width, height) {
  const tokens = value.trim() ? value.trim().split(/\s+/) : [];
  if (!tokens.length) return null;
  if (tokens.length > 24) throw Error('Use up to 24 vertices.');
  const points = tokens.map((token) => {
    if (!/^\d+,\d+$/.test(token)) throw Error('Separate X,Y pairs with spaces.');
    const [x, y] = token.split(',').map(Number);
    if (x >= width || y >= height) throw Error('Keep vertices inside the frame.');
    return [x, y];
  });
  const xs = points.map(([x]) => x);
  const ys = points.map(([, y]) => y);
  const x = Math.min(...xs);
  const y = Math.min(...ys);
  return {
    x, y, w: Math.max(...xs) - x + 1, h: Math.max(...ys) - y + 1,
    polygon: points.map(([a, b]) => [a - x, b - y]),
  };
}

export function polygonError(points) {
  if (!points || points.length < 3) return 'Add at least three vertices.';
  if (new Set(points.map(String)).size !== points.length) return 'Remove duplicate vertices.';
  const side = (a, b, p) => (b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0]);
  const n = points.length;
  for (let i = 0; i < n; i++) {
    const a = points[i], b = points[(i+1)%n];
    if (!side(a, b, points[(i+n-1)%n])) return 'Remove collinear vertices.';
    for (let j = i+2; j < n; j++) {
      const c = points[j], d = points[(j+1)%n];
      if (d === a) continue;
      if ([0,1].some(k => Math.max(Math.min(a[k],b[k]), Math.min(c[k],d[k])) >
          Math.min(Math.max(a[k],b[k]), Math.max(c[k],d[k])))) continue;
      if (side(a,b,c)*side(a,b,d) <= 0 && side(c,d,a)*side(c,d,b) <= 0)
        return 'Polygon edges must not cross.';
    }
  }
  return '';
}

export function usedKeys(shot, except) {
  return (shot.areas || []).reduce((n, r) => n + (r === except ? 0 : r.keys?.length || 0), 0);
}

export async function trackForward(region, shot, cuts, read) {
  const { x, y, w, h } = region;
  const previous = region.keys?.length ? region.keys : [{ frame: shot.first, x, y, w, h }];
  const keys = [];
  const scores = [];
  const elsewhere = usedKeys(shot, region);
  let box = previous.at(-1);
  const stopped = (stop) => ({ previous, keys, scores, stop });
  if (Math.min(box.w, box.h) < 8 || Math.max(box.w, box.h) > 512)
    return stopped('Select a detail between 8 and 512 pixels on each side.');
  const include = interior(box.polygon ? box : region, box);
  let anchor, last;
  while (true) {
    const frame = box.frame + 1;
    if (frame >= shot.end) return stopped('End of this shot.');
    if (cuts.includes(frame)) return stopped('Suggested cut at frame ' + frame + '. Check the boundary.');
    if (previous.length + keys.length >= 16) return stopped('Reached 16 motion keys.');
    if (elsewhere + previous.length + keys.length >= 48) return stopped('Reached 48 keys in this shot.');
    if (!anchor) {
      anchor = last = template(await read(box.frame, box), box, include);
      if (anchor.length < 24) return stopped('Too few samples inside the shape. Adjust it or key by hand.');
      if (!textured(anchor)) return stopped('Include more distinctive detail in the starting box.');
    }
    const patch = await read(frame, box);
    const found = match(last, patch, box, include);
    if (found.stop) return stopped(found.stop + ' at frame ' + frame + '.');
    const next = { frame, x: found.x, y: found.y, w: box.w, h: box.h };
    if (box.polygon) next.polygon = box.polygon;
    const values = template(patch, next, include);
    if (!textured(values) || error(anchor, values) > 22)
      return stopped('Lost the original detail at frame ' + frame + '.');
    // This is a match score, not a probability. Corrections remain separate.
    scores.push(Math.round(100 * Math.min(
      1 - found.loss / 32, found.separation / 12, 1 - error(anchor, values) / 44,
    )));
    keys.push(next);
    last = values;
    box = next;
  }
}
