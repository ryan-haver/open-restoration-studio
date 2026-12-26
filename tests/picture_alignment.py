"""M2 recheck. Score the preserved and corrected bands independently on every frame."""

from __future__ import annotations
import argparse
import asyncio
from fractions import Fraction as F
from pathlib import Path

from picture_cases import numbered, numbers, shot
from desk_regression import media, change, checked, accept
from desk.core import code, digest, record
from desk.media import decoded_hash, ff
from desk.runner import Runner
from desk.store import Store


async def exercise(root, mode):
    root.mkdir(parents=True)
    st = Store(root)
    q = Runner(st)
    q.start()
    try:
        iv = mode.startswith("telecine")
        n = 72 if iv else 100
        fps = (
            F(24)
            if mode == "telecine30"
            else F(30000, 1001)
            if mode == "ntsc"
            else F(24000, 1001)
        )
        raw = root / "raw.mkv"
        numbered(raw, n, fps, "telecine" if iv else "progressive")
        path = root / "assets" / "shifted.mkv"
        ff("-i", raw, "-map", "0", "-c", "copy", "-output_ts_offset", "0.2", path)
        audio = decoded_hash(["-i", path], 0)
        ep = media(st, path)
        ep = await checked(st, q, ep, "probe")
        ep = change(
            st,
            ep,
            "confirm",
            fields="telecine" if iv else "progressive",
            confirmed=True,
            phase=2,
            order="tff",
        )
        ep = await checked(st, q, ep, "conform")
        ref = st.results(ep)["conform"]
        c = ref["clock"]
        origin = root / "editions" / ep["versions"]["conform"] / "reference.mkv"
        assert (
            c["frames"] == n
            and c["lead"] == 200
            and F(*c["fps"]) == fps
            and c["audioDifferenceMs"] == 0
        ), c
        assert numbers(origin) == list(range(n))
        assert audio == ref["pcm24"] == decoded_hash(["-i", origin], 0)
        if not iv:
            a = 2
            replacement = root / "assets" / "shifted.mp4"
            rid = code()
            ff(
                "-i",
                origin,
                "-an",
                "-vf",
                f"trim=start_frame={a},vflip,settb=1/{fps.numerator},setpts=N*{fps.denominator}",
                "-c:v",
                "libx264",
                "-crf",
                "13",
                "-bf",
                "0",
                "-fps_mode",
                "passthrough",
                "-enc_time_base",
                f"1:{fps.numerator}",
                "-video_track_timescale",
                fps.numerator,
                "-bsf:v",
                f"setts=duration={fps.denominator}",
                replacement,
            )
            ep = st.asset(
                ep["id"],
                ep["rev"],
                dict(
                    id=rid,
                    episode=ep["id"],
                    role="correction",
                    file=replacement.name,
                    sha=digest(replacement),
                    size=replacement.stat().st_size,
                    name=replacement.name,
                ),
            )
            protect = dict(x=0, y=0, w=320, h=32, label="Original upper band")
            ep = change(
                st,
                ep,
                "shots",
                ranges=[
                    shot(0, a),
                    shot(
                        a,
                        n,
                        "artist",
                        [protect],
                        replacement=rid,
                        checked=True,
                        provenance="Flipped lower frame numbers",
                    ),
                ],
            )
        ep = change(st, ep, "recipe", treatment="scale", size=0)
        ep = await checked(st, q, ep, "sample")
        ep = accept(st, ep, "sample")
        ep = await checked(st, q, ep, "render")
        final = root / "editions" / ep["versions"]["render"] / "picture.mkv"
        assert decoded_hash(["-i", final], 0) == audio
        assert st.results(ep)["render"]["clock"]["lead"] == 200
        band = numbers(final)
        discrepancies = [(i, v) for i, v in enumerate(band) if i != v]
        assert len(band) == n and not discrepancies, (
            len(discrepancies),
            discrepancies[:5],
        )
        if not iv:
            assert numbers(final, 208)[a:] == list(range(a, n))
        return dict(
            count=n,
            lead=c["lead"],
            rate=c["fps"],
            audioDifference=c["audioDifferenceMs"],
            pcm24=audio,
            originalBandVerified=n,
            correctedBandVerified=0 if iv else n - a,
            source=ref["source"]["frames"],
            flags=0,
        )
    finally:
        await q.close()
        st.close()


async def main(a):
    home = a.out.resolve()
    home.mkdir(parents=True)
    results = {}
    for k in a.cases:
        results[k] = await exercise(home / k, k)
        record(home / "passed.json", results)
        print(k, "OK", results[k]["count"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--cases",
        nargs="+",
        default=["film", "ntsc", "telecine", "telecine30"],
        choices=["film", "ntsc", "telecine", "telecine30"],
    )
    asyncio.run(main(parser.parse_args()))
