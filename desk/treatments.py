"""Shot settings and the identities behind sample and picture approval."""

from __future__ import annotations
from fractions import Fraction as F
from .core import fingerprint, ident, now, number, one, require, text
from .providers import SPATIAL, available
from . import inspection
from .regions import track

# Versioned with the picture engine. Never accept arbitrary FFmpeg expressions.
REPAIRS = {
    "deblock": "deblock=filter=weak:block=8:alpha=0.05:beta=0.025:gamma=0.025:delta=0.025",
    "deband": "deband=1thr=0.012:2thr=0.012:3thr=0.012:range=8:blur=0",
    "deflicker": "deflicker=size=5:mode=median",
    "dering": "spp=quality=2:qp=2:mode=soft",
    "grain": "noise=alls=2:allf=u:all_seed=17",
    "dust": "removegrain=m0=1:m1=0:m2=0",
    "scratch": "median=radius=2:radiusV=1:planes=1",
    "grade": "eq=contrast=1.02",
}
SHOT_ONLY = ("scratch", "grade")
BASE = ("scale", "clean", "soft", *(k for k in REPAIRS if k not in SHOT_ONLY))
SYNTH = tuple(SPATIAL)
TREATMENTS = BASE + SYNTH + ("archive",)


def grade(raw):
    require(type(raw) is dict, "Select the shot's color adjustments.")
    return {
        "brightness": number(raw.get("brightness", 0), -20, 20),
        "contrast": number(raw.get("contrast", 102), 50, 150),
        "saturation": number(raw.get("saturation", 100), 0, 160),
        "gamma": number(raw.get("gamma", 100), 60, 160),
    }


def repair_graph(method, shot):
    if method != "grade":
        return REPAIRS.get(method)
    values = grade(shot.get("grade"))
    return "eq=" + ":".join(f"{k}={v / 100:.2f}" for k, v in values.items())


def defaults():
    return dict(
        size=0,
        treatment="scale",
        ranges=[],
        models={},
        strength=35,
        sampleStart=0,
        sampleLength=10,
        canvas="active",
    )


def sections(d, frames):
    return d.get("ranges") or [dict(first=0, end=frames, use="default", areas=[])]


def assignments(d):
    return {d["treatment"]} | {r["use"] for r in d["ranges"]}


def requirements(d, configs):
    ids = {}
    for key in sorted(assignments(d) & set(SYNTH)):
        require(d["mode"] != "manual", "Manual mode cannot use a neural treatment.")
        c = configs.get(key)
        require(
            c and available(c),
            "This picture model is unavailable. Verify its installation or select a conventional treatment.",
        )
        ids[key] = c["identity"]
    return ids


def review_shots(ep, results, p, st):
    d = ep["draft"]
    source = results["conform"]
    n = source["clock"]["frames"]
    w, h = source["localSize"]
    ranges = p.get("ranges")
    require(
        type(ranges) is list and 0 < len(ranges) <= 2000,
        "Use between 1 and 2,000 shots.",
    )
    out = []
    a = 0
    for r in ranges:
        require(
            type(r) is dict and type(r.get("first")) is int and r["first"] == a,
            "Shots must be contiguous, starting at frame zero.",
        )
        b = number(r.get("end"), a + 1, n)
        use = one(r.get("use", "default"), BASE + SYNTH + SHOT_ONLY + ("default", "artist", "lab"))
        regions = r.get("areas", [])
        require(
            type(regions) is list and len(regions) <= 16,
            "Protect up to sixteen regions per shot.",
        )
        item = dict(
            first=a, end=b, use=use, areas=[track(area, w, h, a, b) for area in regions]
        )
        require(sum(len(z.get("keys", [])) for z in item["areas"]) <= 48,
                "Use up to 48 motion keys across one shot.")
        if use == "grade":
            item["grade"] = grade(r.get("grade"))
        if use == "scratch":
            require(item["areas"], "Mark the scratches before saving this shot.")
        if use in ("artist", "lab"):
            require(
                use != "lab" or d["mode"] != "manual",
                "Use an artist correction in Manual mode.",
            )
            a0 = st.data("assets", ident(r.get("replacement")))
            require(
                a0["episode"] == ep["id"] and a0["role"] == "correction",
                "Choose a correction from this episode.",
            )
            require(
                r.get("checked") is True,
                "Review the external drawing, references, timing and provenance first.",
            )
            item.update(
                replacement=a0["id"],
                sha=a0["sha"],
                checked=True,
                provenance=text(r.get("provenance"), 180),
            )
        out.append(item)
        a = b
    require(a == n, "Shots must cover the last frame.")
    d["ranges"] = out
    if d["treatment"] == "archive" and any(z["use"] != "default" for z in out):
        d["treatment"] = "scale"
    d["models"] = requirements(d, st.providers)


def recipe(ep, results, p, st):
    s = results["conform"]
    d = ep["draft"]
    method = one(p.get("treatment"), TREATMENTS)
    height = number(p.get("size"), 0, 2160)
    require(
        height in (0, 480, 576, 720, 1080, 1440, 2160), "Choose a supported height."
    )
    if method == "archive":
        require(
            height == 0 and all(r["use"] == "default" for r in d["ranges"]),
            "Archive copies require source height and no shot substitutions.",
        )
    d.update(
        treatment=method,
        size=height,
        strength=number(p.get("strength", 35), 10, 75),
        sampleStart=number(p.get("sampleStart", 0), 0, s["clock"]["frames"] - 1),
        sampleLength=number(p.get("sampleLength", 10), 5, 45),
    )
    d["models"] = requirements(d, st.providers)


def sample_range(clock, d):
    length = min(clock["frames"], round(F(*clock["fps"]) * d["sampleLength"]))
    a = min(d["sampleStart"], clock["frames"] - length)
    return a, a + length


def identity(ep, stage):
    d = ep["draft"]
    from_keys = (
        "source",
        "fields",
        "mode",
        "size",
        "treatment",
        "ranges",
        "models",
        "strength",
        "sampleStart",
        "sampleLength",
    )
    return fingerprint(
        {
            "basis": {k: d.get(k) for k in from_keys},
            "reference": ep["versions"].get("conform"),
            "sample": ep["versions"].get("sample"),
            "render": ep["versions"].get("render") if stage == "picture" else None,
        }
    )


def signed(ep, stage):
    signature = ep["signatures"].get(stage, {})
    if signature.get("digest") != identity(ep, stage):
        return False
    # Preserve historical, already signed editions without inventing checks.
    kind = "sample" if stage == "sample" else "render"
    seal = signature.get("inspection")
    return seal is None or seal.get("digest") == fingerprint(
        inspection.evidence(ep, kind)
    )


def approve(ep, results, p):
    stage = one(p.get("stage"), ("sample", "picture"))
    kind = "render" if stage == "picture" else "sample"
    require(
        kind in results and p.get("job") == ep["versions"][kind],
        "Reload this comparison before signing.",
    )
    require(
        p.get("checked") is True,
        "Check the face, movement, cuts and protected details in this version.",
    )
    if stage == "picture":
        require(signed(ep, "sample"), "Review and approve the comparison first.")
    warnings = results[kind]["warnings"]
    clearance = inspection.seal(ep, results, kind)
    note = text(p.get("note", ""), 400, blank=True)
    receipt = dict(
        name=text(p.get("name"), 64),
        when=now(),
        digest=identity(ep, stage),
        job=p["job"],
        evidence=note,
        flags=len(warnings),
        inspection=clearance,
    )
    ep["signatures"][stage] = receipt
    return receipt


def asset_map(st, ep):
    out = {}
    for shot in ep["draft"]["ranges"]:
        if "replacement" in shot:
            a = st.data("assets", shot["replacement"])
            require(
                a["role"] == "correction"
                and a["episode"] == ep["id"]
                and a["sha"] == shot["sha"],
                "Reconnect the reviewed correction.",
            )
            out[a["id"]] = a
    return out


def reset_mode(d, mode):
    d["mode"] = mode
    if mode == "manual":
        if d["treatment"] in SYNTH:
            d["treatment"] = "scale"
        for item in d["ranges"]:
            if item["use"] in SYNTH + ("lab",):
                item["use"] = "default"
                for key in ("replacement", "sha", "checked", "provenance"):
                    item.pop(key, None)
        d["models"] = {}
