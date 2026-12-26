import json
import os
import pathlib
import shlex
import subprocess
import tempfile
import unittest
from unittest import mock

from contextforge import core, hook, mcp, server, sessions


def user(id_, parent, text, **more):
    return {"type": "user", "uuid": id_, "parentUuid": parent, "cwd": "/work/notes-app", "message": {"role": "user", "content": text}, **more}


def reply(id_, parent, text, stop="end_turn", **more):
    content = [{"type": "thinking", "thinking": "private thought 99"}, {"type": "text", "text": text}]
    return {"type": "assistant", "uuid": id_, "parentUuid": parent, "message": {"role": "assistant", "stop_reason": stop, "content": content}, **more}


def item(ordinal, kind, id_, text, **more):
    return {"ordinal": ordinal, "type": "event_msg", "payload": {"type": "item_completed", "item": {"type": kind, "id": id_, "content": [{"type": "text", "text": text}], **more}}}


MAIN = [user("u1", None, "We decided the launch budget is 50,000 rupees."), reply("a1", "u1", "Noted."),
        user("u2", "a1", "We decided to launch in June."), reply("a2", "u2", "June it is.")]


class Sessions(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = pathlib.Path(folder.name)
        self.claude, self.codex = self.home / "claude", self.home / "codex"
        for f in (self.claude / "projects" / "-work-notes-app", self.codex / "sessions/2026/12/01"):
            f.mkdir(parents=True)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.claude), "CODEX_HOME": str(self.codex)})
        env.start()
        self.addCleanup(env.stop)
        self.path = str(self.home / "test.db")
        self.db = core.connect(self.path)
        self.addCleanup(self.db.close)
        self.clock = 1_700_000_000

    def write(self, name, rows, tool="claude"):
        f = self.claude / "projects/-work-notes-app" / f"{name}.jsonl" if tool == "claude" else self.codex / "sessions/2026/12/01" / f"rollout-2026-12-01T10-00-00-{name}.jsonl"
        f.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in rows) + "\n", "utf-8")
        self.clock += 100
        os.utime(f, (self.clock, self.clock))
        return sessions.key(name)

    def texts(self, id_):
        s = next(s for s in sessions.find() if s["id"] == id_)
        return [m["text"] for m in sessions.load(s)["messages"]]

    def add(self, *ids):
        out = server.sync(self.db, ids)["ids"]
        self.db.commit()
        return out

    def plan(self, cid):
        steps = list(core._replay(self.db, cid))
        return [m["text"] for m in steps[-1][2]] if steps else []

    def bring(self, a, b, words):
        d = core.branches(self.db, a, b)
        picks = [m["id"] for side in d["sides"] for m in side if words in m["text"]]
        done = core.bring(self.db, a, b, picks, [], core.branches(self.db, a, b, picks)["hash"])
        self.db.commit()
        return done

    def two(self):
        """A session and a fork of it that settled on a smaller budget."""
        ids = self.write("main", MAIN), self.write("fork", MAIN + [user("u3", "a2", "We decided the launch budget is 30,000 rupees."), reply("a3", "u3", "Smaller budget noted.")])
        return self.add(*ids)

    # ---------- Claude Code ----------

    def test_only_what_was_said(self):
        id_ = self.write("s", ['{"type":"api-request-body","uuid":"x"}', "{broken", '["not an object"]', *MAIN[:2],
                               user("n1", "a1", "Caveat text", isMeta=True), user("n2", "n1", "<command-name>/clear</command-name>"),
                               user("n3", "n2", [{"type": "tool_result", "content": "secret output"}]),
                               reply("n4", "n3", "Working on it.", stop="tool_use"),
                               user("side", "a1", "Subagent talk", isSidechain=True),
                               user("u2", "n4", "<system-reminder>hidden</system-reminder>Keep it small."),
                               user("cmd", "u2", "<command-message>plan</command-message><command-args>Plan the launch</command-args>")])
        self.assertEqual(self.texts(id_), ["We decided the launch budget is 50,000 rupees.", "Noted.", "Keep it small.", "Plan the launch"])

    def test_rewound_path_stays_out_and_compaction_is_bridged(self):
        id_ = self.write("s", MAIN + [user("u9", "a1", "Another direction."),
                                      {"type": "system", "subtype": "compact_boundary", "uuid": "c", "parentUuid": None, "logicalParentUuid": "u9"},
                                      user("sum", "c", "Summary of everything", isCompactSummary=True), user("u10", "sum", "Carry on.")])
        self.assertEqual(self.texts(id_), ["We decided the launch budget is 50,000 rupees.", "Noted.", "Another direction.", "Carry on."])

    def test_a_compaction_with_a_lost_link_keeps_what_came_before(self):
        id_ = self.write("s", MAIN + [{"type": "system", "subtype": "compact_boundary", "uuid": "c", "parentUuid": None, "logicalParentUuid": "gone"}, user("u5", "c", "Carry on.")])
        self.assertEqual(len(self.texts(id_)), 5)

    def test_a_loop_in_the_file_ends(self):
        self.assertEqual(self.texts(self.write("s", [user("p", "q", "One"), user("q", "p", "Two")])), ["One", "Two"])

    def test_a_fork_becomes_a_branch(self):
        main, fork = self.two()
        d = core.branches(self.db, main, fork)
        self.assertEqual((d["fork"], [m["was"] for m in d["sides"][1]]), (4, [["We decided the launch budget is 50,000 rupees."]]))
        c = {x["id"]: x for x in core.overview(self.db)["conversations"]}
        self.assertEqual((c[fork]["forked_from"], c[fork]["source"]), (main, "Claude Code"))

    def test_the_original_comes_first_even_if_it_is_newer(self):
        fork = self.write("fork", [{"type": "derived-from", "sessions": [{"id": "main", "type": "session", "via": "fork"}]}, *MAIN, user("u3", "a2", "We decided to launch in July.")])
        self.add(self.write("main", MAIN + [user("u4", "a2", "Carry on here.")]), fork)
        self.assertEqual([bool(c["forked_from"]) for c in core.overview(self.db)["conversations"]], [False, True])

    def test_listing_shows_names_and_no_ids(self):
        self.write("main", MAIN + [{"type": "custom-title", "customTitle": "Launch plan", "sessionId": "main"}])
        s, = server.list_sessions(self.db)["sessions"]
        self.assertEqual((s["title"], s["project"], s["tool"]), ("Launch plan", "notes-app", "Claude Code"))
        self.assertNotIn("main", json.dumps(s))

    # ---------- Codex ----------

    def rollout(self, id_, *rows, **meta):
        return self.write(id_, [{"ordinal": rows[0]["ordinal"] - 1 if rows else 0, "type": "session_meta", "payload": {"id": id_, "cwd": "/work/api", "source": "vscode", **meta}}, *rows], "codex")

    def test_codex_fork_reads_its_shared_start_from_the_other_file(self):
        one, two, gone = ("%08d-0000-0000-0000-000000000000" % n for n in (1, 2, 3))
        first = self.rollout(one, item(1, "UserMessage", "m1", "# Files mentioned by the user:\nplan.md\n## My request for Codex:\nWe decided to use SQLite."),
                             item(2, "AgentMessage", "m2", "Looking around", phase="commentary"), item(3, "AgentMessage", "m3", "Done.", phase="final_answer"),
                             item(4, "UserMessage", "m4", "Only in the first."))
        base = {"thread_id": one, "end_ordinal_exclusive": 4}
        second = self.rollout(two, item(4, "UserMessage", "m5", "We decided to use Postgres."), forked_from_id=one, history_base=base)
        self.assertEqual(self.texts(second), ["We decided to use SQLite.", "Done.", "We decided to use Postgres."])
        self.assertEqual(core.branches(self.db, *self.add(first, second))["fork"], 2)
        orphan = self.rollout("%08d-0000-0000-0000-000000000000" % 4, item(4, "UserMessage", "m6", "Alone"), history_base={**base, "thread_id": gone})
        self.assertEqual(server.sync(self.db, [orphan])["gaps"], 1)

    def test_older_codex_files_and_subagents(self):
        msg = lambda role, text, kind: {"ordinal": 1, "type": "response_item", "payload": {"type": "message", "role": role, "content": [{"type": kind, "text": text}]}}
        old = self.rollout("%08d-0000-0000-0000-000000000000" % 5, msg("developer", "Rules", "input_text"), msg("user", "<environment_context>x</environment_context>", "input_text"),
                           msg("user", "Hello there", "input_text"), msg("assistant", "Hi", "output_text"))
        s = {"id": old, "tool": "Codex", "title": "x", "file": next(self.codex.glob("**/*.jsonl"))}
        self.assertEqual([m["text"] for m in sessions.load(s)["messages"]], ["Hello there", "Hi"])
        self.rollout("%08d-0000-0000-0000-000000000000" % 6, item(1, "UserMessage", "m", "Do a part"), thread_source="subagent")
        self.assertNotIn("Do a part", [s["title"] for s in sessions.find()])

    # ---------- staying in step ----------

    def test_reading_again_adds_only_what_is_new(self):
        id_ = self.write("main", MAIN)
        cid, = self.add(id_)
        self.assertEqual(server.refresh(self.db)["new"], 0)
        self.write("main", MAIN + [user("u3", "a2", "We decided the launch budget is 20,000 rupees.")])
        self.assertEqual(server.refresh(self.db)["new"], 1)
        self.assertEqual(self.add(id_), [cid])
        self.assertEqual(self.plan(cid), ["We decided to launch in June.", "We decided the launch budget is 20,000 rupees."])

    def test_an_update_stays_in_place_when_the_session_goes_on(self):
        main, fork = self.two()
        self.bring(main, fork, "30,000")
        more = MAIN + [user("u5", "a2", "Good, carry on.")]
        self.write("main", more)
        late = self.write("late", more + [user("u6", "u5", "We decided to launch in July.")])  # forked after the update, added before a refresh
        third, = self.add(late)
        for cid in (main, third):
            self.assertEqual([m["role"] for m in core.path(self.db, cid)][:6], ["user", "assistant", "user", "assistant", "update", "user"])
        self.assertEqual(self.plan(third), ["We decided the launch budget is 30,000 rupees.", "We decided to launch in July."])

    def test_rewinding_keeps_the_old_path_as_a_branch(self):
        cid, = self.add(self.write("main", MAIN))
        self.write("main", MAIN + [user("u7", "a1", "We decided to launch in July.")])
        server.refresh(self.db)
        rows = {c["title"]: c["id"] for c in core.overview(self.db)["conversations"]}
        self.assertEqual(self.plan(cid)[-1], "We decided to launch in July.")
        aside = next(i for t, i in rows.items() if t.endswith("before rewind"))
        self.assertEqual(self.plan(aside)[-1], "We decided to launch in June.")

    def test_a_pasted_update_is_not_a_new_decision(self):
        main, fork = self.two()
        note = self.bring(main, fork, "30,000")[0]["text"]
        before = self.plan(main)
        self.write("main", MAIN + [user("u5", "a2", note + "\nThanks.")])
        self.assertEqual(server.refresh(self.db)["new"], 1)
        self.assertEqual(self.plan(main), before)

    def test_session_files_are_never_changed(self):
        self.two()
        files = {f: f.read_bytes() for f in self.claude.glob("**/*.jsonl")}
        server.refresh(self.db)
        self.assertEqual(files, {f: f.read_bytes() for f in self.claude.glob("**/*.jsonl")})

    # ---------- delivery ----------

    def hook(self, session, db=None, raw=None):
        r = subprocess.run(shlex.split(sessions.command(db or self.path)), input=raw or json.dumps({"session_id": session, "prompt": "hi"}), capture_output=True, text=True, cwd=self.home)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout else ""

    def test_the_hook_delivers_once_and_to_the_right_session(self):
        main, fork = self.two()
        done = self.bring(main, fork, "30,000")
        (self.home / "json.py").write_text("raise SystemExit('a project file was imported')")
        self.assertEqual(self.hook("fork"), "")
        got = self.hook("main")
        self.assertIn("30,000 rupees", got)
        self.assertIn("This replaces: We decided the launch budget is 50,000", got)
        self.assertEqual(self.hook("main"), "")
        with self.assertRaisesRegex(core.Conflict, "already received"):
            core.undo_updates(self.db, done)

    def test_an_undone_update_is_not_delivered(self):
        main, fork = self.two()
        core.undo_updates(self.db, self.bring(main, fork, "30,000"))
        self.db.commit()
        self.assertEqual(self.hook("main"), "")

    def test_the_hook_never_gets_in_the_way(self):
        self.assertEqual(self.hook("main", raw="not json"), "")
        self.assertEqual(self.hook("main", db=str(self.home / "missing.db")), "")
        self.assertFalse((self.home / "missing.db").exists())

    @unittest.skipIf(os.name == "nt", "on Windows the plugin brings the hook")
    def test_connecting_leaves_other_settings_alone(self):
        f = self.claude / "settings.json"
        other = {"model": "opus", "hooks": {"Stop": [{"hooks": []}], "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "mine"}]}]}}
        f.write_text(json.dumps(other), "utf-8")
        sessions.connect("Claude Code", self.path)
        sessions.connect("Claude Code", self.path)
        new = json.loads(f.read_text("utf-8"))
        self.assertEqual((new["model"], len(new["hooks"]["UserPromptSubmit"])), ("opus", 2))
        self.assertTrue(sessions.connected(self.path)["Claude Code"]["on"])
        self.assertFalse(sessions.connected(self.home / "other.db")["Claude Code"]["on"])
        sessions.connect("Claude Code", self.path, on=False)
        self.assertEqual(json.loads(f.read_text("utf-8")), other)
        sessions.connect("Codex", self.path)
        self.assertIn("run.py hook", (self.codex / "hooks.json").read_text("utf-8"))

    @unittest.skipIf(os.name == "nt", "on Windows the plugin brings the hook")
    def test_broken_settings_are_left_alone(self):
        f = self.claude / "settings.json"
        for bad in ("{oops", "[]", '{"hooks": []}', '{"hooks": {"UserPromptSubmit": {}}}'):
            f.write_text(bad, "utf-8")
            with self.assertRaisesRegex(ValueError, "left alone"):
                sessions.connect("Claude Code", self.path)
            self.assertEqual(f.read_text("utf-8"), bad)

    # ---------- /merge and the other commands ----------

    def ask(self, name, meta=None, **a):
        r = mcp.answer(self.db, {"method": "tools/call", "params": {"name": name, "arguments": a, "_meta": meta or {}}})
        return r["content"][0]["text"], r.get("isError", False)

    def fork(self):
        return self.write("main", MAIN), self.write("fork", MAIN + [user("u3", "a2", "Actually, we decided the launch budget is **30,000** rupees.\nAnd let's use SQLite."), reply("a3", "u3", "Noted.")])

    PICK = {"text": "The launch budget is 30,000 rupees.", "quote": "the launch budget is **30,000** rupees.", "message": 5,
            "replaces": {"quote": "the launch budget is 50,000 rupees", "message": 1}}

    def test_chats_lists_branches_and_searches(self):
        main, fork = self.fork()
        self.write("else", [user("z", None, "Garden plan", cwd="/work/garden")])
        text, _ = self.ask("chats", session="main")
        self.assertIn(f"[{fork}], Claude Code", text)
        self.assertIn("Split after message 4; 2 new there, 0 new here", text)
        self.assertNotIn("Garden", text)
        self.assertIn("Garden plan", self.ask("chats", session="main", search="garden")[0])

    def test_merge_brings_the_picked_decision_here(self):
        main, fork = self.fork()
        self.assertIn("### Message 5, Person\nActually", self.ask("read_chat", session="main", chat=fork, from_message=5)[0])
        text, bad = self.ask("merge", session="main", chat=fork, into="here", decisions=[self.PICK])
        self.assertFalse(bad, text)
        self.assertIn("- The launch budget is 30,000 rupees. (message 5)\n  - This replaces: the launch budget is 50,000 rupees\n", text)
        cid = self.db.execute("SELECT id FROM conversations WHERE session=?", (main,)).fetchone()["id"]
        self.assertEqual(self.plan(cid), ["We decided to launch in June.", "The launch budget is 30,000 rupees."])
        self.assertEqual(self.hook("main"), "")  # it is in the conversation already
        self.assertIn("Nothing new", self.ask("merge", session="main", chat=fork, into="here", decisions=[self.PICK])[0])
        self.assertIn("Message 5, Approved update", self.ask("read_chat", session="main")[0])

    def test_merge_can_send_decisions_the_other_way(self):
        main, fork = self.fork()
        text, bad = self.ask("merge", session="fork", chat=main, into="there", decisions=[self.PICK])
        self.assertFalse(bad, text)
        self.assertEqual(self.hook("fork"), "")
        self.assertIn("30,000 rupees", self.hook("main"))
        self.assertEqual(self.hook("main"), "")

    def test_merge_refuses_words_nobody_said(self):
        main, fork = self.fork()
        for wrong in ({"quote": "the launch budget is 20,000 rupees"}, {"message": 6}, {"message": 99}, {"replaces": {"quote": "launch in May", "message": 3}}, {"text": " "}):
            good = {"text": "Use SQLite.", "quote": "let's use SQLite", "message": 5}
            text, bad = self.ask("merge", session="main", chat=fork, into="here", decisions=[good, {**self.PICK, **wrong}])
            self.assertTrue(bad)
            self.assertIn("Nothing was changed", text)
        self.assertEqual(self.db.execute("SELECT count(*) FROM updates").fetchone()[0], 0)

    def test_merge_stops_at_a_contradiction_until_the_person_settles_it(self):
        main, fork = self.fork()
        silent = {k: v for k, v in self.PICK.items() if k != "replaces"}
        text, bad = self.ask("merge", session="main", chat=fork, into="here", decisions=[silent])
        self.assertTrue(bad)
        self.assertIn("contradict message 1", text)
        self.assertIn("50,000 rupees", text)
        self.assertEqual(self.db.execute("SELECT count(*) FROM updates").fetchone()[0], 0)
        text, bad = self.ask("merge", session="main", chat=fork, into="here", decisions=[{**silent, "alongside": True}])
        self.assertFalse(bad, text)
        self.assertIn("This stands alongside: We decided the launch budget is 50,000 rupees.", text)

    def test_merge_names_what_was_left_out(self):
        main, fork = self.fork()
        text, _ = self.ask("merge", session="main", chat=fork, into="here", decisions=[{**self.PICK, "relies_on": ["We use SQLite."]}])
        self.assertIn("relies on a decision that was left out: We use SQLite.", text)

    # ---------- interruptions ----------

    def test_a_session_that_was_cut_off_in_the_middle_of_a_line(self):
        rows = [json.dumps(r) for r in MAIN + [user("u3", "a2", "We decided the launch budget is 30,000 rupees.")]]
        self.write("main", rows[:-1] + [rows[-1][:60]])
        cid, = self.add(sessions.key("main"))
        self.assertEqual(self.plan(cid)[0], "We decided the launch budget is 50,000 rupees.")
        self.write("main", rows)  # the tool finishes writing it later
        self.assertEqual(server.refresh(self.db), {"new": 1})
        self.assertIn("We decided the launch budget is 30,000 rupees.", self.plan(cid))

    def test_a_stopped_reply_is_not_read_as_a_decision(self):
        self.write("main", MAIN + [user("u3", "a2", "And the database?"), reply("a3", "u3", "We'll use MongoDB as the data", stop=None), user("u4", "a3", "[Request interrupted by user]")])
        cid, = self.add(sessions.key("main"))
        self.assertNotIn("MongoDB", " ".join(self.plan(cid)))

    def test_an_update_is_offered_again_if_the_hand_over_was_cut_off(self):
        a, b = self.two()
        self.bring(a, b, "30,000")
        self.assertIn("30,000", hook.deliver(self.db, sessions.key("main"), 1))
        self.db.rollback()  # the tool was closed before the hook could finish
        self.assertIn("30,000", self.hook("main"))
        self.assertEqual(self.hook("main"), "")

    def test_a_missing_session_file_keeps_what_was_read(self):
        a, b = self.two()
        for f in self.claude.glob("projects/*/*.jsonl"):
            f.unlink()
        self.assertEqual(server.refresh(self.db), {"new": 0})
        self.assertEqual(len(self.plan(b)), 2)

    def test_a_merged_decision_can_be_replaced_later(self):
        main, fork = self.fork()
        self.ask("merge", session="main", chat=fork, into="here", decisions=[self.PICK])
        self.write("fork", MAIN + [user("u3", "a2", "Actually, we decided the launch budget is **30,000** rupees.\nAnd let's use SQLite."), reply("a3", "u3", "Noted."), user("u4", "a3", "The budget is now 25,000 rupees.")])
        again = {"text": "The budget is 25,000 rupees.", "quote": "budget is now 25,000 rupees", "message": 7, "replaces": {"quote": "launch budget is 30,000 rupees", "message": 5}}
        text, bad = self.ask("merge", session="main", chat=fork, into="here", decisions=[again])
        self.assertFalse(bad, text)
        cid = self.db.execute("SELECT id FROM conversations WHERE session=?", (main,)).fetchone()["id"]
        self.assertEqual(self.plan(cid)[-1], "The budget is 25,000 rupees.")
        self.assertEqual(len(self.plan(cid)), 2)

    def test_finding_the_conversation_that_asks(self):
        main, fork = self.fork()
        title = "This conversation: We decided the launch budget"
        self.assertIn(f"[{fork}], Claude Code, 6", self.ask("chats", session="${CLAUDE_SESSION_ID}", meta={"threadId": "fork"})[0])
        with mock.patch("os.getcwd", return_value="/work/notes-app"):
            self.assertIn(f"[{fork}], Claude Code, 6", self.ask("chats")[0])  # the newest in this folder
        self.assertTrue(self.ask("chats")[1])
        self.assertIn(title, self.ask("chats", session="main")[0])

    def test_long_chats_come_in_pages(self):
        self.write("main", [user(f"u{i}", f"u{i - 1}" if i else None, f"Part {i} " + "x" * 25_000) for i in range(5)])
        text, _ = self.ask("read_chat", session="main")
        self.assertIn("Continue with from_message 3", text)
        self.assertIn("Part 4", self.ask("read_chat", session="main", from_message=5)[0])

    def test_bad_calls_are_explained(self):
        self.fork()
        self.assertIn("`decisions` is missing", self.ask("merge", session="main", chat=sessions.key("fork"), into="here")[0])
        self.assertIn("Use an id from `chats`", self.ask("read_chat", session="main", chat="nope")[0])
        self.assertIn("That is this conversation", self.ask("merge", session="main", chat=sessions.key("main"), into="here", decisions=[self.PICK])[0])

    def test_the_plugin_starts_from_any_folder(self):
        self.fork()
        self.db.close()
        plugin = json.loads((sessions.ROOT / ".claude-plugin/plugin.json").read_text("utf-8"))
        cmd = [x.replace("${CLAUDE_PLUGIN_ROOT}", str(sessions.ROOT)) for x in [plugin["mcpServers"]["contextforge"]["command"], *plugin["mcpServers"]["contextforge"]["args"]]]
        (self.home / "json.py").write_text("raise SystemExit('a project file was imported')")
        rows = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 3, "method": "nope"},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "chats", "arguments": {"session": "main"}}}]
        env = {**os.environ, "CONTEXTFORGE_DB": str(self.home / "new" / "cf.db")}
        r = subprocess.run(cmd, input="\n".join(map(json.dumps, rows)), capture_output=True, text=True, cwd=self.home, env=env)
        out = [json.loads(x) for x in r.stdout.splitlines()]
        self.assertEqual([o["id"] for o in out], [1, 2, 3, 4], r.stderr)
        self.assertEqual([t["name"] for t in out[1]["result"]["tools"]], ["chats", "read_chat", "merge"])
        self.assertIn("Split after message 4", out[3]["result"]["content"][0]["text"])
        if os.name != "nt":
            self.assertEqual((self.home / "new").stat().st_mode & 0o777, 0o700)

    def test_both_plugin_manifests_agree(self):
        a, b = (json.loads((sessions.ROOT / d / "plugin.json").read_text("utf-8")) for d in (".claude-plugin", ".codex-plugin"))
        self.assertEqual((a["name"], a["version"]), (b["name"], b["version"]))
        for f in (b["skills"], b["hooks"], b["mcpServers"]):
            self.assertTrue((sessions.ROOT / f).exists(), f)
        self.assertFalse((sessions.ROOT / "plugin.json").exists())  # Codex 0.177 then ignores the server

    def test_the_plugin_counts_as_connected(self):
        with mock.patch.dict(os.environ, {"CONTEXTFORGE_DB": self.path}):
            (self.claude / "settings.json").write_text('{"enabledPlugins": {"contextforge@contextforge": true}}')
            (self.codex / "config.toml").write_text('[plugins."contextforge@contextforge"]\nenabled = false\n')
            c = sessions.connected(self.path)
        self.assertEqual((c["Claude Code"]["on"], c["Codex"]["on"]), (True, False))


if __name__ == "__main__":
    unittest.main()
