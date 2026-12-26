// The whole branch and merge journey in real Chrome: node tests/live/browser.mjs (needs Node 22 and Chrome)
// Made-up chats in a throwaway database. Set CHROME if Chrome has another name.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const ROOT = path.resolve(import.meta.dirname, "../.."), PORT = 4197, URL_ = `http://127.0.0.1:${PORT}`;
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "contextforge-chrome-"));
const app = spawn("python3", ["-m", "contextforge", "demo", "--no-open", "--port", PORT], { cwd: ROOT, stdio: "inherit" });
const chrome = spawn(process.env.CHROME ?? "google-chrome", ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${dir}`, "--no-first-run", "--no-sandbox", "--window-size=1440,900", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
chrome.on("error", (e) => console.log("Chrome did not start. Set CHROME to its name or path.", e.message)); // the journey then gives up and cleans up
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const until = async (what, f) => { for (let i = 0; i < 100; i++) { try { const v = await f(); if (v) return v; } catch {} await sleep(100); } throw new Error("Gave up waiting for " + what); };
let failed = false;
const check = (what, ok, got) => { console.log(ok ? "ok  " : "FAIL", what, ok ? "" : got ?? ""); failed ||= !ok; };
let ws;
try {
  let log = ""; chrome.stderr.on("data", (d) => (log += d));
  const port = new URL(await until("Chrome", () => log.match(/ws:\/\/\S+/)?.[0])).port;
  await until("ContextForge", async () => (await fetch(URL_ + "/api/state")).ok);
  const page = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === "page");
  ws = new WebSocket(page.webSocketDebuggerUrl); await new Promise((r) => (ws.onopen = r));
  let n = 0; const waiting = new Map(), errors = [];
  ws.onmessage = ({ data }) => { const m = JSON.parse(data); waiting.get(m.id)?.(m); if (m.method === "Runtime.exceptionThrown") errors.push(m.params.exceptionDetails.exception?.description); };
  const send = (method, params = {}) => new Promise((ok) => { waiting.set(++n, ok); ws.send(JSON.stringify({ id: n, method, params })); });
  const js = async (x) => { const { result: r } = await send("Runtime.evaluate", { expression: x, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description); return r.result.value; };
  const idle = async () => { await sleep(50); await until("the page", () => js(`document.readyState === "complete" && typeof S === "object" && S.data && document.body.getAttribute("aria-busy") !== "true"`)); };
  const CODE = { ArrowUp: 38, ArrowDown: 40, ArrowLeft: 37, ArrowRight: 39, Enter: 13, Escape: 27 };
  const key = async (...keys) => { for (const k of keys) { for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: k, windowsVirtualKeyCode: CODE[k] ?? k.toUpperCase().charCodeAt(0), text: type === "keyDown" ? (k === "Enter" ? "\r" : CODE[k] ? undefined : k) : undefined }); await idle(); } };
  const click = async (s) => { await js(`document.querySelector(${JSON.stringify(s)}).click()`); await idle(); };
  const text = (s) => js(`document.querySelector(${JSON.stringify(s)})?.innerText ?? ""`);
  const row = () => js(`document.activeElement.closest("[data-row]")?.innerText ?? ""`);
  const to = async (words) => { for (let i = 0; i < 40 && !(await row()).includes(words); i++) await key("ArrowDown"); if (!(await row()).includes(words)) throw new Error("No row says " + words); };
  await send("Runtime.enable");
  await send("Page.navigate", { url: URL_ + "/?tour" }); await sleep(400); await idle();

  check("the map shows four branches and what changed the plan", (await js(`document.querySelectorAll(".maprow.branch").length`)) === 4 && (await text("#main")).includes("The pilot budget is 45,000 rupees."));
  await click('[data-tour="reviewQR codes"]');
  check("the tour follows", (await text("#coach")).startsWith("2 of 5"), await text("#coach"));
  await key("ArrowDown"); await to("20 minutes"); await key("ArrowLeft");
  check("the left arrow settles a contradiction", (await js(`document.activeElement.closest(".row").className`)).includes("go-left"));
  await key("b"); check("B keeps both, in both chats", (await text(".dock")).includes("1 into Seat finder") && (await text(".dock")).includes("1 into QR codes"), await text(".dock"));
  await key("ArrowLeft"); check("and can be taken back", !(await text(".dock")).includes("into QR codes"), await text(".dock"));
  await to("librarians reprint"); await key("x");
  check("X leaves a decision out", (await text("details[data-fold=out]")).includes("Left out (1)"));
  await to("in February"); await key("ArrowLeft");
  check("a missing dependency is pointed out", (await text("[data-tour=relies]")).includes("every desk"));
  await click("[data-tour=relies] button");
  check("and brought along", (await text(".dock")).includes("3 into Seat finder"), await text(".dock"));
  await key("Enter"); check("Enter shows the source with the exact words marked", (await text(".source mark")).startsWith("We'll launch the pilot in February"), await text(".source"));
  await key("p"); check("the preview shows what goes out", (await text(".plandiff .out")).includes("March") && (await text("dialog pre")).includes("(message 13)"), await text("dialog"));

  // Someone adds a message while the preview is open.
  await js(`fetch("/api/message", { method: "POST", body: JSON.stringify({ conversation: S.pair[0], role: "user", text: "We'll drop the ground floor." }) })`);
  await click("dialog [data-act=bring]");
  check("a chat that changed meanwhile is not overwritten", (await text("#toast")).includes("changed after you opened this preview"), await text("#toast"));
  check("the picks are still there", (await text(".dock")).includes("3 into Seat finder"), await text(".dock"));
  await key("p"); await click("dialog [data-act=bring]");
  check("the merge goes through", (await text("dialog h2")).includes("Seat finder updated"), await text("dialog h2"));
  check("the tour ends", (await text("#coach")).startsWith("5 of 5"), await text("#coach"));
  await key("Escape", "4");
  check("the history has it", (await text(".event.merge h3")).includes("3 decisions into Seat finder"));
  await click("[data-act=undo-bring]");
  check("undo is recorded, not erased", (await js(`document.querySelectorAll(".event").length`)) === 3 && (await text(".event.undone")).includes("undone later"), await text("#main"));
  await key("/"); await send("Input.insertText", { text: "wiring" }); await sleep(100);
  check("search finds decisions", (await js(`document.querySelectorAll(".found").length`)) === 2, await text("#tree"));
  await js(`acts["open-handoff"]({ format: "project" })`); await idle();
  check("the project can be exported", JSON.parse(await js(`document.querySelector("#package").textContent`)).chats.length === 4);
  await js(`dialog.close()`); await key("Escape");
  for (const [w, h] of [[1440, 900], [1000, 700], [375, 800]]) {
    await send("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: 1, mobile: false });
    const wide = [];
    for (const v of ["map", "review", "bisect", "history"]) { await js(`show("${v}")`); if (await js(`document.documentElement.scrollWidth > innerWidth`)) wide.push(v); }
    check(`everything fits ${w} pixels`, !wide.length, wide);
  }
  check("no script errors", !errors.length, errors);
} catch (e) { failed = true; console.log("FAIL", e.message); } finally {
  const gone = new Promise((r) => chrome.on("exit", r));
  if (ws?.readyState === 1) ws.send(JSON.stringify({ id: 0, method: "Browser.close" })); // lets Chrome end its helpers, which still write to the folder
  app.kill(); await Promise.race([gone, sleep(3000)]); chrome.kill();
  for (let i = 0; i < 20 && fs.existsSync(dir); i++) try { fs.rmSync(dir, { recursive: true, force: true }); } catch { await sleep(250); }
  if (fs.existsSync(dir)) console.log("Left behind:", dir); // untidy, but no fault of the journey
  process.exit(failed ? 1 : 0);
}
