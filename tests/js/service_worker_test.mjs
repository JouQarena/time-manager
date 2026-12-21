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
let tabActivatedListener = null;

// The active tab the fake chrome reports, and the icon bytes Chrome would serve
// from `/_favicon/` for it. The worker must never fetch anything else.
const activeTab = { id: 7, url: "", active: true, audible: false };
const PNG_BYTES = new Uint8Array([
  0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a,
  0x00, 0x00, 0x00, 0x0d, 0x49, 0x48, 0x44, 0x52,
]);
const fetchCalls = [];
globalThis.fetch = async (url) => {
  fetchCalls.push(String(url));
  if (!String(url).includes("/_favicon/")) {
    throw new Error(`unexpected fetch: ${url}`);
  }
  return { ok: true, arrayBuffer: async () => PNG_BYTES.slice().buffer };
};

const noopEvent = () => ({ addListener() {} });

globalThis.chrome = {
  runtime: {
    onInstalled: noopEvent(),
    onStartup: noopEvent(),
    onMessage: { addListener(fn) { messageListener = fn; } },
    getURL: (path) => `chrome-extension://tm-test${path}`,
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
    query: async () => (activeTab.url ? [activeTab] : []),
    sendMessage: () => Promise.resolve(),
    create() {},
    onActivated: { addListener(fn) { tabActivatedListener = fn; } },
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

  // ---------------------------------------------------------------- case 5
  // The active tab's own icon travels with TAB_ACTIVITY, read from Chrome's
  // cache at the extension's own origin. Nothing else may be fetched.
  // A clean live connection first: the socket above was closed on purpose.
  messageListener({ type: "RECONNECT" }, {}, () => {});
  await settle();
  const live = sockets[sockets.length - 1];
  live.open();
  live.deliver({ type: "WELCOME", agent_version: "1.0.0", website_rules: [] });
  await settle();

  activeTab.url = "https://www.youtube.com/watch?v=abc";
  tabActivatedListener();
  await settle();
  const withIcon = live.sent
    .map((raw) => JSON.parse(raw))
    .filter((message) => message.type === "TAB_ACTIVITY" && message.domain)
    .pop();
  check("tab activity carries the page's icon", Boolean(withIcon && withIcon.favicon),
        withIcon ? withIcon.favicon.slice(0, 40) : "no message");
  check("the icon is an inline PNG data URL",
        Boolean(withIcon) && withIcon.favicon.startsWith("data:image/png;base64,"),
        withIcon ? withIcon.favicon.slice(0, 30) : "");
  check("the icon is read from the extension's own favicon endpoint",
        fetchCalls.length > 0 && fetchCalls.every((url) => url.includes("/_favicon/")),
        fetchCalls.join(", "));
  check("the endpoint is asked for this page",
        fetchCalls.length > 0 && fetchCalls[0].includes("pageUrl=https%3A%2F%2Fwww.youtube.com"),
        fetchCalls[0] || "");

  // The same domain again: the icon comes from memory, no second read.
  const readsBefore = fetchCalls.length;
  tabActivatedListener();
  await settle();
  check("a known domain does not re-read its icon", fetchCalls.length === readsBefore,
        `${fetchCalls.length - readsBefore} extra reads`);

  // A page Chrome has no icon for sends an empty field, never a broken one.
  activeTab.url = "https://no-icon.example/page";
  globalThis.fetch = async () => ({ ok: false, arrayBuffer: async () => new ArrayBuffer(0) });
  tabActivatedListener();
  await settle();
  const withoutIcon = live.sent
    .map((raw) => JSON.parse(raw))
    .filter((message) => message.type === "TAB_ACTIVITY" &&
                         message.domain === "no-icon.example")
    .pop();
  check("a page without an icon reports an empty field",
        Boolean(withoutIcon) && withoutIcon.favicon === "",
        withoutIcon ? JSON.stringify(withoutIcon.favicon) : "no message");

  // ---------------------------------------------------------------- case 6
  // A study sitting's website setting. Three explicit choices, and the policy
  // is never inferred from an empty list: an empty allow-list under "allowlist"
  // means no site is allowed, which is not the same as "open".
  function decision(domain) {
    let answer = null;
    messageListener({ type: "GET_DECISION", domain }, {}, (response) => { answer = response; });
    return answer;
  }
  const studyState = (overrides) => ({
    type: "STUDY_STATE", active: true, subject: "منطق",
    allowed_domains: [], counted_domains: [], on_break: false, ...overrides,
  });

  // 1. Block all: everything is outside the list.
  live.deliver(studyState({ website_policy: "block_all" }));
  await settle();
  const blockedAll = decision("www.youtube.com");
  check("block all blocks an ordinary site", blockedAll.blocked === true,
        JSON.stringify(blockedAll));
  check("...and the popup can say why", blockedAll.reason === "STUDY_SESSION", blockedAll.reason);
  check("...naming the subject", /منطق/.test(blockedAll.message), blockedAll.message);
  check("block all also blocks a site that would otherwise be fine",
        decision("khanacademy.org").blocked === true,
        JSON.stringify(decision("khanacademy.org")));

  // 2. Only the allowed websites: the list is the whole answer.
  live.deliver(studyState({
    website_policy: "allowlist", allowed_domains: ["khanacademy.org"],
  }));
  await settle();
  check("a site on the allowed list is allowed",
        decision("khanacademy.org").blocked === false,
        JSON.stringify(decision("khanacademy.org")));
  check("a subdomain of an allowed site is allowed",
        decision("sub.khanacademy.org").blocked === false,
        JSON.stringify(decision("sub.khanacademy.org")));
  check("a site off the allowed list is blocked",
        decision("www.youtube.com").blocked === true,
        JSON.stringify(decision("www.youtube.com")));

  // ...and an empty list under "allowlist" allows nothing (not "open").
  live.deliver(studyState({ website_policy: "allowlist", allowed_domains: [] }));
  await settle();
  check("an empty allowed list allows no site at all",
        decision("www.youtube.com").blocked === true,
        JSON.stringify(decision("www.youtube.com")));

  // 3. Open internet: study mode adds no restriction of its own.
  live.deliver(studyState({ website_policy: "open" }));
  await settle();
  check("open internet leaves the web alone",
        decision("www.youtube.com").blocked === false,
        JSON.stringify(decision("www.youtube.com")));

  // A break releases the list under either restrictive policy.
  live.deliver(studyState({ website_policy: "block_all", on_break: true }));
  await settle();
  check("a break releases the website setting",
        decision("www.youtube.com").blocked === false,
        JSON.stringify(decision("www.youtube.com")));

  // An older agent sends only website_mode; it maps onto the two policies.
  live.deliver({
    type: "STUDY_STATE", active: true, subject: "منطق",
    allowed_domains: [], counted_domains: [], website_mode: "unrestricted",
  });
  await settle();
  check("an older agent's \"unrestricted\" reads as open internet",
        decision("www.youtube.com").blocked === false,
        JSON.stringify(decision("www.youtube.com")));

  live.deliver({ type: "STUDY_STATE", active: false });
  await settle();
  check("with no sitting running, a usage rule answers again",
        decision("www.youtube.com").reason !== "STUDY_SESSION",
        decision("www.youtube.com").reason);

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
