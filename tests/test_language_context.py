"""Project-scoped translation memory with approved, attributable examples."""

import shutil
import sqlite3
import subprocess
import unittest
from pathlib import Path

from desk import language, notes, store
from desk.core import Problem, code, encode


class TranslationContext(unittest.TestCase):
    def setUp(self):
        self.st = object.__new__(store.Store)
        self.st.db = sqlite3.connect(":memory:")
        self.st.db.row_factory = sqlite3.Row
        self.addCleanup(self.st.db.close)
        self.st.db.executescript(store.DDL + notes.SCHEMA)
        self.project = self.st.project(dict(name="Series", mode="manual", language="Other"))
        self.current = self.st.episode(self.project["id"], dict(name="Now"))
        term = dict(
            bookRev=0, english="Elder", source="師父", aliases="Teacher, 师父",
            address="Master, Sir", dialect="Cantonese", pronunciation="si1 fu6",
        )
        notes.edit(self.st, self.current, "saveTerm", term)
        self.sample = {
            "id": "a", "speaker": "Teacher", "kind": "dialogue", "source": "Which way?",
            "en": "Which way?", "in": 540, "meaning": "A student asks for directions.",
        }

    def publish(self, cues, *, project=None, lang="Other", title="Earlier"):
        ep = self.st.episode(project or self.project["id"], dict(name=title))
        ep["language"] = lang
        ep["draft"]["cues"] = cues
        ep["versions"]["language"] = code()
        ep["signatures"]["language"] = {"digest": language.signed_basis(ep)}
        self.save(ep)
        return ep

    def save(self, ep):
        self.st.sql("UPDATE episodes SET data=? WHERE id=?", encode(ep), ep["id"])

    def lookup(self, *, value="Which way?", **kw):
        return notes.memory(self.st, self.current, value, True, **kw)

    def test_context_survives_fifty_unrelated_exact_matches(self):
        self.publish([dict(self.sample, id=str(i), speaker="Other") for i in range(53)])
        closer = self.publish([self.sample], title="Relevant")
        examples = self.lookup(speaker="师父", kind="dialogue")
        self.assertEqual(len(examples), 50)
        self.assertEqual(examples[0]["episodeId"], closer["id"])
        self.assertEqual(examples[0]["episode"], "Relevant")
        self.assertEqual(examples[0]["edition"], closer["versions"]["language"])
        self.assertEqual(examples[0]["meaning"], self.sample["meaning"])
        self.assertFalse(examples[0]["warnings"])
        self.assertTrue(examples[1]["warnings"])
        self.assertEqual(self.lookup()[0]["episode"], "Earlier")

    def test_alias_ambiguity_and_type_mismatch(self):
        self.publish([self.sample])
        self.assertFalse(self.lookup(speaker="Elder")[0]["warnings"])
        notes.edit(self.st, self.current, "saveTerm",
                   dict(bookRev=1, source="老師", english="Teacher", aliases="Tutor"))
        record = self.lookup(speaker="Elder", kind="sign")[0]
        self.assertEqual(len(record["warnings"]), 2)
        self.assertLess(self.lookup(value="Which way!")[0]["similarity"], 100)
        with self.assertRaises(Problem):
            self.lookup(kind="not-a-cue")
        term = notes.book(self.st, "series." + self.project["id"])["entries"][0]
        self.assertEqual(term["address"], "Master, Sir")
        self.assertEqual(term["pronunciation"], "si1 fu6")

    def test_out_of_scope_stale_and_withdrawn_examples_disappear(self):
        other = self.st.project(dict(name="Different", mode="manual", language="Other"))
        self.publish([self.sample], project=other["id"])
        self.publish([self.sample], lang="Another")
        stale = self.publish([self.sample.copy()])
        stale["draft"]["cues"][0]["en"] = "Changed"
        self.save(stale)
        self.assertFalse(self.lookup())
        withdrawn = self.publish([self.sample])
        self.assertEqual(len(self.lookup()), 1)
        withdrawn["signatures"].clear()
        self.save(withdrawn)
        self.assertFalse(self.lookup())

    @unittest.skipUnless(shutil.which("node"), "Episode checks require Node")
    def test_continuity_checks(self):
        subprocess.run(["node", str(Path(__file__).with_name("language-context.mjs"))], check=True)
