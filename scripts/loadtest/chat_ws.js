// Chat load test (k6): many users holding chat sockets and sending turns.
//
// Run it against a STAGING API only, never production or the shared dev API
// (docs/SCALING.md "Load test"). Staging runs ENVIRONMENT=development with dev
// login open to the load machine and no OPENROUTER_API_KEY, so every model call is
// the mock and the test measures Recall itself: sign-in, the socket, quota, the
// turn's reads, the save, Postgres and Redis.
//
//   BASE_URL=https://recall-staging.fly.dev k6 run scripts/loadtest/chat_ws.js
//   BASE_URL=... MAX_VUS=200 RAMP=5m HOLD=10m k6 run scripts/loadtest/chat_ws.js
//
// Each virtual user (VU) opens a chat socket, sends TURNS turns with a think time
// between them, closes the socket and starts again. VUs share accounts,
// VUS_PER_USER to an account (under the server's 5 sockets per account), and
// setup() signs the accounts in at most 24 a minute (dev login allows 30 a minute
// per address). It reports first-token latency (p50/p95), whole-turn time, turn
// errors by code, and sockets opened, refused and closed early.

import http from "k6/http";
import ws from "k6/ws";
import { check, sleep } from "k6";
import { Counter, Rate, Trend } from "k6/metrics";

const BASE_URL = (__ENV.BASE_URL || "").replace(/\/+$/, "");
const MAX_VUS = Number(__ENV.MAX_VUS || 50);
const VUS_PER_USER = Number(__ENV.VUS_PER_USER || 4);
const TURNS = Number(__ENV.TURNS || 10);
const THINK_MIN_S = Number(__ENV.THINK_MIN_S || 10);
const THINK_MAX_S = Number(__ENV.THINK_MAX_S || 20);
const TURN_TIMEOUT_MS = Number(__ENV.TURN_TIMEOUT_MS || 90000);
const LOGIN_GAP_S = Number(__ENV.LOGIN_GAP_S || 2.5);
const USERS = Math.max(1, Math.ceil(MAX_VUS / VUS_PER_USER));
const SUMMARY_FILE = __ENV.SUMMARY_FILE || "loadtest-summary.json";

const PROMPTS = [
  "Hi! How is your day going?",
  "Give me three ideas for a quick vegetarian dinner.",
  "What is the difference between a list and a tuple in Python?",
  "Explain photosynthesis in two sentences.",
  "Write a short, friendly message to cancel a meeting.",
  "What are some tips for sleeping better?",
];

// The codes a turn's error frame carries (modules/chat/transport/stream_events.py), plus the test's own.
const ERROR_CODES = [
  "busy",
  "rate_limited",
  "quota_exceeded",
  "spend_cap",
  "unavailable",
  "failed",
  "server_restarting",
  "timeout",
  "socket_closed",
];

export const options = {
  setupTimeout: `${Math.ceil(USERS * LOGIN_GAP_S + 60)}s`,
  scenarios: {
    chat: {
      executor: "ramping-vus",
      startVUs: 0,
      stages: [
        { duration: __ENV.RAMP || "3m", target: MAX_VUS },
        { duration: __ENV.HOLD || "5m", target: MAX_VUS },
        { duration: __ENV.RAMP_DOWN || "1m", target: 0 },
      ],
      gracefulRampDown: "90s",
    },
  },
  summaryTrendStats: ["med", "p(95)", "p(99)", "max"],
  thresholds: {
    first_token_ms: ["p(95)<3000"],
    turn_failed: ["rate<0.01"],
    ws_refused: ["count<1"],
    // Listed so each code is counted on its own in the summary (always passes).
    ...Object.fromEntries(ERROR_CODES.map((code) => [`turn_errors{code:${code}}`, ["count>=0"]])),
  },
};

const firstTokenMs = new Trend("first_token_ms", true);
const turnMs = new Trend("turn_ms", true);
const turnFailed = new Rate("turn_failed");
const turnErrors = new Counter("turn_errors");
const turnsDone = new Counter("turns_done");
const wsOpened = new Counter("ws_opened");
const wsRefused = new Counter("ws_refused");
const wsClosedEarly = new Counter("ws_closed_early");

function uuid4() {
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}

function between(min, max) {
  return min + Math.random() * (max - min);
}

function json(method, path, token, body) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  return http.request(method, `${BASE_URL}${path}`, body ? JSON.stringify(body) : null, {
    headers,
    tags: { name: path.replace(/[0-9a-f-]{36}/g, ":id") },
  });
}

export function setup() {
  if (!/^https?:\/\//.test(BASE_URL)) {
    throw new Error("Set BASE_URL to the staging API, e.g. BASE_URL=https://recall-staging.fly.dev");
  }
  const health = http.get(`${BASE_URL}/health/dependencies`);
  if (health.status !== 200) {
    throw new Error(`${BASE_URL}/health/dependencies answered ${health.status}; is staging up?`);
  }
  const tokens = [];
  for (let i = 0; i < USERS; i += 1) {
    const res = json("POST", "/auth/dev", null, {
      email: `loadtest-${i}@loadtest.recall.local`,
      name: `Load ${i}`,
      ai_data_consent: true,
      device_label: "k6",
      platform: "k6",
    });
    if (res.status !== 200) {
      // Production and a staging without dev login answer 404 or 403 here: stop at once.
      throw new Error(`dev login answered ${res.status}: ${res.body}. Is this staging with dev login on?`);
    }
    tokens.push(res.json("access_token"));
    if (i + 1 < USERS) sleep(LOGIN_GAP_S);
  }
  return { tokens };
}

function runSocket(token, chatId) {
  const wsUrl = `${BASE_URL.replace(/^http/, "ws")}/ws/chats/${chatId}`;
  let sent = 0;
  let turnStart = 0;
  let gotToken = false;
  let open = false; // the current turn has not ended yet
  let finishedTurns = false;

  const res = ws.connect(wsUrl, {}, (socket) => {
    const endTurn = (failed, code) => {
      if (!open) return;
      open = false;
      turnFailed.add(failed);
      if (failed) turnErrors.add(1, { code });
      else {
        turnsDone.add(1);
        turnMs.add(Date.now() - turnStart);
      }
      if (sent >= TURNS) {
        finishedTurns = true;
        socket.close();
        return;
      }
      socket.setTimeout(sendTurn, between(THINK_MIN_S, THINK_MAX_S) * 1000);
    };

    const sendTurn = () => {
      sent += 1;
      const turn = sent;
      open = true;
      gotToken = false;
      turnStart = Date.now();
      socket.send(
        JSON.stringify({
          type: "message",
          content: PROMPTS[Math.floor(Math.random() * PROMPTS.length)],
          attachment_ids: [],
          model: null,
          client_message_id: uuid4(),
          client_timezone: "UTC",
          client_location: null,
          client_latitude: null,
          client_longitude: null,
        }),
      );
      // k6/ws timers cannot be cleared: the deadline checks it is still this turn's.
      socket.setTimeout(() => {
        if (open && sent === turn) endTurn(true, "timeout");
      }, TURN_TIMEOUT_MS);
    };

    socket.on("open", () => {
      wsOpened.add(1);
      socket.send(JSON.stringify({ token, client_timezone: "UTC" }));
      sendTurn();
    });

    socket.on("message", (raw) => {
      let event;
      try {
        event = JSON.parse(raw);
      } catch (_err) {
        return;
      }
      if (event.type === "token" && !gotToken) {
        gotToken = true;
        firstTokenMs.add(Date.now() - turnStart);
      } else if (event.type === "done") {
        endTurn(false, "");
      } else if (event.type === "error") {
        endTurn(true, String(event.code || "error"));
      }
    });

    socket.on("close", (code) => {
      if (open) {
        open = false;
        turnFailed.add(true);
        turnErrors.add(1, { code: "socket_closed" });
      }
      if (!finishedTurns) wsClosedEarly.add(1, { code: String(code === undefined ? "?" : code) });
    });

    socket.on("error", (err) => {
      if (__ENV.DEBUG) console.warn(`socket error: ${err.error()}`);
    });
  });

  if (!check(res, { "socket opened (101)": (r) => r && r.status === 101 })) {
    wsRefused.add(1, { status: String(res ? res.status : 0) });
    sleep(5);
  }
}

export default function (data) {
  const token = data.tokens[(__VU - 1) % data.tokens.length];
  const chat = json("POST", "/chats", token, { model: "auto" });
  if (!check(chat, { "chat created (201)": (r) => r.status === 201 })) {
    turnErrors.add(1, { code: `create_chat_${chat.status}` });
    sleep(5);
    return;
  }
  runSocket(token, chat.json("id"));
}

function trend(data, name) {
  const values = (data.metrics[name] || {}).values || {};
  const fmt = (v) => (v === undefined ? "-" : `${Math.round(v)} ms`);
  return `p50 ${fmt(values.med)}  p95 ${fmt(values["p(95)"])}  p99 ${fmt(values["p(99)"])}  max ${fmt(values.max)}`;
}

function count(data, name) {
  const values = (data.metrics[name] || {}).values || {};
  return values.count || 0;
}

function byCode(data) {
  const parts = ERROR_CODES.map((code) => [code, count(data, `turn_errors{code:${code}}`)])
    .filter(([, n]) => n > 0)
    .map(([code, n]) => `${code} ${n}`);
  return parts.length ? `: ${parts.join(", ")}` : "";
}

export function handleSummary(data) {
  const failed = (data.metrics.turn_failed || {}).values || {};
  const lines = [
    `Recall chat load test against ${BASE_URL}`,
    `  peak VUs           ${((data.metrics.vus_max || {}).values || {}).max || MAX_VUS} (${USERS} accounts)`,
    `  first token        ${trend(data, "first_token_ms")}`,
    `  whole turn         ${trend(data, "turn_ms")}`,
    `  turns done         ${count(data, "turns_done")}`,
    `  turn errors        ${count(data, "turn_errors")} (${((failed.rate || 0) * 100).toFixed(2)}% of turns)${byCode(data)}`,
    `  sockets opened     ${count(data, "ws_opened")}`,
    `  sockets refused    ${count(data, "ws_refused")}`,
    `  closed mid-session ${count(data, "ws_closed_early")}`,
    "",
  ];
  return { stdout: lines.join("\n"), [SUMMARY_FILE]: JSON.stringify(data, null, 2) };
}
