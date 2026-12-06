// 用 CDP 给手机端界面截图（无第三方依赖，Node 22+）
// 用法：node tools/screenshot.mjs <输出目录> <url1> [url2 ...]
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const EDGE = process.env.EDGE_PATH ||
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const outDir = process.argv[2];
const urls = process.argv.slice(3);
if (!outDir || !urls.length) {
  console.error("usage: node tools/screenshot.mjs <outDir> <url...>");
  process.exit(1);
}
mkdirSync(outDir, { recursive: true });

const port = 9333 + Math.floor(Math.random() * 500);
const profile = join(tmpdir(), "zcm-shot-" + Date.now());
const proc = spawn(EDGE, [
  "--headless=new",
  "--disable-gpu",
  "--hide-scrollbars",
  "--no-first-run",
  "--no-default-browser-check",
  "--remote-debugging-port=" + port,
  "--user-data-dir=" + profile,
  "--window-size=412,915",
  "about:blank",
], { stdio: "ignore" });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function getWs() {
  for (let i = 0; i < 60; i++) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/list`);
      const list = await res.json();
      const page = list.find((t) => t.type === "page");
      if (page) return page.webSocketDebuggerUrl;
    } catch { /* retry */ }
    await sleep(300);
  }
  throw new Error("CDP not ready");
}

const errors = [];
let ws, seq = 0;
const pending = new Map();

function send(method, params = {}) {
  const id = ++seq;
  ws.send(JSON.stringify({ id, method, params }));
  return new Promise((resolve, reject) => pending.set(id, { resolve, reject }));
}

function onMessage(raw) {
  let msg;
  try { msg = JSON.parse(raw); } catch { return; }
  if (msg.id && pending.has(msg.id)) {
    const p = pending.get(msg.id);
    pending.delete(msg.id);
    if (msg.error) p.reject(new Error(msg.error.message));
    else p.resolve(msg.result);
    return;
  }
  if (msg.method === "Runtime.exceptionThrown") {
    const d = msg.params.exceptionDetails;
    errors.push("EXC: " + (d.exception?.description || d.text));
  }
  if (msg.method === "Runtime.consoleAPICalled" && msg.params.type === "error") {
    errors.push("CONSOLE: " + msg.params.args.map((a) => a.value ?? a.description ?? "").join(" "));
  }
  if (msg.method === "Log.entryAdded" && msg.params.entry.level === "error") {
    errors.push("LOG: " + msg.params.entry.text + " " + (msg.params.entry.url || ""));
  }
}

try {
  const wsUrl = await getWs();
  ws = new WebSocket(wsUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  ws.onmessage = (ev) => onMessage(ev.data);

  await send("Page.enable");
  await send("Runtime.enable");
  await send("Log.enable");
  await send("Emulation.setDeviceMetricsOverride", {
    width: 412, height: 915, deviceScaleFactor: 2, mobile: true,
  });

  for (let i = 0; i < urls.length; i++) {
    const url = urls[i];
    await send("Page.navigate", { url: "about:blank" });
    await sleep(200);
    await send("Page.navigate", { url });
    await sleep(3200);
    if (process.env.SHOT_EVAL) {
      try {
        await send("Runtime.evaluate", { expression: process.env.SHOT_EVAL, awaitPromise: true });
      } catch (e) {
        errors.push("EVAL: " + e.message);
      }
      await sleep(1500);
    }
    const shot = await send("Page.captureScreenshot", { format: "png" });
    const name = (url.match(/#(\w+)/) ? url.match(/#(\w+)/)[1] : "tab" + i) + ".png";
    const file = join(outDir, name);
    writeFileSync(file, Buffer.from(shot.data, "base64"));
    console.log("saved", file);
  }
} catch (e) {
  console.error("ERROR", e.message);
} finally {
  try { ws && ws.close(); } catch { /* ignore */ }
  try { proc.kill(); } catch { /* ignore */ }
  await sleep(500);
  try { rmSync(profile, { recursive: true, force: true }); } catch { /* ignore */ }
  if (errors.length) {
    console.log("--- page errors ---");
    for (const e of [...new Set(errors)].slice(0, 20)) console.log(e);
  } else {
    console.log("no page errors");
  }
}
