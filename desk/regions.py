"""Source-pixel protection. Each track ends with its shot."""

from itertools import pairwise

from .core import Problem, number, require, text


def box(r, w, h):
    require(type(r) is dict, "Select a source rectangle.")
    x, y = number(r.get("x"), 0, w - 1), number(r.get("y"), 0, h - 1)
    return dict(
        x=x, y=y, w=number(r.get("w"), 1, w - x), h=number(r.get("h"), 1, h - y)
    )


def outline(raw, width, height):
    """Validate a simple, nonempty polygon in local source pixel coordinates."""
    require(type(raw) is list and 3 <= len(raw) <= 24, "Use 3 to 24 vertices.")
    points = []
    for p in raw:
        require(type(p) is list and len(p) == 2, "Use X,Y vertex pairs.")
        points.append((number(p[0], 0, width - 1), number(p[1], 0, height - 1)))
    require(
        len(set(points)) == len(points)
        and min(x for x, _ in points) == min(y for _, y in points) == 0,
        "Use distinct vertices relative to the top left of the shape.",
    )

    def side(a, b, p):
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])

    segments = list(pairwise(points + [points[0]]))
    for i, (a, b) in enumerate(segments):
        require(side(a, b, segments[i - 1][0]), "Remove collinear vertices.")
        for c, d in segments[i + 1:]:
            if c == b or d == a:
                continue
            if any(
                max(min(a[k], b[k]), min(c[k], d[k]))
                > min(max(a[k], b[k]), max(c[k], d[k]))
                for k in range(2)
            ):
                continue
            require(
                side(a, b, c) * side(a, b, d) > 0
                or side(c, d, a) * side(c, d, b) > 0,
                "Polygon edges must not cross.",
            )
    return [list(p) for p in points]


def silhouette(region, width, height):
    """Draw only the protected interior. Vertex coordinates denote pixel centers."""
    from PIL import Image, ImageDraw

    image = Image.new("L", (width, height))
    draw = ImageDraw.Draw(image)
    if region.get("polygon"):
        points = region["polygon"]
        xmax = max(x for x, _ in points)
        ymax = max(y for _, y in points)
        draw.polygon(
            [
                (round(x * (width - 1) / xmax), round(y * (height - 1) / ymax))
                for x, y in points
            ],
            fill=255,
        )
    elif region.get("ellipse") and min(width, height) > 1:
        draw.ellipse((0, 0, width - 1, height - 1), fill=255)
    else:
        draw.rectangle((0, 0, width - 1, height - 1), fill=255)
    return image


def mask(areas, frame, source, target):
    """Identical masks for RGB spatial providers and conventional YUV renders."""
    from PIL import Image, ImageChops, ImageFilter, ImageOps

    sw, sh = source
    w, h = target
    result = Image.new("L", target)
    for region in areas:
        geometry = at(region, frame)
        x, y, x2, y2 = edges(geometry)
        left, top = x * w // sw, y * h // sh
        right = (x2 * w + sw - 1) // sw
        bottom = (y2 * h + sh - 1) // sh
        layer = silhouette(geometry if 'polygon' in geometry else region, right - left, bottom - top)
        feather = region.get("feather", 0)
        if feather:
            # Pad only a local crop. Hold the full requested source contribution
            # inside the shape, taper outside, and stop at the feather boundary.
            fx = min(w, (feather * w + sw - 1) // sw)
            fy = min(h, (feather * h + sh - 1) // sh)
            layer = ImageOps.expand(layer, (fx, fy))
            blur = layer.filter(ImageFilter.GaussianBlur((fx / 3, fy / 3)))
            layer = ImageChops.lighter(layer, blur.point([min(255, 2 * i) for i in range(256)]))
            left -= fx
            top -= fy
        amount = region.get("retain", 100)
        if amount < 100:
            layer = layer.point([(i * amount + 50) // 100 for i in range(256)])
        bounds = (left, top, left + layer.width, top + layer.height)
        result.paste(ImageChops.lighter(result.crop(bounds), layer), (left, top))
    return result


def track(raw, w, h, a, b):
    result = box(raw, w, h)
    result["label"] = text(raw.get("label", "Protected detail"), 64)
    keys = raw.get("keys", [])
    require(
        type(keys) is list and len(keys) <= 16, "Use up to 16 motion keys per region."
    )
    if keys:
        previous = a - 1
        for key in keys:
            coords = box(key, w, h)
            previous = number(key.get("frame"), previous + 1, b - 1)
            if "polygon" in key:
                require(type(raw.get("polygon")) is list, "Set a polygon before keying its shape.")
                coords["polygon"] = outline(key["polygon"], w, h)
                require(len(coords["polygon"]) == len(raw["polygon"]),
                        "Keep the same number and order of vertices at every key.")
            result.setdefault("keys", []).append(dict(frame=previous, **coords))
    if "retain" in raw:
        result["retain"] = number(raw["retain"], 1, 100)
    if "ellipse" in raw:
        require(raw["ellipse"] is True, "Choose an ellipse.")
        result["ellipse"] = True
    if "polygon" in raw:
        require("ellipse" not in raw, "Select one shape per region.")
        result["polygon"] = outline(raw["polygon"], w, h)
        require(
            all(min(k["w"], k["h"]) >= 2 for k in [result, *keys]),
            "A polygon needs at least two pixels on both axes.",
        )
        for left, right in pairwise(result.get("keys", [])):
            if "polygon" in left or "polygon" in right:
                validate_motion(result, left, right)
    if "feather" in raw:
        result["feather"] = number(raw["feather"], 0, 24)
    return result


def edges(r):
    return (r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"])


def vertices(region, key):
    points = key.get("polygon", region["polygon"])
    xmax = max(x for x, _ in points)
    ymax = max(y for _, y in points)
    return [(key["x"] + (2*x*(key["w"]-1)+xmax)//(2*xmax),
             key["y"] + (2*y*(key["h"]-1)+ymax)//(2*ymax)) for x,y in points]


def validate_motion(region, left, right):
    # Coordinates round to source pixels. Check each change, even across very
    # long holds, without scanning identical frames repeatedly.
    span = right["frame"] - left["frame"]
    start, stop = vertices(region, left), vertices(region, right)
    deltas = {(u-x, v-y) for (x,y), (u,v) in zip(start, stop, strict=True)}
    steps = {0, span}
    if len(deltas) > 1:
        for delta in {v for pair in deltas for v in pair if v}:
            n = abs(delta)
            if n >= span:
                steps = range(span + 1)
                break
            # Exactly half a pixel rounds toward positive infinity.
            shift = 2*n - (1 if delta > 0 else 0)
            steps.update(((2*j+1)*span+shift)//(2*n) for j in range(n))
    for step in sorted(steps) if isinstance(steps, set) else steps:
        frame = left["frame"] + step
        try:
            deform(region, left, right, frame)
        except Problem as exc:
            raise Problem(f"Check the outline at frame {frame}. {exc}") from exc


def deform(region, left, right, frame):
    """Interpolate corresponding source vertices and derive a tight bounding box."""
    span = right["frame"] - left["frame"]
    elapsed = frame - left["frame"]
    points = [
        [(2*(a*span+(b-a)*elapsed)+span)//(2*span)
         for a,b in zip(start, stop, strict=True)]
        for start,stop in zip(vertices(region,left),vertices(region,right),strict=True)
    ]
    x, y = map(min, zip(*points, strict=True))
    w, h = max(u for u, _ in points)-x+1, max(v for _, v in points)-y+1
    local = [[u-x,v-y] for u,v in points]
    return dict(x=x,y=y,w=w,h=h,polygon=outline(local,w,h))


def at(r, frame):
    keys = r.get("keys")
    if not keys:
        return r
    if frame <= keys[0]["frame"]:
        return keys[0]
    for left, right in pairwise(keys):
        if frame <= right["frame"]:
            if "polygon" in left or "polygon" in right:
                return deform(r, left, right, frame)
            span = right["frame"] - left["frame"]
            elapsed = frame - left["frame"]
            x, y, end_x, end_y = [
                (2 * (a * span + (b - a) * elapsed) + span) // (2 * span)
                for a, b in zip(edges(left), edges(right), strict=True)
            ]
            return dict(x=x, y=y, w=end_x - x, h=end_y - y)
    return keys[-1]


def expression(areas, start, source, target):
    """FFmpeg blend N is one-based, including when a sample starts mid-shot."""
    sw, sh = source
    w, h = target
    weights = []
    for r in areas:
        keys = r.get("keys") or [r]
        coords = []
        for j, (num, den) in enumerate(((w, sw), (h, sh), (w, sw), (h, sh))):
            expr = str(edges(keys[0])[j])
            for left, right in pairwise(keys):
                offset = start - 1 - left["frame"]
                span = right["frame"] - left["frame"]
                delta = edges(right)[j] - edges(left)[j]
                if delta:
                    expr += f"+({delta})*clip(N{offset:+d},0,{span})/{span}"
            rounding = "floor" if j < 2 else "ceil"
            coords.append(f"{rounding}(floor(({expr})+0.50000001)*{num}/{den})")
        x, y, x2, y2 = coords
        margin = r.get("feather", 0)
        if margin:
            dx = f"max({x}-X,X-{x2}+1)*{sw}/{w}"
            dy = f"max({y}-Y,Y-{y2}+1)*{sh}/{h}"
            weights.append(f"clip(1-max({dx},{dy})/{margin},0,1)")
        else:
            weights.append(f"between(X,{x},{x2}-1)*between(Y,{y},{y2}-1)")
    weight = weights[0]
    for extra in weights[1:]:
        weight = f"max({weight},{extra})"
    require(len(weight) < 20000, "Split the shot before adding more motion keys.")
    return f"A+(B-A)*({weight})"
