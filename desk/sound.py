"""Original recordings, measured dry takes, and a 48 kHz session on the file clock."""

from __future__ import annotations
from functools import lru_cache
import math
from pathlib import Path
import re
import subprocess
import wave
from . import casting
from .core import APP, MIB, Problem, mix_samples, digest, record, require, require_file, safe, space
from .local_models import checked
from .media import ff, probe, source_args, result_file
from .providers import environment

RATE = 48000


def asset_path(spec, asset):
    require(
        asset["episode"] == spec["episode"]["id"],
        "This recording belongs to another episode.",
    )
    f = safe(Path(spec["root"]), "assets", asset["file"], file=True)
    require_file(f, asset["sha"])
    return f


def read24(wav, count):
    import numpy as np

    data = (
        np.frombuffer(wav.readframes(count), dtype="u1")
        .reshape(-1, wav.getnchannels(), 3)
        .astype(np.int32)
    )
    samples = data[:, :, 0] + (data[:, :, 1] << 8) + (data[:, :, 2] << 16)
    return (((samples ^ 8388608) - 8388608) / 8388608).astype(np.float32)


def write24(stream, data):
    import numpy as np

    value = np.rint(data * 8388608).clip(-8388608, 8388607).astype("<i4")
    stream.writeframesraw(value.reshape(-1).view("u1").reshape(-1, 4)[:, :3].tobytes())


def normalized(f, path, channels, maximum):
    source = source_args(f, {})
    meta = probe(source, "-show_streams", "-show_format")
    tracks = [r for r in meta["streams"] if r["codec_type"] == "audio"]
    require(
        len(tracks) == 1 and 1 <= tracks[0]["channels"] <= 2,
        "Use a mono or stereo recording with one track.",
    )
    if channels == 2:
        require(tracks[0]["channels"] == 2, "Supply a stereo music and effects bed.")
    require(
        float(meta["format"].get("duration", "0")) <= maximum + 0.075,
        "This recording exceeds the selected session.",
    )
    ff(
        *source,
        "-map",
        "0:a:0",
        "-map_metadata",
        "-1",
        "-af",
        "aresample=48000",
        "-vn",
        "-ac",
        channels,
        "-ar",
        RATE,
        "-c:a",
        "pcm_s24le",
        "-t",
        maximum + 0.1,
        path,
    )
    with wave.open(str(path), "rb") as src:
        n = src.getnframes()
        require(
            src.getframerate() == RATE
            and src.getnchannels() == channels
            and src.getsampwidth() == 3
            and 0 < n <= maximum * RATE,
            "Check the recording's decoded duration, sample rate and channel layout.",
        )
    return n


def measure(path):
    import numpy as np

    with wave.open(str(path), "rb") as f:
        n = f.getnframes()
        signal = read24(f, n)[:, 0]
    peak = float(np.abs(signal).max())
    require(
        peak > 0.0003 and n >= 960,
        "This recording is silent or too short. Record it again.",
    )
    block = 480
    energy = np.sqrt(
        (np.pad(signal**2, (0, (-n) % block)).reshape(-1, block)).mean(axis=1)
    )
    threshold = max(0.002, min(0.03, 0.075 * peak))
    active = np.flatnonzero(energy >= threshold)
    require(len(active) > 0, "No clear speech onset. Check the recording level.")
    return dict(
        samples=n,
        peakDb=round(20 * math.log10(peak), 2),
        clipped=peak >= 0.999,
        onset=int(active[0]) * block,
        ending=min(n, (int(active[-1]) + 1) * block),
    )


def comp_take(spec, plan, destination):
    """Replace a sample interval. Linear ramps have unity gain for identical sources."""
    import numpy as np

    def source(info):
        path = safe(Path(spec["root"]), "editions", info["job"], info["file"], file=True)
        require_file(path, info["sha"])
        with wave.open(str(path),"rb") as src:
            require(src.getframerate()==RATE and src.getnchannels()==1 and
                    src.getsampwidth()==3 and src.getnframes()==info["samples"],
                    "Reopen the original dry takes before combining.")
            values = read24(src, info["samples"])
            require(len(values)==info["samples"],"Incomplete dry recording.")
            return values

    base, insert = (source(entry) for entry in plan["sources"])
    start,end,offset,fade = (plan[k] for k in ("start","end","offset","fade"))
    n = end-start
    require(0<=start<end<=len(base) and 0<=offset<=len(insert)-n and 0<=fade<=n//2,
            "Keep the insert and crossfades inside both takes.")
    region = base[start:end]
    pickup = insert[offset:offset+n]
    if fade:
        ramp = ((np.arange(fade,dtype=np.float64)+1)/(fade+1))[:,None]
        for span, amount in ((slice(0,fade),ramp),(slice(n-fade,n),1-ramp)):
            region[span] = (1-amount)*region[span]+amount*pickup[span]
    region[fade:n-fade] = pickup[fade:n-fade]
    with wave.open(str(destination),"wb") as out:
        out.setparams((1,3,RATE,len(base),"NONE","not compressed"))
        write24(out,base)


def produce(spec, out, report):
    ep = spec["episode"]
    d = ep["draft"]
    req = d["takeRequest"]
    member = d["cast"][req["character"]]
    items = req["lines"]
    space(out, len(items) * 36 * MIB + 32 * MIB)
    generated = req["kind"] == "generated"
    comp = req.get("comp")
    for item in items:
        row = casting.getcue(d, item["cue"])
        require(
            item["basis"] == casting.line_basis(ep, row)
            and row["speaker"] == req["character"],
            "The script or assignment changed.",
        )
    if generated:
        provider = checked(spec, "kokoro")
        require(
            member["kind"] == "stock"
            and member["provider"] == provider["identity"]
            and member["permission"],
            "Confirm this exact voice and permission.",
        )
        report(f"Performing {len(items)} authorized lines locally", 12)
        prompt = out.parent / "performance.json"
        data = []
        for item in items:
            row = casting.getcue(d, item["cue"])
            data.append(
                dict(
                    line=(row["dub"] or row["en"]).replace("\n", " "),
                    preset=member["preset"],
                    pace=member["pace"] / 100,
                )
            )
        record(prompt, data)
        files = provider["files"]
        args = [
            provider["executable"],
            "-B",
            "-I",
            APP / "desk/speak_local.py",
            files["weight"]["path"],
            files["bank"]["path"],
            prompt,
        ]
        try:
            subprocess.run(
                args,
                env=environment() | {"OMP_NUM_THREADS": "4"},
                timeout=max(180, 40 * len(items)),
                check=True,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise Problem(
                "Local voice rendering failed. Check this profile, line length and sound runtime."
            ) from exc
    elif comp:
        require(member["kind"]=="actor" and member["permission"] and len(items)==1,
                "Confirm this actor and recording before editing.")
    else:
        require(
            member["kind"] == "actor" and spec["voice"]["id"] == req["asset"],
            "Choose an actor and source recording.",
        )
    result = []
    for i, item in enumerate(items):
        report(f"Measuring take {i + 1} of {len(items)}", 45 + 45 * i / len(items))
        name = f"take-{i}.wav"
        if generated:
            raw = out / f"voice-{i}.wav"
            (out.parent / raw.name).rename(raw)
        elif comp:
            raw = out / name
            comp_take(spec, comp, raw)
        else:
            raw = asset_path(spec, spec["voice"])
        if not comp:
            normalized(raw, out / name, 1, 120)
        take = measure(out / name)
        cue = casting.getcue(d, item["cue"])
        start = round(take["onset"] / 48)
        # Keep 60 ms of breath if available. Never shift or trim without selection.
        leading = max(0, start - 60)
        trailing = max(0, math.floor((take["samples"] - take["ending"]) / 48) - 80)
        suggested = max(-cue["in"], leading - start)
        over = (
            round(take["samples"] / 48)
            - leading
            - trailing
            + suggested
            - (cue["out"] - cue["in"])
        )
        result.append(
            dict(
                **item,
                **take,
                file=name,
                sha=digest(out / name),
                kind=req["kind"],
                profile=member,
                session=req["session"],
                at=req["at"],
                original=digest(raw),
                source=comp["sources"][0]["source"] if comp else raw.name if generated else req["asset"],
                **({"comp":comp} if comp else {}),
                suggestion=dict(
                    trim=leading,
                    tail=trailing,
                    offset=suggested,
                    overrunMs=max(0, over),
                ),
            )
        )
    return dict(takes=result)


def read_meter(path):
    p = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "info",
            "-i",
            str(path),
            "-af",
            "ebur128=peak=true:framelog=verbose",
            "-f",
            "null",
            "-",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=900,
    )
    log = p.stderr[-4096:].decode("utf8", "replace")
    loud = re.findall(r"I:\s*(-?\d+(?:\.\d+)?) LUFS", log)
    peak = re.findall(r"Peak:\s*(-?\d+(?:\.\d+)?) dBFS", log)
    require(
        not p.returncode and loud and peak,
        "Check loudness measurement support and audible program material.",
    )
    return dict(lufs=float(loud[-1]), truePeakDb=float(peak[-1]))


def source_bed(spec, out, n):
    ep = spec["episode"]
    asset = spec["effects"]
    require(
        asset["sha"] == ep["draft"]["bed"]["sha"],
        "Music and effects changed. Reconnect the approved stem.",
    )
    f = asset_path(spec, asset)
    require(
        f.suffix.lower() in (".wav", ".flac"),
        "Use lossless stereo WAV or FLAC for music and effects.",
    )
    name = out / "effects.wav"
    require(
        normalized(f, name, 2, n / RATE + 0.01) == n,
        "Music and effects must match the full file clock, including leading silence.",
    )
    return name


def duck_envelope(start, stop, events, depth):
    """Linear dB automation over the union of audible take intervals."""
    import numpy as np

    lead, tail = RATE // 20, RATE // 4
    envelope = np.zeros(stop-start, dtype=np.float32)
    for a,b,*_ in events:
        if a-lead >= stop:
            break
        if b+tail <= start:
            continue
        left, right = max(start,a-lead), min(stop,b+tail)
        t = np.arange(left,right,dtype=np.int64)
        gain = np.minimum(1, np.minimum((t-a+lead)/lead, (b+tail-t)/tail))
        part = envelope[left-start:right-start]
        np.maximum(part,gain,out=part)
    return np.power(10, -depth*envelope[:,None]/20)


def phase_stats(block):
    import numpy as np
    left,right = np.asarray(block,dtype=np.float64).T
    return np.array([left@left,right@right,left@right])


def correlation(totals):
    left,right,cross = totals
    return round(float(cross / (left*right)**0.5),5) if left and right else None


@lru_cache(maxsize=12)
def denoise_chain(reduction):
    """Measure the installed filter's delay, then flush its tail before trimming it."""
    import numpy as np

    noise = f"afftdn=nr={reduction}:nf=-45"
    raw = ff(
        "-f", "lavfi", "-i", r"aevalsrc=if(eq(n\,480)\,0.9\,0):s=48000:d=0.2",
        "-af", noise, "-f", "f32le", "pipe:1", timeout=15,
        why="FFmpeg noise reduction unavailable. Set noise reduction to zero to bypass.",
    )
    signal = np.frombuffer(raw, dtype="<f4")
    pulses = np.flatnonzero(np.abs(signal) > 0.5)
    require(
        signal.size == 9600 and pulses.size == 1 and 480 <= pulses[0] <= 5280,
        "Cannot verify the timing of noise reduction. Set noise reduction to zero.",
    )
    delay = int(pulses[0]) - 480
    if not delay:
        return noise
    return f"apad=pad_len={delay},{noise},atrim=start_sample={delay},asetpts=PTS-STARTPTS"


def voice_filters(settings):
    """Apply one sample-aligned insert chain to every take of a character."""
    from .core import number

    filters = []
    presence = number(settings.get("presence", 0), -6, 6)
    threshold = number(settings.get("threshold", 0), -36, 0)
    deess = number(settings.get("deess", 0), 0, 100)
    reduction = number(settings.get("noise", 0), 0, 12)
    if reduction:
        filters.append(denoise_chain(reduction))
    if presence:
        filters.append(f"equalizer=f=3500:t=q:w=1:g={presence}")
    if deess:
        filters.append(f"deesser=i={deess / 100}:m=0.5:f=0.5")
    if threshold:
        filters.append(
            f"acompressor=threshold={10 ** (threshold / 20):.9f}:ratio=3:attack=10:release=120"
        )
    return ",".join(filters)


def render_voice(path, first, samples, filters):
    """Process a whole trimmed take so dynamics never reset at a mix block boundary."""
    import numpy as np

    require(0 < samples <= RATE * 120, "Check the recorded take length.")
    chain = (
        f"atrim=start_sample={first}:end_sample={first + samples},"
        f"aformat=sample_fmts=dblp:sample_rates={RATE}:channel_layouts=mono,{filters}"
    )
    raw = ff(
        "-f", "wav", "-i", path, "-map", "0:a:0", "-af", chain,
        "-f", "f32le", "pipe:1",
        timeout=180,
        why="Voice processing failed. Check FFmpeg filter support or bypass character effects.",
    )
    require(len(raw) == samples * 4, "Voice processing changed the selected duration.")
    data = np.frombuffer(raw, dtype="<f4").reshape(-1, 1)
    require(np.isfinite(data).all(), "Voice processing produced invalid samples.")
    return data


def mix(spec, out, report):
    """Accumulate in floating point by short blocks. Fail release on clip or incomplete cast."""
    import numpy as np
    from contextlib import ExitStack

    ep = spec["episode"]
    d = ep["draft"]
    c = spec["results"]["conform"]["clock"]
    casting.work_ready(ep)
    n = mix_samples(c)
    require(
        n * 6 < 4200000000, "Split this production into shorter acts for WAV stems."
    )
    preview = result_file(spec, "render", "review.mp4")
    space(out, n * 17 + 128 * MIB + preview.stat().st_size + int(n * 0.6))
    spoken = casting.spoken(d)
    missing = []
    issues = []
    events = []
    for row in spoken:
        choice = d["selected"].get(row["id"])
        if not choice:
            missing.append(row["id"])
            continue
        require(
            choice["basis"] == casting.line_basis(ep, row),
            "Re-select a take for the current dialogue.",
        )
        f = safe(
            Path(spec["root"]), "editions", choice["job"], choice["file"], file=True
        )
        require_file(f, choice["sha"])
        for flag, active in (
            ("Check cast permission", choice["scope"] != "release"),
            ("Clipped source", choice["clip"]),
            ("Pickup requested", any(casting.pickup_requested(d, row["id"], job)
                                     for job in (choice["job"],*choice.get("parents",[])))),
            ("Overrun", casting.fit_ms(choice["start"], choice["samples"], row["out"]) > 0),
        ):
            if active:
                issues.append(dict(cue=row["id"], reason=flag))
        events.append((choice["start"], choice["start"] + choice["samples"], choice, f))
    require(events, "Choose at least one reviewed performance.")
    require(
        all(0 <= a < b <= n for a, b, _, _ in events),
        "Some audio falls outside the program clock.",
    )
    report("Checking the session and stems", 10)
    bed = source_bed(spec, out, n) if d["bed"] else None
    bus = d.get("bus",{})
    speakers = {r["id"]:r["speaker"] for r in spoken if r["id"] in d["selected"]}
    stems = {name:f"character-{index:03}.wav"
             for index,name in enumerate(sorted(set(speakers.values())),1)} if bus.get("stems") else {}
    require(len(stems)<=32,"Export up to 32 separate characters per session.")
    if stems:
        space(out, n*(17+3*len(stems)) + 128*MIB + preview.stat().st_size + int(n*0.6))
    active = set(speakers.values())
    inserts = {
        name: voice_filters(settings)
        for name, settings in bus.get("effects", {}).items() if name in active
    }
    # Keep only takes spanning blocks. Bound by bytes, without evicting other
    # overlapping performances if a particularly dense scene exceeds the cap.
    processed = {}
    cached_bytes = 0
    phase = np.zeros(3)
    peaks = [0.0, 0.0]
    sorted_events = sorted(events, key=lambda item: item[0])
    with ExitStack() as stack:
        effect = stack.enter_context(wave.open(str(bed), "rb")) if bed else None
        dialogue = stack.enter_context(wave.open(str(out / "dialogue.wav"), "wb"))
        dialogue.setparams((1, 3, RATE, 0, "NONE", "NONE"))
        if effect:
            final = stack.enter_context(wave.open(str(out / "english-mix.wav"), "wb"))
            final.setparams((2, 3, RATE, 0, "NONE", "NONE"))
        writers = {}
        for character, name in stems.items():
            f = stack.enter_context(wave.open(str(out/name),"wb"))
            f.setparams((1,3,RATE,0,"NONE","NONE"))
            writers[character] = f
        pos = 0
        pending = []
        for start in range(0, n, RATE * 4):
            stop = min(n, start + RATE * 4)
            if start % (RATE * 28) == 0:
                report("Placing dialogue by sample", 18 + 64 * start / n)
            block = np.zeros((stop - start, 1), np.float32)
            channels = {}
            pending = [event for event in pending if event[1] > start]
            while pos < len(sorted_events) and sorted_events[pos][0] < stop:
                pending.append(sorted_events[pos])
                pos += 1
            for a, b, choice, path in pending:
                left, right = max(a, start), min(b, stop)
                character = speakers[choice["cue"]]
                filters = inserts.get(character)
                first = choice["trim"] * 48 + choice.get("trimExtra", 0)
                if filters:
                    key = choice["cue"]
                    take = processed.get(key)
                    if take is None:
                        take = render_voice(path, first, b - a, filters)
                        if b > stop and cached_bytes + take.nbytes <= 2 * RATE * 120 * 4:
                            processed[key] = take
                            cached_bytes += take.nbytes
                    elif b <= stop:
                        cached_bytes -= processed.pop(key).nbytes
                    data = take[left - a:right - a].copy()
                    del take
                else:
                    with wave.open(str(path), "rb") as src:
                        src.setpos(first + left - a)
                        data = read24(src, right - left)
                require(
                    len(data) == right - left,
                    "A performance ended before its recorded out point.",
                )
                data *= 10 ** (choice["gain"] / 20)
                block[left-start:right-start] += data
                if writers:
                    if character not in channels:
                        channels[character] = np.zeros_like(block)
                    channels[character][left-start:right-start] += data
            if writers:
                silence = np.zeros_like(block)
                for character, writer in writers.items():
                    layer = channels.get(character,silence)
                    if abs(layer).max() >= 1:
                        require(False, "Reduce the level of a clipping character track.")
                    write24(writer,layer)
            peaks[0] = max(peaks[0], float(abs(block).max()))
            write24(dialogue, block)
            if effect:
                background = read24(effect, stop - start)
                if bus.get("duck"):
                    background *= duck_envelope(start,stop,sorted_events,bus["duck"])
                stereo = background * 10 ** (d["bedGain"] / 20) + block * (
                    2**-0.5 * 10 ** (d["dialogueGain"] / 20)
                )
                peaks[1] = max(peaks[1], float(abs(stereo).max()))
                phase += phase_stats(stereo)
                write24(final, stereo)
    processed.clear()
    for name, ch in (("dialogue.wav", 1), ("english-mix.wav", 2), ("effects.wav", 2),
                     *((name,1) for name in stems.values())):
        if not bed and ch == 2:
            continue
        with wave.open(str(out / name), "rb") as f:
            require(
                (f.getframerate(), f.getsampwidth(), f.getnchannels(), f.getnframes())
                == (RATE, 3, ch, n),
                "Final stem header or duration changed.",
            )
    report("Measuring true peak and loudness", 89)
    meter = read_meter(out / ("english-mix.wav" if bed else "dialogue.wav"))
    if any(v >= 1 for v in peaks) or meter["truePeakDb"] > -1:
        issues.append(dict(cue=None, reason="Reduce level for peak headroom"))
    phase_value = correlation(phase)
    if phase_value is not None and phase_value < -0.6:
        issues.append(dict(cue=None, reason="Check channel polarity and mono compatibility"))
    if bed and bus.get("lufs") and abs(meter["lufs"]-bus["lufs"]) > 1:
        issues.append(dict(cue=None, reason="Adjust balance to within 1 LU of the selected target"))
    report_data = dict(
        characterStems=stems,
        voiceFilters={name: value for name, value in inserts.items() if value},
        stereoCorrelation=phase_value,
        bus=bus,
        complete=bool(bed and not missing and not issues),
        dialogueOnly=not bed,
        samples=n,
        rate=RATE,
        placed=len(events),
        missing=missing,
        issues=issues,
        meter=meter,
        peaks=peaks,
    )
    record(
        out / "mix.json",
        report_data
        | dict(
            placements=d["selected"],
            music=d["bed"],
            bedGain=d["bedGain"],
            dialogueGain=d["dialogueGain"],
        ),
    )
    report("Checking sync on the performance preview", 94)
    # Copy the already measured picture timestamps. The listening copy is lossy.
    # Studio masters and placement evidence always use the PCM stems.
    audition = out / "performance.mp4"
    ff(
        "-copyts",
        "-i",
        preview,
        "-i",
        out / ("english-mix.wav" if bed else "dialogue.wav"),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-aac_coder",
        "fast",
        "-b:a",
        "256k",
        "-movflags",
        "+faststart",
        audition,
    )
    metadata = probe(["-i", audition], "-show_streams", "-count_frames")["streams"]
    require(
        len(metadata) == 2
        and int(metadata[0]["nb_read_frames"]) == c["frames"]
        and abs(float(metadata[0]["start_time"]) * 1000 - c["lead"]) <= 1
        and abs(float(metadata[1]["start_time"]) * 1000) <= 1
        and abs(float(metadata[1]["duration"]) * 1000 - c["end"]) <= 24,
        "The performance preview changed the measured clock.",
    )
    return report_data
