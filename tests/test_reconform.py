"""Edition-to-edition subtitle timing, without modifying the source."""

import tempfile
import unittest
from pathlib import Path

from desk.core import Conflict, Problem, code, encode
from desk.reconform import boundary, preview, remap
from desk.store import Store


def clock(frames=200, lead=40, fps=(25, 1)):
    c = dict(frames=frames, lead=lead, fps=fps)
    c["end"] = lead + round(frames * 1000 * fps[1] / fps[0])
    return c


def cue(start, stop, text="Line"):
    return {"id": code(), "in": start, "out": stop, "en": text, "sdh": "[wind]"}


def prepare(st, project, name):
    ep = st.episode(project, dict(name=name))
    with st.db:
        jid = code()
        ep["versions"]["conform"] = jid
        st.sql(
            "INSERT INTO jobs(id,episode,rev,kind,state,queued,fingerprint,inputs,result) "
            "VALUES(?,?,1,'conform','done','','','',?)",
            jid,
            ep["id"],
            encode(dict(clock=clock(), localSize=[80, 60])),
        )
        st.update(ep, "fixture", {})
    return ep


class CutMap(unittest.TestCase):
    def test_repeat_and_removed(self):
        before = [
            cue(40, 240),
            cue(240, 320),
            cue(440, 500),
            cue(500, 550),
            cue(640, 700),
        ]
        moved, skipped = remap(
            clock(), clock(80, 10), [[0, 5, 10], [6, 8, 0], [10, 12, 5]], before
        )
        self.assertEqual([i for i, r in moved], [3, 1])
        self.assertEqual(
            [(r["in"], r["out"]) for i, r in moved], [(210, 270), (410, 610)]
        )
        self.assertEqual(
            skipped,
            [
                [2, "No matching range"],
                [4, "Crosses an edit"],
                [5, "No matching range"],
            ],
        )
        self.assertTrue(
            all(
                "id" not in r and r["uncertain"] and r["sdh"] == "[wind]"
                for i, r in moved
            )
        )

    def test_adjacent_matches(self):
        moved, omitted = remap(clock(), clock(), [[100,200,100],[0,50,0],[50,100,50]],
                               [cue(2000,4100)])
        self.assertEqual(omitted, [])
        self.assertEqual(moved[0][1]["out"],4100)
        _, omitted = remap(clock(),clock(),[[0,50,0],[50,100,51]], [cue(2000,2100)])
        self.assertEqual(omitted, [[1, "Crosses an edit"]])

    def test_frame_precision(self):
        for rate in [
            (24, 1),
            (25, 1),
            (30, 1),
            (24000, 1001),
            (30000, 1001),
            (60000, 1001),
        ]:
            a, b = clock(100003, 73, rate), clock(100003, 11, rate)
            rows = [cue(boundary(a, i), boundary(a, i + 1)) for i in (0, 1001, 99999)]
            moved, omitted = remap(a, b, [[0, 100000, 3]], rows)
            self.assertFalse(omitted)
            self.assertEqual(
                [(r["in"], r["out"]) for _, r in moved],
                [(boundary(b, i + 3), boundary(b, i + 4)) for i in (0, 1001, 99999)],
            )

    def test_reject_ambiguous_or_malformed(self):
        for mapping in [
            [],
            [[0, 10, 5], [9, 12, 20]],
            [[0, 10, 0], [10, 11, 9]],
            [[0, 15, 199]],
            [[True, 8, 5]],
            [["0", 9, 4]],
            [[0, 0, 0]],
            [[1, 4]],
        ]:
            with self.assertRaises(Problem):
                remap(clock(), clock(), mapping, [])
        with self.assertRaises(Problem):
            remap(clock(), clock(fps=(24, 1)), [[0, 10, 0]], [])

    def test_transaction(self):
        with tempfile.TemporaryDirectory() as t:
            st = Store(Path(t))
            try:
                self.transactions(st)
            finally:
                st.close()

    def transactions(self, st):
        project = st.project(dict(name="Season", language="English", mode="manual"))[
            "id"
        ]
        a, b = (prepare(st, project, name) for name in ("Original", "New"))

        def save(ep, action, **kwargs):
            return st.change(ep["id"], ep["rev"], action, kwargs)

        a = save(a, "cues", cues=[cue(40, 240), cue(250, 310)])
        same = save(a, "cues", cues=a["draft"]["cues"])
        self.assertEqual(a["rev"], same["rev"])
        self.assertEqual(a["versions"], same["versions"])
        with self.assertRaises(Problem):
            save(a, "cues", cues=a["draft"]["cues"], alignment=code())
        request = dict(source=a["id"], mapping=[[0, 5, 10]])
        result = preview(st, b, request)
        request.update(ticket=result["ticket"], checked=True)
        with self.assertRaises(Problem):
            save(b, "applyMap", **request)
        request.update(omit=True)
        with self.assertRaises(Problem):
            save(b, "applyMap", **(request | dict(mapping=[[0, 5, 11]])))
        with self.assertRaises(Problem):
            preview(st, b, dict(source=b["id"]))
        other = st.project(dict(name="Other", language="English", mode="manual"))["id"]
        with self.assertRaises(Problem):
            preview(st, prepare(st, other, "Another"), request)
        a = save(a, "cues", cues=[cue(40, 240, "Revision"), cue(250, 310)])
        with self.assertRaises(Problem):
            save(b, "applyMap", **request)
        request.update(ticket=preview(st, b, request)["ticket"])
        changed = save(b, "applyMap", **request)
        with self.assertRaises(Conflict):
            save(b, "applyMap", **request)
        with self.assertRaises(Problem):
            preview(st, changed, request)
        (row,) = changed["draft"]["cues"]
        self.assertTrue(row["uncertain"])
        self.assertEqual(row["in"], 440)
        self.assertEqual(row["en"], "Revision")
        self.assertNotEqual(row["id"], a["draft"]["cues"][0]["id"])
        self.assertEqual(a, st.get(a["id"]))
        from desk.editorial import summary

        restored = save(
            changed, "undoEdit", seq=summary(st, b["id"])["undo"]["seq"], checked=True
        )
        self.assertEqual(restored["draft"]["cues"], [])
        self.assertEqual(a, st.get(a["id"]))
