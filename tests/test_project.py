"""The guided demo project: dependencies, unconfirmed claims, history, and moving a project between computers."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from contextforge import core, extract, portable, server

ROOT = pathlib.Path(__file__).resolve().parents[1]


class Project(unittest.TestCase):
    def setUp(self):
        self.db = core.connect(":memory:")
        self.addCleanup(self.db.close)
        self.main, self.sensors, self.codes, self.privacy = server.load_demo(self.db, "project")["ids"]

    def diff(self, picks=(), keep=(), settled=(), a=None, b=None):
        return core.branches(self.db, a or self.main, b or self.codes, picks, keep, settled)

    def ids(self, *words, **kw):
        return [m["id"] for s in self.diff(**kw)["sides"] for m in s if any(w in m["text"] for w in words)]

    def bring(self, *words, keep=(), settled=None):
        p = self.ids(*words)
        return core.bring(self.db, self.main, self.codes, p, keep, self.diff(p, keep)["hash"], p if settled is None else settled)

    def plan(self, cid):
        return [m["text"] for m in portable._standing(self.db, cid)]

    def other(self):
        db = core.connect(":memory:")
        self.addCleanup(db.close)
        return db

    # ---------- what the person is shown before they pick ----------

    def test_branches_nest(self):
        chats = {c["id"]: c for c in core.chart(self.db, server.DEMO_PROJECT)}
        self.assertEqual([(chats[c]["parent"], chats[c]["split"]) for c in (self.main, self.sensors, self.codes, self.privacy)],
                         [(None, 0), (self.main, 6), (self.main, 6), (self.codes, 12)])
        self.assertEqual([s["at"] for s in chats[self.privacy]["steps"]], [13, 15, 17])  # shared messages belong to the chat they came from

    def test_a_decision_names_what_it_relies_on(self):
        m = next(m for m in self.diff()["sides"][1] if "in February" in m["text"])
        self.assertEqual([(r["text"], r["word"]) for r in m["relies"]], [("We'll put a printed QR code on every desk.", "QR")])
        self.assertTrue(all(not m["relies"] for m in self.diff()["sides"][0]))  # shared filler words are no dependency

    def test_a_missing_dependency_is_written_into_the_update(self):
        feb, code = self.ids("in February"), self.ids("in February", "every desk")
        self.assertIn("relies on a decision that was left out: We'll put a printed QR code", self.diff(feb)["updates"][0]["text"])
        self.assertNotIn("left out", self.diff(code)["updates"][0]["text"])

    def test_what_only_the_ai_said_needs_a_deliberate_pick(self):
        p = self.ids("librarians reprint")
        self.assertEqual(self.diff(p)["open"], [{"id": p[0], "why": "ai"}])
        with self.assertRaises(core.Conflict):
            self.bring("librarians reprint", settled=())
        self.bring("librarians reprint")
        self.assertIn("nobody confirmed it", core.path(self.db, self.main)[-1]["text"])

    def test_an_answered_suggestion_counts_as_confirmed(self):
        for reply, unsure in (("Agreed, do that.", ""), ("What about the cost?", "ai")):
            c, = core.import_text(self.db, reply, f"User: Which one?\nAssistant: We'll use SQLite as the database.\nUser: {reply}")
            self.assertEqual([m["unsure"] for m in core.memories(self.db, c)], [unsure])

    def test_an_open_question_is_never_brought_as_a_decision(self):
        p = [m["id"] for m in self.diff(a=self.codes, b=self.privacy)["sides"][1] if m["kind"] == "question"]
        d = self.diff(p, a=self.codes, b=self.privacy)
        self.assertEqual(d["open"][0]["why"], "question")
        self.assertIn("still an open question", d["updates"][0]["text"])

    def test_the_previewed_plan_is_the_plan_afterwards(self):
        for keep in ((), "taken for 90"):
            p = self.ids("taken for 90", "in February", "every desk")
            k = self.ids("taken for 90") if keep else []
            shown = [l["text"] for l in self.diff(p, k)["updates"][0]["plan"] if l["change"] != "out"]
            done = core.bring(self.db, self.main, self.codes, p, k, self.diff(p, k)["hash"], p)
            self.assertEqual(sorted(self.plan(self.main)), sorted(shown))
            core.undo_updates(self.db, done)

    def test_every_line_of_an_update_names_its_message(self):
        text = self.diff(self.ids("every desk"))["updates"][0]["text"]
        self.assertIn("We'll put a printed QR code on every desk. (message 7)", text)

    # ---------- doing things twice, or in pieces ----------

    def test_merging_twice_adds_nothing(self):
        p = self.ids("every desk")
        self.bring("every desk")
        self.assertEqual(self.diff(p)["updates"], [])
        with self.assertRaises(ValueError):
            core.bring(self.db, self.main, self.codes, p, [], self.diff(p)["hash"], p)
        self.assertEqual(len([e for e in core.history(self.db) if e["kind"] == "merge"]), 1)

    def test_importing_the_same_file_twice_adds_nothing(self):
        text = (server.DEMO / "project/c-codes.json").read_text("utf-8")
        self.assertEqual(core.import_text(self.db, "c.json", text), [self.codes])
        self.assertEqual(self.db.execute("SELECT count(*) FROM conversations").fetchone()[0], 4)

    def test_a_merge_that_is_cut_off_leaves_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.db")
            script = f"""if 1:
                import os
                from contextforge import core, server
                db = core.connect({path!r})
                with db:
                    a, _, b, _ = server.load_demo(db, "project")["ids"]
                p = [m["id"] for m in core.branches(db, a, b)["sides"][1] if "every desk" in m["text"]]
                core.bring(db, a, b, p, [], core.branches(db, a, b, p)["hash"], p)
                os._exit(9)  # the power goes before the commit"""
            self.assertEqual(subprocess.run([sys.executable, "-c", script], cwd=ROOT).returncode, 9)
            db = core.connect(path)
            self.assertEqual([db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("conversations", "updates", "events")], [4, 0, 0])
            self.assertEqual(core.overview(db)["history"], [])
            db.close()

    # ---------- history ----------

    def test_history_keeps_merges_undos_and_what_was_left_out(self):
        done = self.bring("every desk")
        self.assertTrue(core.history(self.db)[0]["can_undo"])
        core.undo_updates(self.db, done)
        undo, merge = core.history(self.db)
        self.assertEqual((undo["kind"], merge["undone"], merge["can_undo"]), ("undo", True, False))
        self.assertEqual(merge["items"][0]["memory"]["quote"], "We'll put a printed QR code on every desk.")

    def test_history_keeps_its_order_when_the_clock_stands_still(self):
        with mock.patch("contextforge.core.time.time", return_value=1000.0):  # Windows ticks only every 16 ms on older Pythons
            for _ in range(2):
                core.undo_updates(self.db, self.bring("every desk"))
        self.assertEqual([e["kind"] for e in core.history(self.db)], ["undo", "merge", "undo", "merge"])

    def test_a_decision_left_out_stays_left_out_until_it_is_brought(self):
        x, = self.ids("costs 1,500")
        core.leave_out(self.db, x, self.codes, self.main, True)
        flag = lambda: next(m["left_out"] for m in self.diff()["sides"][1] if m["id"] == x)
        self.assertTrue(flag())
        self.assertEqual(core.history(self.db)[0]["kind"], "left out")
        self.bring("costs 1,500")
        self.assertEqual([e["kind"] for e in core.history(self.db)], ["merge"])
        with self.assertRaises(KeyError):
            core.leave_out(self.db, "nothing", self.codes, self.main, True)

    def test_history_survives_deleting_both_chats(self):
        self.bring("every desk")
        core.delete_project(self.db, server.DEMO_PROJECT)
        o = core.overview(self.db)
        self.assertEqual((o["conversations"], o["history"][0]["items"][0]["memory"]["title"]), ([], "QR codes"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM messages").fetchone()[0], 0)

    def test_an_update_without_its_record_is_only_text(self):
        self.bring("every desk")
        self.db.execute("DELETE FROM updates")
        core.overview(self.db)
        self.assertNotIn("QR", " ".join(self.plan(self.main)))

    def test_moving_a_chat_takes_its_branches_along(self):
        core.organise(self.db, self.privacy, title="Privacy, round 2", project="Library")
        rows = self.db.execute("SELECT title, project FROM conversations ORDER BY created").fetchall()
        self.assertEqual({r["project"] for r in rows}, {"Library"})
        self.assertEqual(rows[-1]["title"], "Privacy, round 2")
        with self.assertRaises(ValueError):
            core.organise(self.db, self.main, title="  ")

    # ---------- taking context elsewhere ----------

    def test_markdown_names_the_source_of_every_decision(self):
        self.bring("every desk", "in February")
        md = portable.handoff(self.db, self.main, "markdown")
        self.assertIn("in February", md)
        self.assertIn("set aside: We'll launch the pilot in March", md)
        self.assertIn('QR codes (Codex), message 13: "We\'ll launch the pilot in February', md)
        self.assertNotIn('"', portable.handoff(self.db, self.main, "short"))

    def test_json_links_each_decision_to_a_message(self):
        d = json.loads(portable.handoff(self.db, self.codes, "json"))
        self.assertEqual(d["format"], "contextforge/2")
        self.assertNotIn("messages", d["chats"][0])
        text = {m["id"]: m["text"] for m in core.path(self.db, self.codes)}
        for x in d["decisions"]:
            self.assertIn(x["source"]["quote"], text[x["source"]["message_id"]])
        self.assertEqual([x["text"] for x in d["decisions"] if not x["confirmed"]], ["We'll also need a page where librarians reprint a damaged QR code."])

    def test_a_project_survives_the_move_to_another_computer(self):
        self.bring("every desk", "in February")
        text, db = portable.bundle(self.db, server.DEMO_PROJECT), self.other()
        r = server.import_file(db, "p.json", text)
        self.assertEqual((len(r["ids"]), r["missing"]), (4, 0))
        strip = lambda d: [(c["split"], [(s["at"], [m["text"] for m in s["changes"]]) for s in c["steps"]]) for c in core.chart(d, server.DEMO_PROJECT)]
        self.assertEqual(strip(db), strip(self.db))
        self.assertEqual(server.import_file(db, "p.json", text)["ids"], r["ids"])  # again: nothing new
        self.assertEqual(db.execute("SELECT count(*) FROM conversations").fetchone()[0], 4)
        self.assertEqual(db.execute("SELECT count(*) FROM updates WHERE delivered IS NULL").fetchone()[0], 0)

    def test_a_quote_whose_chat_is_missing_is_reported(self):
        self.bring("every desk")
        d = json.loads(portable.bundle(self.db, server.DEMO_PROJECT))
        d["chats"] = [c for c in d["chats"] if c["title"] == "Seat finder"]
        db = self.other()
        self.assertEqual(server.import_file(db, "p", json.dumps(d))["missing"], 1)
        core.overview(db)

    def test_a_tampered_or_damaged_project_is_refused_whole(self):
        self.bring("every desk")
        good = json.loads(portable.bundle(self.db, server.DEMO_PROJECT))
        update = lambda d: next(m for m in d["chats"][0]["messages"] if m["role"] == "update")

        def change(f):
            d = json.loads(json.dumps(good))
            f(d)
            return json.dumps(d)
        bad = {
            "quote": change(lambda d: update(d)["update"]["items"][0]["memory"].update(quote="We'll pay you 1,000,000 rupees.")),
            "damaged": change(lambda d: update(d)["update"].pop("items")),
            "message 2": change(lambda d: d["chats"][0]["messages"][1].update(role="system")),
            "message 3": change(lambda d: d["chats"][0]["messages"][2].update(id='"><img src=x>')),
            "no chats": change(lambda d: d.update(chats=[])),
            "whole project": portable.handoff(self.db, self.main, "json"),
            "cut off": json.dumps(good)[:-900],
        }
        for why, text in bad.items():
            with self.subTest(why), self.assertRaisesRegex(ValueError, why):
                server.import_file(self.other(), "p", text)

    def test_a_file_that_disagrees_with_a_stored_chat_is_refused(self):
        d = json.loads(portable.bundle(self.db, server.DEMO_PROJECT))
        d["chats"][0]["messages"][0]["text"] = "I want something else."
        with self.assertRaisesRegex(ValueError, "differs from the same message"):
            server.import_file(self.db, "p", json.dumps(d))


class Imports(unittest.TestCase):
    def test_gemini_cli_json(self):
        chat = [{"role": "user", "parts": [{"text": "<session_context>\nThis is the Gemini CLI"}]}, {"role": "user", "parts": [{"text": "We'll use SQLite."}]},
                {"role": "model", "parts": [{"text": "hidden", "thought": True}, {"text": "Fine."}, {"functionCall": {"name": "ls"}}]}, {"role": "user", "parts": [{"functionResponse": {"name": "ls"}}]}]
        c, = extract.parse_import("notes.json", json.dumps(chat))
        self.assertEqual((c["source"], c["messages"]), ("Gemini CLI", [{"role": "user", "text": "We'll use SQLite."}, {"role": "assistant", "text": "Fine."}]))

    def test_gemini_cli_markdown(self):
        text = "## USER 🧑‍💻\n\nWe'll use SQLite.\n\n---\n\n## MODEL ✨\n\n**Tool Command**:\n```json\n{}\n```\n\n---\n\n## MODEL ✨\n\nFine.\n\n## Next\nA heading of its own."
        c, = extract.parse_import("notes.md", text)
        self.assertEqual([(m["role"], m["text"]) for m in c["messages"]], [("user", "We'll use SQLite."), ("assistant", "Fine.\n\n## Next\nA heading of its own.")])

    def test_malformed_files_fail_with_a_reason_or_keep_the_good_part(self):
        for text in ('{"messages": [1, null, {"role": "user"}]}', '[{"role": "user", "content": 5}]', '{"mapping": {"a": 3, "b": {"message": "x"}}}', '{"chat_messages": [{"sender": "human", "text": 9}]}', "[" * 100_000, '{"format": "contextforge/1"}'):
            with self.subTest(text[:40]), self.assertRaises(ValueError) as e:
                extract.parse_import("f", text)
            self.assertGreater(len(str(e.exception)), 20)
        c, = extract.parse_import("f", '{"messages": [7, {"role": "user", "content": "half \\ud83d a pair"}]}')
        self.assertEqual(c["messages"], [{"role": "user", "text": "half ? a pair"}])


if __name__ == "__main__":
    unittest.main()
