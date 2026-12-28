"""Source-pixel protection. Each track ends with its shot."""

from itertools import pairwise

from .core import number, require, text


def box(r, w, h):
    require(type(r) is dict, "Select a source rectangle.")
    x, y = number(r.get("x"), 0, w - 1), number(r.get("y"), 0, h - 1)
    return dict(
        x=x, y=y, w=number(r.get("w"), 1, w - x), h=number(r.get("h"), 1, h - y)
    )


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
            result.setdefault("keys", []).append(dict(frame=previous, **coords))
    if "feather" in raw:
        result["feather"] = number(raw["feather"], 0, 24)
    return result


def edges(r):
    return (r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"])


def at(r, frame):
    keys = r.get("keys")
    if not keys:
        return r
    if frame <= keys[0]["frame"]:
        return keys[0]
    for left, right in pairwise(keys):
        if frame <= right["frame"]:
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
