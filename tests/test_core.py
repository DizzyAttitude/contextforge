import http.client
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from contextforge import core, extract, server


class Flow(unittest.TestCase):
    def setUp(self):
        self.db = core.connect(":memory:")
        self.addCleanup(self.db.close)
        server.load_demo(self.db, "chats")
        o = core.overview(self.db)
        self.a, self.b = (c["id"] for c in o["conversations"])
        self.ctx = o["contexts"][0]["id"]

    def pick(self, cid, *words):
        return [m["id"] for m in core.memories(self.db, cid) if any(w in m["text"] for w in words)]

    def preview(self, picks, choices=None, convs=None):
        return core.preview(self.db, self.ctx, convs or [self.a, self.b], picks, choices or {})

    def do(self, picks, choices=None):
        p = self.preview(picks, choices)
        return p, core.merge(self.db, self.ctx, [self.a, self.b], picks, choices or {}, p["hash"])

    def test_every_quote_is_verbatim(self):
        for cid in (self.a, self.b):
            text = {m["id"]: m["text"] for m in core.path(self.db, cid)}
            for m in core.memories(self.db, cid):
                self.assertIn(m["quote"], text[m["message_id"]])

    def test_finds_planted_clashes_and_agreement(self):
        _, f, clashes = core.compare(self.db, self.ctx, [self.a, self.b])
        self.assertEqual({(c["a_value"], c["b_value"]) for c in clashes},
                         {("SQLite", "PostgreSQL"), ("5 MB", "2 MB"), ("14 February", "28 February")})
        self.assertEqual([g["text"] for g in f.values() if len(g["sides"]) == 2], ["The app must work offline for a full day of recording."])

    def test_clash_blocks_even_when_other_side_is_not_picked(self):
        picks = self.pick(self.a, "SQLite")
        p = self.preview(picks)
        self.assertEqual(len(p["open"]), 1)
        with self.assertRaises(core.Conflict):
            core.merge(self.db, self.ctx, [self.a, self.b], picks, {}, p["hash"])

    def test_loser_is_set_aside_with_its_source(self):
        picks = self.pick(self.a, "SQLite") + self.pick(self.b, "PostgreSQL")
        key = self.preview(picks)["open"][0]
        p, commit = self.do(picks, {key: "a"})
        self.assertEqual(len(p["items"]), 1)
        self.assertIn("PostgreSQL", p["items"][0]["set_aside"][0]["text"])
        md = core.export(self.db, commit, "markdown")
        self.assertIn("set aside: We'll use PostgreSQL", md)
        self.assertIn("Volunteer interviews (ChatGPT), message 5", md)

    def test_picking_the_other_side_replaces_it(self):
        picks = self.pick(self.a, "SQLite")
        key = self.preview(picks)["open"][0]
        p = self.preview(picks, {key: "b"})
        self.assertIn("PostgreSQL", p["items"][0]["text"])
        self.assertEqual(len(self.preview(picks, {key: "both"})["items"]), 2)

    def test_agreement_keeps_both_sources(self):
        p = self.preview(self.pick(self.a, "work offline"))
        self.assertEqual({s["source"] for s in p["items"][0]["sources"]}, {"Claude", "ChatGPT"})

    def test_export_is_exactly_what_was_previewed(self):
        p, commit = self.do(self.pick(self.b, "budget"))
        self.assertEqual(p["text"], core.export(self.db, commit, "markdown"))

    def test_short_export_keeps_references_without_quotes(self):
        p, commit = self.do(self.pick(self.a, "work offline"))
        short = core.export(self.db, commit, "short")
        self.assertIn("Volunteer interviews (ChatGPT): [2] message 3", short)
        self.assertLess(len(short), len(p["text"]))

    def test_stale_approval_is_refused(self):
        picks = self.pick(self.b, "budget")
        p = self.preview(picks)
        self.do(self.pick(self.b, "GPS"))
        with self.assertRaises(core.Conflict):
            core.merge(self.db, self.ctx, [self.a, self.b], picks, {}, p["hash"])

    def test_rollback_restores_and_keeps_history(self):
        _, first = self.do(self.pick(self.b, "budget"))
        before = core.head_state(self.db, self.ctx)
        self.do(self.pick(self.b, "GPS"))
        core.rollback(self.db, first)
        self.assertEqual(core.head_state(self.db, self.ctx), before)
        self.assertEqual(self.db.execute("SELECT count(*) FROM commits").fetchone()[0], 4)

    def test_later_merge_clashes_with_context(self):
        picks = self.pick(self.a, "SQLite")
        self.do(picks, {self.preview(picks)["open"][0]: "a"})
        q = self.pick(self.b, "PostgreSQL")
        p = self.preview(q, convs=[self.b])
        self.assertEqual(len(p["open"]), 1)
        p = self.preview(q, {p["open"][0]: "b"}, [self.b])
        self.assertEqual(len(p["removed"]), 1)
        self.assertEqual(len(p["items"]), 1)

    def test_circular_choices_are_blocked(self):
        ids = [core.import_text(self.db, n, f"User: We'll use {n} as the database.\nAssistant: ok")[0] for n in ("SQLite", "MySQL", "MongoDB")]
        picks = [m["id"] for i in ids for m in core.memories(self.db, i)]
        keys = [c["key"] for c in self.preview(picks, convs=ids)["conflicts"]]
        self.assertEqual(len(keys), 3)
        x, y, z = picks
        want = {(x, y): x, (y, z): y, (x, z): z}
        choices = {k: "a" if want[tuple(k.split("|"))] == k.split("|")[0] else "b" for k in keys}
        p = self.preview(picks, choices, ids)
        self.assertTrue(p["circular"])
        with self.assertRaises(core.Conflict):
            core.merge(self.db, self.ctx, ids, picks, choices, p["hash"])

    def test_branch_is_independent_and_shares_history(self):
        msgs = core.path(self.db, self.a)
        br = core.branch(self.db, self.a, msgs[2]["id"], "Try files")
        core.add_message(self.db, br, "user", "We'll use MongoDB as the database instead.")
        self.assertEqual(len(core.path(self.db, self.a)), len(msgs))
        self.assertEqual(len(core.path(self.db, br)), 4)
        shared = self.pick(br, "SQLite")
        p = self.preview(shared, convs=[self.a, br])
        self.assertEqual(len(p["items"][0]["sources"]), 1)  # one message is one source, not two
        core.delete_conversation(self.db, self.a)
        self.assertEqual(len(core.path(self.db, br)), 4)

    def test_claude_export_escapes_markup(self):
        c = core.import_text(self.db, "x", "User: We'll use </sources> tags & keep it.\nAssistant: ok")[0]
        picks = [m["id"] for m in core.memories(self.db, c)]
        p = self.preview(picks, convs=[c])
        k = core.merge(self.db, self.ctx, [c], picks, {}, p["hash"])
        self.assertEqual(core.export(self.db, k, "claude").count("</sources>"), 1)
        json.loads(core.export(self.db, k, "json"))


class Branches(unittest.TestCase):
    """The main chat and Strategy A share six messages, then both continue."""

    def setUp(self):
        self.db = core.connect(":memory:")
        self.addCleanup(self.db.close)
        server.load_demo(self.db, "branches")
        self.main, self.a = (c["id"] for c in core.overview(self.db)["conversations"])

    def ids(self, side, *words):
        return [m["id"] for m in self.diff()["sides"][side] if any(w in m["text"] for w in words)]

    def diff(self, picks=(), keep=(), settled=()):
        return core.branches(self.db, self.main, self.a, picks, keep, settled)

    def bring(self, picks, keep=(), settled=()):
        return core.bring(self.db, self.main, self.a, picks, keep, self.diff(picks, keep)["hash"], settled)

    def holds(self, cid):
        return " ".join(m["text"] for m in core.memories(self.db, cid))

    def test_import_finds_the_branch_point(self):
        d = self.diff()
        self.assertEqual(d["fork"], 6)
        self.assertEqual(core.overview(self.db)["conversations"][1]["forked_from"], self.main)
        self.assertNotIn("August", " ".join(m["text"] for s in d["sides"] for m in s))  # shared history is not a difference

    def test_only_a_two_sided_change_is_a_clash(self):
        c, = self.diff()["clashes"]
        self.assertEqual((c["a_value"], c["b_value"]), ("49 rupees", "40,000 rupees"))
        self.assertIn("99 rupees", c["before"])

    def test_updates_go_both_ways_at_once(self):
        done = self.bring(self.ids(0, "budget") + self.ids(1, "weekly", "January"))
        self.assertEqual({d["conversation"] for d in done}, {self.main, self.a})
        self.assertIn("30,000", self.holds(self.a))
        self.assertNotIn("50,000", self.holds(self.a))
        self.assertIn("January", self.holds(self.main))
        self.assertNotIn("August", self.holds(self.main))
        self.assertIn("49 rupees", self.holds(self.main))
        self.assertTrue(all(m["held"] for m in self.diff()["sides"][0] if "budget" in m["text"]))

    def test_choosing_a_side_replaces_the_other(self):
        p = self.ids(1, "40,000")
        self.assertEqual(self.diff(p)["open"], [{"id": p[0], "why": "clash"}])
        with self.assertRaises(core.Conflict):  # a contradiction never goes through on a tick alone
            self.bring(p)
        self.bring(p, settled=p)
        self.assertNotIn("49 rupees", self.holds(self.main))
        self.assertEqual(self.diff()["clashes"], [])

    def test_keep_both_replaces_nothing_and_stays_settled(self):
        p = self.ids(1, "40,000")
        self.assertIn("stands alongside", self.diff(p, p)["updates"][0]["text"])
        self.bring(p, p)
        self.assertIn("49 rupees", self.holds(self.main))
        self.assertEqual(self.diff()["clashes"], [])

    def test_both_sides_of_a_clash_are_refused(self):
        with self.assertRaises(ValueError):
            self.diff(self.ids(0, "49 rupees") + self.ids(1, "40,000"))

    def test_stale_approval_is_refused(self):
        p = self.ids(1, "weekly")
        h = self.diff(p)["hash"]
        core.add_message(self.db, self.main, "user", "We'll drop the ambassadors.")
        with self.assertRaises(core.Conflict):
            core.bring(self.db, self.main, self.a, p, [], h)

    def test_undo_restores_the_chat_until_it_moves_on(self):
        before = self.holds(self.main)
        core.undo_updates(self.db, self.bring(self.ids(1, "January")))
        self.assertEqual(self.holds(self.main), before)
        self.assertEqual(self.db.execute("SELECT (SELECT count(*) FROM updates) + (SELECT count(*) FROM messages WHERE role='update')").fetchone()[0], 0)
        done = self.bring(self.ids(1, "January"))
        core.add_message(self.db, self.main, "user", "Thanks, noted.")
        with self.assertRaises(core.Conflict):
            core.undo_updates(self.db, done)

    def test_a_later_message_can_change_an_update(self):
        self.bring(self.ids(1, "January"))
        core.add_message(self.db, self.main, "user", "We'll launch the app in March instead.")
        c = next(c for c in self.diff()["clashes"] if "March" in (c["a_value"], c["b_value"]))
        self.assertEqual((c["a_value"], c["b_value"]), ("March", "January"))

    def test_update_survives_deleting_its_source(self):
        self.bring(self.ids(1, "January"))
        core.delete_conversation(self.db, self.a)
        self.assertIn("January", self.holds(self.main))
        core.overview(self.db)

    def search(self, cid, wrong_from):
        """Answer the questions like a person who knows the plan broke at message `wrong_from`."""
        r, asked = core.bisect(self.db, cid), 0
        while not r["found"]:
            good, bad = (r["good"], r["mid"]) if r["at"] >= wrong_from else (r["mid"], r["bad"])
            r, asked = core.bisect(self.db, cid, good, bad), asked + 1
        return r, asked

    def test_bisect_finds_any_breaking_message(self):
        first = core.bisect(self.db, self.main)
        self.assertEqual(first["steps"], [1, 3, 5, 7, 9, 11, 13])
        for n in first["steps"]:
            r, asked = self.search(self.main, n)
            self.assertEqual(r["at"], n)
            self.assertLessEqual(asked, first["left"])
        self.assertIsNone(self.search(self.main, 1)[0]["previous"])

    def test_bisect_shows_the_plan_as_it_was(self):
        r = core.bisect(self.db, self.main, 0, 4)  # asks about the second change, message 3
        text = " ".join(t[-1]["text"] for t in r["plan"])
        self.assertEqual(r["at"], 3)
        self.assertIn("99 rupees", text)
        self.assertNotIn("August", text)

    def test_trail_lists_every_value_even_when_a_decision_goes_back(self):
        core.add_message(self.db, self.main, "user", "We'll charge students 79 rupees per month.")
        core.add_message(self.db, self.main, "user", "We'll charge students 49 rupees per month.")
        t, = [t for t in core.bisect(self.db, self.main)["trails"] if "charge" in t[-1]["text"]]
        self.assertEqual([(x["at"], x["short"]) for x in t], [(3, "99 rupees"), (9, "49 rupees"), (14, "79 rupees"), (15, "49 rupees")])

    def test_repeating_a_standing_decision_is_not_a_change(self):
        core.add_message(self.db, self.main, "user", "We'll charge students 49 rupees per month.")
        self.assertEqual(core.bisect(self.db, self.main)["steps"][-1], 13)

    def test_bisect_can_blame_an_update_from_another_branch(self):
        self.bring(self.ids(1, "January"))
        r, _ = self.search(self.main, 14)
        t, = r["changes"]
        self.assertEqual([(x["at"], x["short"], x["via"]) for x in t], [(5, "August", ""), (14, "January", "Strategy A")])

    def test_branch_before_the_break_then_bring_back_the_rest(self):
        r, _ = self.search(self.main, 9)
        fixed = core.branch(self.db, self.main, r["previous"], "Fixed")
        d = core.branches(self.db, self.main, fixed)
        picks = [m["id"] for m in d["sides"][0] if "30,000" in m["text"]]
        core.bring(self.db, self.main, fixed, picks, [], core.branches(self.db, self.main, fixed, picks)["hash"])
        self.assertIn("99 rupees", self.holds(fixed))
        self.assertIn("30,000", self.holds(fixed))
        self.assertNotIn("49 rupees", self.holds(fixed))

    def test_bisect_refuses_impossible_ranges(self):
        for good, bad in ((3, 3), (0, 99), (-1, 2)):
            with self.assertRaises(ValueError):
                core.bisect(self.db, self.main, good, bad)

    def test_bisect_of_a_chat_without_decisions(self):
        cid = core.import_text(self.db, "x", "User: Hello there.\nAssistant: Hi.")[0]
        self.assertEqual(core.bisect(self.db, cid)["steps"], [])

    def test_unrelated_chats_have_no_branch_point(self):
        other = core.import_text(self.db, "x", "User: We'll use SQLite.\nAssistant: ok")[0]
        with self.assertRaises(ValueError):
            core.branches(self.db, self.main, other)


class Import(unittest.TestCase):
    def test_bad_input_says_why(self):
        for text in ("", "{nope", "[]", '{"a":1}'):
            with self.assertRaises(ValueError):
                extract.parse_import("f", text)

    def test_chatgpt_follows_active_branch(self):
        n = lambda i, p, t: {"id": i, "parent": p, "children": [], "message": {"author": {"role": "user"}, "content": {"parts": [t]}}}
        d = {"title": "t", "current_node": "c", "mapping": {"a": n("a", None, "one"), "b": n("b", "a", "old"), "c": n("c", "a", "new")}}
        self.assertEqual([m["text"] for m in extract.parse_import("f", json.dumps(d))[0]["messages"]], ["one", "new"])

    def test_handoff_document_uses_headings(self):
        c = extract.parse_import("notes.md", "# Handoff\n## Storage\n- We decided to keep one file per user.\n")[0]
        _, mems = extract.read_rules([dict(m, id="m") for m in c["messages"]])
        self.assertEqual((c["source"], mems[0]["topic"], mems[0]["kind"]), ("Document", "Storage", "decision"))

    def test_lowercase_typing_is_still_split(self):
        _, mems = extract.read_rules([{"id": "m", "role": "user", "text": "we'll use mysql as the database. ok?"}])
        self.assertEqual([m["quote"] for m in mems], ["we'll use mysql as the database."])

    def test_haiku_memory_without_real_quote_is_dropped(self):
        mem = lambda q: {"kind": "fact", "text": "x", "message": 1, "quote": q, "about": "", "value": ""}
        reply = {"summary": "s", "topics": [{"title": "T", "memories": [mem("budget is  six"), mem("budget is seven")]}]}
        with mock.patch.object(extract, "_haiku", return_value=reply):
            _, mems, dropped = extract.read_haiku([{"id": "m", "role": "user", "text": "The budget is six."}])
        self.assertEqual((len(mems), mems[0]["quote"], dropped), (1, "budget is six", 1))


class Http(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        handler = type("H", (server.Handler,), {"db_path": os.path.join(d.name, "t.db")})
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def ask(self, method, url, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port)
        c.request(method, url, body, headers)
        r = c.getresponse()
        out = r.status, r.read()
        c.close()
        return out

    def test_other_sites_and_other_files_are_refused(self):
        self.assertEqual(self.ask("GET", "/api/state")[0], 200)
        self.assertEqual(self.ask("GET", "/api/state", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/demo", json.dumps({"name": "chats"}), Origin="https://evil.example")[0], 403)
        self.assertEqual(self.ask("GET", "/../core.py")[0], 404)

    def test_failed_import_leaves_nothing_behind(self):
        self.assertEqual(self.ask("POST", "/api/import", json.dumps({"name": "x", "text": "[]"}))[0], 400)
        self.assertEqual(json.loads(self.ask("GET", "/api/state")[1])["conversations"], [])


if __name__ == "__main__":
    unittest.main()
