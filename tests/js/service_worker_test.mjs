// Drives the MV3 service worker under a fake chrome.* and a fake WebSocket.
//
// The two bugs this covers only exist in the event order a browser produces:
// a socket that closes right after an ERROR (the close used to overwrite the
// reason with "disconnected"), and a second forced connect while the first is
// still opening (the second closed the first, whose close handler then nulled
// the live socket, so it never heartbeated and the agent dropped it as stale).
//
// Usage: node service_worker_test.mjs <browser-extension dir>
// Run from tests/test_extension_assets.py. Exits non-zero on the first failure.

import { pathToFileURL } from "node:url";
import { join } from "node:path";

const extDir = process.argv[2];
if (!extDir) {
  console.error("usage: node service_worker_test.mjs <extension dir>");
  process.exit(2);
}

const failures = [];
function check(label, condition, detail = "") {
  if (condition) {
    console.log(`ok   ${label}`);
  } else {
    failures.push(`${label}${detail ? ` (${detail})` : ""}`);
    console.log(`FAIL ${label}${detail ? ` (${detail})` : ""}`);
  }
}

// ------------------------------------------------------------------ fake socket
const sockets = [];

class FakeWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;

  constructor(url) {
    this.url = url;
    this.readyState = FakeWebSocket.CONNECTING;
    this.listeners = new Map();
    this.sent = [];
    sockets.push(this);
  }

  addEventListener(type, handler) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(handler);
  }

  emit(type, event = {}) {
    for (const handler of this.listeners.get(type) || []) handler(event);
  }

  send(data) {
    this.sent.push(data);
  }

  // Like the browser: "close" arrives after the current task, never inline.
  close() {
    this.readyState = FakeWebSocket.CLOSED;
    setTimeout(() => this.emit("close", { code: 1000, reason: "" }), 0);
  }

  // Test helpers, not part of the WebSocket API.
  open() {
    this.readyState = FakeWebSocket.OPEN;
    this.emit("open", {});
  }

  deliver(message) {
    this.emit("message", { data: JSON.stringify(message) });
  }
}

globalThis.WebSocket = FakeWebSocket;
// Node's `navigator` is read-only; the worker only asks for a user agent.
Object.defineProperty(globalThis, "navigator", {
  configurable: true,
  value: { userAgent: "Mozilla/5.0 Chrome/120" },
});

// -------------------------------------------------------------------- fake chrome
const store = {
  agentToken: "a".repeat(64),
  agentPort: 17846,
  agentHost: "127.0.0.1",
  enabled: true,
  browserId: "browser-under-test",
};

let messageListener = null;
let storageListener = null;

const noopEvent = () => ({ addListener() {} });

globalThis.chrome = {
  runtime: {
    onInstalled: noopEvent(),
    onStartup: noopEvent(),
    onMessage: { addListener(fn) { messageListener = fn; } },
    getURL: (path) => path,
    lastError: null,
  },
  alarms: { create() {}, onAlarm: noopEvent() },
  storage: {
    local: {
      async get(keys) {
        const out = {};
        for (const key of keys || Object.keys(store)) {
          if (key in store) out[key] = store[key];
        }
        return out;
      },
      async set(patch) { Object.assign(store, patch); },
    },
    onChanged: { addListener(fn) { storageListener = fn; } },
  },
  tabs: {
    query: async () => [],
    sendMessage: () => Promise.resolve(),
    create() {},
    onActivated: noopEvent(),
    onRemoved: noopEvent(),
    onUpdated: noopEvent(),
  },
  windows: { getLastFocused: async () => null, onFocusChanged: noopEvent() },
  action: { setBadgeText() {}, setBadgeBackgroundColor() {}, setTitle() {} },
};

// ------------------------------------------------------------------- helpers
const settle = () => new Promise((resolve) => setTimeout(resolve, 25));

function status() {
  let answer = null;
  messageListener({ type: "GET_STATUS" }, {}, (response) => { answer = response; });
  return answer;
}

async function main() {
  await import(pathToFileURL(join(extDir, "background", "service-worker.js")).href);
  await settle();
  check("the worker connects on load", sockets.length === 1, `${sockets.length} sockets`);

  // ---------------------------------------------------------------- case 1
  // A rejected token: the reason must survive the close that follows.
  const first = sockets[0];
  first.open();
  first.deliver({ type: "WELCOME", agent_version: "1.0.0", website_rules: [] });
  await settle();
  check("connected after WELCOME", status().status === "connected", status().status);

  first.deliver({ type: "ERROR", code: "AUTH_FAILED", message: "Invalid token." });
  await settle();
  const afterError = status();
  check("a rejected token keeps the error status", afterError.status === "error",
        afterError.status);
  check("the reason is a sentence, not a code",
        /token/i.test(afterError.lastError) && !afterError.lastError.includes("AUTH_FAILED"),
        afterError.lastError);

  // The browser now fires the close that used to wipe it.
  first.close();
  await settle();
  const afterClose = status();
  check("the close does not overwrite the reason", afterClose.status === "error",
        afterClose.status);
  check("the reason is still there", /token/i.test(afterClose.lastError),
        afterClose.lastError);

  // ---------------------------------------------------------------- case 2
  // Save & test: the settings write fires storage.onChanged, then the page
  // sends RECONNECT. That is one connection, not two.
  const before = sockets.length;
  storageListener({ agentPort: { newValue: 17846 } }, "local");
  await settle();
  messageListener({ type: "RECONNECT" }, {}, () => {});
  await settle();
  const opened = sockets.length - before;
  check("Save & test opens exactly one connection", opened === 1, `${opened} opened`);

  // ---------------------------------------------------------------- case 3
  // A closed app (or a wrong port): no WELCOME, the socket errors and closes.
  const third = sockets[sockets.length - 1];
  third.emit("error", {});
  third.close();
  await settle();
  const afterRefused = status();
  check("an unreachable agent reads as disconnected", afterRefused.status === "disconnected",
        afterRefused.status);
  check("with a reason the popup can print", Boolean(afterRefused.lastError),
        afterRefused.lastError);

  // ---------------------------------------------------------------- case 4
  // The surviving socket is the live one: it accepts a WELCOME and reconnects
  // the link (before the fix the orphaned socket left this at "disconnected").
  const last = sockets[sockets.length - 1];
  last.open();
  last.deliver({ type: "WELCOME", agent_version: "1.0.0", website_rules: [] });
  await settle();
  check("the surviving socket is the live one", status().status === "connected",
        status().status);

  if (failures.length) {
    console.error(`\n${failures.length} failure(s):`);
    for (const failure of failures) console.error(`  - ${failure}`);
    process.exit(1);
  }
  console.log("\nall service-worker checks passed");
  process.exit(0);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
