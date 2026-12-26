// A fixed source-relative crop lets the reviewer step across frames without
// losing a small face. Only the display canvases are resampled.
const clamp = (v, min, max) => Math.max(min, Math.min(max, v));
export function cropAt(x, y, zoom, aspect) {
  const width = 1 / zoom;
  // Both output panes are square. Use the program's display aspect even for anamorphic sources.
  const height = Math.min(1, (width * aspect[0]) / aspect[1]);
  return {
    left: clamp(x - width / 2, 0, 1 - width),
    top: clamp(y - height / 2, 0, 1 - height),
    width,
    height,
  };
}
export function mountDetail(view, pair) {
  const images = [...pair.querySelectorAll('img')];
  const boxes = images.map((img) => {
    const box = document.createElement('span');
    box.className = 'detail-target';
    box.hidden = true;
    img.parentElement.append(box);
    return box;
  });
  const panel = document.querySelector('#detailPanel');
  const toggle = document.querySelector('[data-act=detailToggle]');
  const {
    clock,
    localSize: [w, h],
  } = view.e.results.conform;
  const flag = view.flags.find((f) => f.frame === view.at);
  const pos = (view.detail ??= {
    x: flag ? (flag.x + flag.w / 2) / w : 0.5,
    y: flag ? (flag.y + flag.h / 2) / h : 0.5,
    zoom: 4,
    open: false,
  });
  const canvases = panel.querySelectorAll('canvas');
  function draw() {
    panel.hidden = !pos.open;
    toggle.setAttribute('aria-pressed', String(pos.open));
    toggle.textContent = pos.open ? 'Close detail' : 'Inspect detail';
    for (const box of boxes) box.hidden = !pos.open;
    if (!pos.open) return;
    const { left, top, width, height } = cropAt(pos.x, pos.y, pos.zoom, clock.aspect);
    panel.querySelector('output').textContent =
      pos.zoom + '× · Frame ' + view.at + ' · Source ' + Math.round(left * w) + ', ' + Math.round(top * h);
    images.forEach((img, i) => {
      const canvas = canvases[i],
        ctx = canvas.getContext('2d');
      const iw = img.naturalWidth,
        ih = img.naturalHeight;
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(img, left * iw, top * ih, width * iw, height * ih, 0, 0, canvas.width, canvas.height);
      Object.assign(boxes[i].style, {
        left: left * 100 + '%',
        top: top * 100 + '%',
        width: width * 100 + '%',
        height: height * 100 + '%',
      });
    });
    panel.querySelector('[data-zoom="-1"]').disabled = pos.zoom <= 4;
    panel.querySelector('[data-zoom="1"]').disabled = pos.zoom >= 16;
  }
  toggle.disabled = false;
  toggle.onclick = () => {
    pos.open = !pos.open;
    draw();
  };
  for (const btn of panel.querySelectorAll('[data-zoom]'))
    btn.onclick = () => {
      pos.zoom *= btn.dataset.zoom === '1' ? 2 : 0.5;
      draw();
    };
  function locate(x, y) {
    pos.x = clamp(x, 0, 1);
    pos.y = clamp(y, 0, 1);
    pos.open = true;
    draw();
  }
  for (const img of images) {
    img.addEventListener('click', (ev) => {
      const rect = img.getBoundingClientRect();
      locate((ev.clientX - rect.left) / rect.width, (ev.clientY - rect.top) / rect.height);
    });
  }
  panel.onkeydown = (ev) => {
    if (ev.altKey || ev.metaKey || ev.ctrlKey) return;
    const dir = { ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] }[ev.key];
    if (!dir) return;
    ev.preventDefault();
    const distance = ev.shiftKey ? 1 : Math.max(1, Math.round(w / (pos.zoom * 5)));
    locate(pos.x + (dir[0] * distance) / w, pos.y + (dir[1] * distance) / h);
  };
  draw();
}
