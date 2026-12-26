"""What counts as decided, which decision replaces which, and the checks on what a model reader returns."""
import http.server
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import threading
import unittest
from unittest import mock

from contextforge import core, extract, portable, reader

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("evals_score", ROOT / "evals" / "score.py")
evals = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evals)


def talk(text):
    """U: and A: lines -> messages"""
    return [{"role": "user" if l[0] == "U" else "assistant", "text": l[3:]} for l in text.strip().split("\n")]


class Base(unittest.TestCase):
    def setUp(self):
        self.db = core.connect(":memory:")
        self.addCleanup(self.db.close)

    def add(self, text, title="chat"):
        return core.import_text(self.db, "c.json", json.dumps({"title": title, "messages": talk(text)}))[0]

    def claims(self, text):
        return {m["quote"]: m for m in core.memories(self.db, self.add(text))}

    def standing(self, cid):
        return [m["text"] for m in portable._standing(self.db, cid)]


class Corpus(unittest.TestCase):
    """The annotated chats in evals/. A change that makes the reader worse on them fails here."""

    def test_the_offline_reader_keeps_its_level(self):
        for split, precision, recall, offered in (("dev", .95, .64, .9), ("held-out", .95, .5, .8)):
            t = evals.total([evals.score(c)[0] for c in evals.cases() if c["split"] == split])
            with self.subTest(split):
                self.assertEqual(t["false_confirmed"], 0)
                self.assertGreaterEqual(t["precision"], precision)
                self.assertGreaterEqual(t["recall"], recall)
                self.assertGreaterEqual(t["offered_recall"], offered)
                self.assertLessEqual(t["unsupported"], 1)

    def test_the_checks_on_saved_model_answers(self):
        with mock.patch.object(reader, "_ask", evals.saved("codex")), mock.patch.object(reader, "current", return_value={"id": "custom", "name": "x", "note": ""}):
            t = evals.total([evals.score(c, True)[0] for c in evals.cases()])
        self.assertGreaterEqual(t["recall"], .95)
        self.assertLessEqual(t["false_confirmed"], 1)

    def test_every_claim_quotes_its_message(self):
        for c in evals.cases():
            for side in c["chats"]:
                msgs = [dict(m, id=str(i)) for i, m in enumerate(evals.full(c, side))]
                text = {m["id"]: m["text"] for m in msgs}
                for m in extract.read_rules(msgs):
                    self.assertIn(m["quote"], text[m["message_id"]])
                    if m["agreed"]:
                        self.assertIn(m["agreed"]["quote"], text[m["agreed"]["message_id"]])


class Decided(Base):
    def test_only_a_clear_yes_confirms_a_proposal(self):
        for reply in ("Yes", "yes please", "Agreed, do that.", "Love it.", "ok", "Good, done.", "👍", "Sure, go ahead", "Yes to 500.", "Fine, a form it is."):
            self.assertTrue(extract.agreement(reply), reply)
        for reply in ("Okay. What about the price?", "Yes, but on Monday.", "I guess", "Sure, if the budget allows it.", "Right, that's what they keep asking for.", "hmm yeah maybe",
                      "Good point, I'm not sure.", "ok but who reads those", "Not now", "", "Yesterday it broke"):
            self.assertFalse(extract.agreement(reply), reply)

    def test_the_agreement_is_kept_as_evidence(self):
        cid = self.add("U: How do we remind people?\nA: We'll send a reminder one hour before.\nU: Yes please, do that.")
        m, = core.memories(self.db, cid)
        self.assertEqual((m["unsure"], m["agreed"]["seq"], m["agreed"]["quote"]), ("", 3, "Yes please, do that."))
        self.assertIn('agreed in message 3: "Yes please, do that."', portable.handoff(self.db, cid, "markdown"))
        self.assertEqual(json.loads(portable.handoff(self.db, cid, "json"))["decisions"][0]["agreed"]["seq"], 3)

    def test_yes_to_a_question_does_not_confirm_the_rest_of_the_message(self):
        c = self.claims("U: Plan the café.\nA: We'll open with eight tables. Should the menu be vegetarian?\nU: Yes.")
        self.assertEqual({q: m["unsure"] for q, m in c.items()}, {"We'll open with eight tables.": "ai", "Should the menu be vegetarian?": ""})
        c = self.claims("U: Clean this up.\nA: We'll use SQLite as the database. Want me to commit this?\nU: Yes.")
        self.assertEqual({q: m["unsure"] for q, m in c.items()}, {"We'll use SQLite as the database.": "ai"})  # permission to act is no decision

    def test_an_implied_answer_is_offered_but_marked(self):
        c = self.claims("U: a podcast with two hosts\nA: Which day should episodes come out?\nU: tuesdays work for both of us")
        self.assertEqual(c["tuesdays work for both of us"]["unsure"], "implied")
        c = self.claims("U: a sheet\nA: Should the rest go to the venue or to travel?\nU: venue.")
        self.assertEqual((c["venue."]["unsure"], c["venue."]["text"]), ("implied", "Should the rest go to the venue or to travel? venue."))

    def test_leanings_stay_open(self):
        self.assertEqual(self.claims("U: We'll probably use MySQL as the database.")["We'll probably use MySQL as the database."]["unsure"], "question")

    def test_a_sentence_that_was_cut_off_is_no_claim(self):
        self.assertEqual(self.claims("U: Plan it.\nA: Prizes must be at most 20,000 rupees, and food needs to\nU: [Request interrupted by user]\nU: and we'll keep"), {})
        self.assertEqual(self.claims("U: Plan it.\nA: We'll book the big hotel\nU: [Request interrupted by user for tool use]"), {})
        self.assertEqual(len(self.claims("U: Plan it.\nA: - We'll book the big hotel\nU: Yes")), 1)  # lists end without a full stop

    def test_coding_sessions_keep_the_strict_rules(self):
        msgs = [dict(m, id=str(i)) for i, m in enumerate(talk("U: Everyone gets this error now.\nA: Looking.\nU: No tests ran in twelve minutes."))]
        self.assertEqual(extract.read_rules(msgs, agent=True), [])


class Replaced(Base):
    def test_a_proposal_never_replaces_a_decision(self):
        cid = self.add("U: The deposit is 100 rupees for every game.\nA: We'll set the deposit to 200 rupees for every game.\nU: Who asked for that?")
        self.assertIn("The deposit is 100 rupees for every game.", self.standing(cid))

    def test_a_change_of_course_that_names_the_old_decision(self):
        cid = self.add("U: We'll build it in WordPress, the teachers know it.\nA: Fine.\nU: The IT person says no to WordPress. Let's switch to Google Sites instead.")
        self.assertEqual(self.standing(cid), ["Let's switch to Google Sites instead."])

    def test_an_observation_does_not_end_a_decision(self):
        cid = self.add("U: We'll charge students 99 rupees per month.\nA: Noted.\nU: I asked 20 students, and 14 told us 99 rupees is too much.")
        self.assertIn("We'll charge students 99 rupees per month.", self.standing(cid))

    def test_dropping_a_thing_ends_the_plan_to_have_it(self):
        cid = self.add("U: We'll order forty folders from the shop.\nA: Noted.\nU: We don't need the folders. Skip the folders.\nA: OK.\nU: Put the folders list in the notes.")
        self.assertNotIn("We'll order forty folders from the shop.", self.standing(cid))
        self.assertIn("Skip the folders.", self.standing(cid))  # a later mention does not bring them back

    def test_ruled_out_here_and_used_there_is_a_difference(self):
        r = core.relate({"text": "Packaging must be plastic free.", "kind": "constraint"}, {"text": "We'll use the sealed plastic trays.", "kind": "decision"})
        self.assertEqual((r[0], r[2], r[3]), ("contradicts", "No plastic", "Plastic"))
        self.assertIsNone(core.relate({"text": "No weekly digest.", "kind": "rejected"}, {"text": "We'll meet at a weekly breakfast.", "kind": "decision"}))

    def test_so_and_then_lean_on_the_decision_before(self):
        start = "U: A play in the courtyard.\nA: Outdoors?\n"
        main = self.add(start + "U: Yes.", "main")
        side = self.add(start + "U: We're dropping the microphones.\nA: And seats?\nU: So we'll sell only eighty tickets.", "side")
        m = next(m for m in core.branches(self.db, main, side)["sides"][1] if "eighty" in m["text"])
        self.assertEqual([(r["text"], r["word"]) for r in m["relies"]], [("We're dropping the microphones.", "So")])

    def test_the_summary_holds_only_what_stands_and_was_agreed(self):
        cid = self.add("U: We'll build it in WordPress.\nA: We'll add a shop too.\nU: What would that cost?\nA: A lot.\nU: No to WordPress. Let's switch to Google Sites instead.")
        self.assertEqual(core._get(self.db, "conversations", cid)["summary"], "No to WordPress. Let's switch to Google Sites instead.")
        self.assertIn("No confirmed decisions", core._get(self.db, "conversations", self.add("U: Any ideas?\nA: We'll use SQLite."))["summary"])

    def test_chats_from_an_older_version_are_read_again(self):
        cid = self.add("U: Ferns are out, then.\nA: Right.")
        self.db.execute("DELETE FROM memories")
        self.db.execute("UPDATE conversations SET reader='rules'")
        core.upgrade(self.db)
        self.assertEqual(self.standing(cid), ["Ferns are out, then."])


CHAT = talk("U: Remind people how?\nA: We'll send a reminder one hour before. We'll also call them.\nU: Yes to the reminder.\nU: Twelve seats at most.")


def claim(**kw):
    return {"kind": "decision", "status": "decided", "topic": "T", "text": "A reminder goes out one hour before.", "message": 2, "quote": "We'll send a reminder one hour before.",
            "agreed_message": 3, "agreed_quote": "Yes to the reminder.", "about": "reminder", "value": "one hour", "replaces": [], "relies_on": []} | kw


class Model(Base):
    msgs = [dict(m, id=f"m{i}") for i, m in enumerate(CHAT, 1)]

    def check(self, *claims):
        return reader.check({"claims": list(claims)}, self.msgs)

    def test_a_claim_needs_a_real_quote(self):
        ok, dropped = self.check(claim(), claim(quote="We'll send two reminders."), claim(message=99), claim(message="2"), claim(kind="order"), "text", None)
        self.assertEqual((len(ok), dropped), (1, 6))
        self.assertEqual(ok[0]["agreed"], {"message_id": "m3", "quote": "Yes to the reminder."})
        for junk in ({}, {"claims": "x"}, {"claims": None}):
            self.assertEqual(reader.check(junk, self.msgs), ([], 0))

    def test_a_model_cannot_invent_an_agreement(self):
        for kw in ({"agreed_quote": "Yes, call them all."}, {"agreed_message": 2, "agreed_quote": "We'll also call them."}, {"agreed_message": 1, "agreed_quote": "Remind people how?"},
                   {"agreed_message": 0, "agreed_quote": ""}, {"status": "proposed"}):
            self.assertIsNone(self.check(claim(**kw))[0][0]["agreed"], kw)
        msgs = [*self.msgs[:2], {"id": "x", "role": "user", "text": "Okay. What about I guess calling?"}]
        for words in ("Okay.", "I guess calling"):
            self.assertIsNone(reader.check({"claims": [claim(agreed_quote=words)]}, msgs)[0][0]["agreed"])

    def test_wording_that_adds_a_number_or_name_falls_back_to_the_quote(self):
        q = "We'll send a reminder one hour before."
        self.assertEqual(self.check(claim(text="A reminder goes out 24 hours before."))[0][0]["text"], q)
        self.assertEqual(self.check(claim(text="The reminder goes out through WhatsApp."))[0][0]["text"], q)
        seats = claim(message=4, quote="Twelve seats at most.", text="At most 12 seats.")
        self.assertEqual(self.check(seats)[0][0]["text"], "At most 12 seats.")

    def test_a_model_can_link_claims_in_other_words(self):
        start = "U: A play in the courtyard.\nA: Outdoors?\n"
        main, side = self.add(start + "U: Yes.", "main"), self.add(start + "U: The actors speak without microphones.\nA: Costumes?\nU: Clothes come from the club cupboard.\nU: Clothes are rented.", "side")
        mine = lambda n, q, **kw: claim(message=n, quote=q, text=q, agreed_message=0, agreed_quote="", about="", value="", **kw)
        answer = {"claims": [mine(3, "The actors speak without microphones."), mine(5, "Clothes come from the club cupboard.", relies_on=[1]), mine(6, "Clothes are rented.", replaces=[2], relies_on=[3, 9, "x"])]}
        with mock.patch.object(reader, "_ask", return_value=answer), mock.patch.object(reader, "current", return_value={"id": "custom", "name": "x", "note": ""}):
            core.read(self.db, side, "model")
        self.assertEqual(self.standing(side), ["The actors speak without microphones.", "Clothes are rented."])
        answer["claims"].pop()
        with mock.patch.object(reader, "_ask", return_value=answer), mock.patch.object(reader, "current", return_value={"id": "custom", "name": "x", "note": ""}):
            core.read(self.db, side, "model")
        m = core.branches(self.db, main, side)["sides"][1][1]
        self.assertEqual([r["text"] for r in m["relies"]], ["The actors speak without microphones."])

    def run_with(self, code, fn):
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d) / "my reader.py"
            f.write_text(code, "utf-8")
            with mock.patch.dict(os.environ, {"CONTEXTFORGE_READER": f'"{sys.executable}" "{f}"', "CONTEXTFORGE_READER_NAME": "Tiny"}):
                return fn()

    def test_any_command_can_be_the_reader(self):
        code = ("import json, sys\nask = json.load(sys.stdin)\nassert ask['protocol'] == 'contextforge-reader/1' and ask['schema'] and ask['instructions']\n"
                "m = ask['input'][-1]\n"
                "print(json.dumps({'claims': [{'kind': 'constraint', 'status': 'decided', 'topic': 'Seats', 'text': m['text'], 'message': m['message'], 'quote': m['text']}]}))")
        cid = core.import_text(self.db, "c.json", json.dumps({"title": "t", "messages": CHAT}))[0]
        self.run_with(code, lambda: core.read(self.db, cid, "model"))
        self.assertEqual(self.standing(cid), ["Twelve seats at most."])
        self.assertEqual(core._get(self.db, "conversations", cid)["reader"], "custom")

    def test_a_reader_that_fails_changes_nothing(self):
        cid = core.import_text(self.db, "c.json", json.dumps({"title": "t", "messages": CHAT}))[0]
        before = self.standing(cid)
        for code in ("import sys; sys.exit('no key')", "print('hello')", "print('[]')", "import sys; print('{}'); sys.exit(1)"):
            with self.assertRaisesRegex(ValueError, "Tiny returned nothing usable"):
                self.run_with(code, lambda: core.read(self.db, cid, "model"))
        with mock.patch.dict(os.environ, {"CONTEXTFORGE_READER": "/no/such/program"}), self.assertRaisesRegex(ValueError, "could not be started"):
            core.read(self.db, cid, "model")
        self.assertEqual(self.standing(cid), before)

    def test_the_example_for_local_model_servers(self):
        seen = []

        class Fake(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append((self.path, self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                body = json.dumps({"choices": [{"message": {"content": json.dumps({"claims": []})}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        env = {"CONTEXTFORGE_READER": f'"{sys.executable}" "{ROOT / "examples" / "openai_compatible.py"}"', "READER_URL": f"http://127.0.0.1:{srv.server_port}/v1", "READER_MODEL": "small",
               "NO_PROXY": "127.0.0.1"}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(reader.read(self.msgs), ([], 0))
        path, auth, body = seen[0]
        self.assertEqual((path, auth, body["model"], body["response_format"]["json_schema"]["schema"]), ("/v1/chat/completions", None, "small", reader.READ_SCHEMA))
        self.assertIn("Yes to the reminder.", body["messages"][1]["content"])

    def test_agreement_survives_a_move_to_another_computer(self):
        start = "U: Plan the court.\nA: Sure.\n"
        a, b = self.add(start + "U: We open at 6.", "a"), self.add(start + "U: Reminders?\nA: We'll send a reminder one hour before.\nU: Yes please.", "b")
        d = core.branches(self.db, a, b)
        p = [m["id"] for m in d["sides"][1] if "reminder" in m["text"]]
        core.bring(self.db, a, b, p, [], core.branches(self.db, a, b, p)["hash"])
        self.assertIn('I agreed in message 5: "Yes please."', core.path(self.db, a)[-1]["text"])
        other = core.connect(":memory:")
        self.addCleanup(other.close)
        data = json.loads(portable.bundle(self.db, None))
        portable.load(other, data)
        self.assertTrue(any(json.loads(r["items"])[0]["memory"]["agreed"]["quote"] == "Yes please." for r in other.execute("SELECT items FROM updates")))


if __name__ == "__main__":
    unittest.main()
