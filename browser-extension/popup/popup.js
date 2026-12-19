// Popup: connection status + live usage for the limited sites.
// All data comes from the service worker's cached state, so the popup opens
// instantly even when the agent is unreachable.

// Durations read the way the app writes them: a zero part is dropped, so it is
// "6m" and not "6m 00s", and a full hour is "1h" rather than "1h 00m".
function formatDuration(total) {
  const seconds = Math.max(0, Math.round(Number(total) || 0));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = seconds % 60;
  if (hours && minutes) return `${hours}h ${String(minutes).padStart(2, "0")}m`;
  if (hours) return `${hours}h`;
  if (minutes && rest) return `${minutes}m ${String(rest).padStart(2, "0")}s`;
  if (minutes) return `${minutes}m`;
  if (rest) return `${rest}s`;
  return "0m";
}

// Why a site is blocked, in words. The protocol's reason codes
// (DAILY_LIMIT_REACHED, ...) are not shown to anyone.
const REASON_TEXT = {
  DAILY_LIMIT_REACHED: "today's limit reached",
  WEEKLY_LIMIT_REACHED: "this week's limit reached",
  SESSION_LIMIT_REACHED: "session limit reached",
  SCHEDULE_BLOCKED: "outside its schedule",
  MANUAL: "paused in Time Manager",
};

function reasonText(reason) {
  return REASON_TEXT[reason] || "blocked";
}

const STATUS_TEXT = {
  connected: (s) => `Connected to the agent (v${s.agentVersion || "?"}), port ${s.port}`,
  connecting: () => "Connecting to the agent…",
  disconnected: () => "Agent not reachable, nothing is being counted",
  disabled: () => "Turned off in settings",
  error: (s) => s.lastError || "Error talking to the agent",
};

const THEMES = ["airy", "navy", "fluent"];

/** Draw the popup in the app's theme; anything else keeps the default. */
function applyTheme(theme) {
  const chosen = THEMES.includes(theme) ? theme : "navy";
  document.documentElement.dataset.theme = chosen;
}

function renderStatus(status) {
  const dot = document.getElementById("status-dot");
  dot.className = "dot " + (status.status === "connected"
    ? "ok"
    : status.status === "connecting" ? "warn" : "bad");
  const line = document.getElementById("status-line");
  line.textContent = (STATUS_TEXT[status.status] || (() => status.status))(status);

  const error = document.getElementById("error");
  if (status.status === "error" && status.lastError) {
    error.textContent = status.lastError;
    error.classList.remove("hidden");
  } else {
    error.classList.add("hidden");
  }
}

function renderCurrent(status) {
  document.getElementById("current-domain").textContent = status.tabDomain || "no web page";
  const state = document.getElementById("current-state");
  const rules = status.rules || [];
  const match = rules.find(
    (rule) => status.tabDomain &&
      (status.tabDomain === rule.domain || status.tabDomain.endsWith("." + rule.domain)),
  );
  if (!match) {
    state.textContent = "Not limited";
    state.className = "muted";
    return;
  }
  state.textContent = match.blocked
    ? `Blocked: ${reasonText(match.reason)}`
    : "Counting towards your limit";
  state.className = match.blocked ? "state blocked" : "state free";
}

function renderTotals(rules) {
  const totals = document.getElementById("totals");
  const today = rules.reduce((sum, rule) => sum + (rule.usedSeconds || 0), 0);
  const week = rules.reduce((sum, rule) => sum + (rule.weeklyUsedSeconds || 0), 0);
  const blocked = rules.filter((rule) => rule.blocked).length;
  const bits = [];
  if (today > 0) bits.push(`${formatDuration(today)} today`);
  if (week > 0) bits.push(`${formatDuration(week)} this week`);
  if (blocked > 0) bits.push(`${blocked} blocked`);
  totals.textContent = bits.join(" · ");
}

function renderRules(status) {
  const list = document.getElementById("rules");
  const empty = document.getElementById("no-rules");
  const rules = (status.rules || []).slice().sort((a, b) => a.domain.localeCompare(b.domain));
  renderTotals(rules);
  list.replaceChildren();
  if (rules.length === 0) {
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");
  for (const rule of rules) {
    const item = document.createElement("li");

    const row = document.createElement("div");
    row.className = "row";
    const domain = document.createElement("span");
    domain.className = "domain";
    domain.textContent = rule.domain;
    const state = document.createElement("span");
    state.className = "state " + (rule.blocked ? "blocked" : "free");
    state.textContent = rule.blocked ? reasonText(rule.reason)
      : `${formatDuration(rule.remainingSeconds)} left`;
    row.append(domain, state);

    item.appendChild(row);

    // One bar per budget the rule actually has: the day, then the week.
    const budgets = [];
    if (typeof rule.usedSeconds === "number" && rule.limitSeconds) {
      budgets.push({ used: rule.usedSeconds, limit: rule.limitSeconds, label: "today" });
    }
    if (typeof rule.weeklyUsedSeconds === "number" && rule.weeklyLimitSeconds) {
      budgets.push({
        used: rule.weeklyUsedSeconds, limit: rule.weeklyLimitSeconds, label: "this week",
      });
    }
    for (const budget of budgets) {
      const bar = document.createElement("div");
      bar.className = "bar";
      const fill = document.createElement("span");
      const ratio = Math.min(1, budget.used / budget.limit);
      fill.style.width = `${Math.round(ratio * 100)}%`;
      if (ratio >= 1) fill.className = "full";
      else if (ratio >= 0.8) fill.className = "high";
      bar.appendChild(fill);
      item.appendChild(bar);

      const used = document.createElement("span");
      used.className = "used";
      used.textContent = `${formatDuration(budget.used)} of ` +
        `${formatDuration(budget.limit)} ${budget.label}`;
      item.appendChild(used);
    }
    list.appendChild(item);
  }
}

function ask() {
  chrome.runtime.sendMessage({ type: "GET_STATUS" }, (status) => {
    if (chrome.runtime.lastError || !status) {
      renderStatus({ status: "error", lastError: "Service worker unavailable." });
      return;
    }
    applyTheme(status.theme);
    document.getElementById("enabled").checked = status.enabled !== false;
    renderStatus(status);
    renderCurrent(status);
    renderRules(status);
  });
}

document.getElementById("reconnect").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "RECONNECT" }, () => ask());
});
document.getElementById("enabled").addEventListener("change", (event) => {
  const enabled = event.target.checked;
  chrome.runtime.sendMessage({ type: "SET_ENABLED", enabled }, () => ask());
});
document.getElementById("options").addEventListener("click", () => {
  chrome.runtime.openOptionsPage();
});
document.getElementById("guide").addEventListener("click", () => {
  // The guide is a page inside the extension; opening it in a tab keeps the
  // popup from closing before the user reads two lines.
  chrome.tabs.create({ url: chrome.runtime.getURL("guide/guide.html") });
});

ask();
setInterval(ask, 2000);
