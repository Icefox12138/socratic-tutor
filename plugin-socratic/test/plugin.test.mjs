// Contract tests for the tools bundle: it must degrade, not crash, without a sidecar.
import assert from "node:assert/strict";
import { test, beforeEach } from "node:test";

import { apply } from "../index.js";
import { reset } from "../lib/transport.js";

function harness(baseUrl) {
  const tools = [];
  const listeners = [];
  const sections = [];
  const ctx = {
    on(event) { listeners.push(event); },
    systemPrompt: { section(section) { sections.push(section && section.name); } },
    tools: { register(t) { tools.push(t); } },
  };
  apply(ctx, { baseUrl });
  const byName = Object.fromEntries(tools.map((t) => [t.name, t]));
  return { tools, byName, listeners, sections };
}

function downFetch() {
  globalThis.fetch = async () => { throw new Error("ECONNREFUSED 127.0.0.1:8765"); };
}

function upFetch(bodies) {
  globalThis.fetch = async (url) => {
    const path = String(url).replace("http://127.0.0.1:8765", "");
    const body = bodies[path.split("?")[0]] || {};
    return {
      ok: true,
      status: 200,
      text: async () => JSON.stringify(body),
      arrayBuffer: async () => new ArrayBuffer(3),
    };
  };
}

beforeEach(() => { reset(); });

test("registers the full tool surface", () => {
  const { tools } = harness("http://127.0.0.1:8765");
  const names = tools.map((t) => t.name).sort();
  for (const want of ["kb_search", "kb_read", "lexical_search", "chapter_lookup",
    "cite_verify", "compute_math", "ptc_calc", "review_session",
    "socratic_critic", "socratic_health", "socratic_init", "socratic_state",
    "socratic_step"]) {
    assert.ok(names.includes(want), "missing " + want);
  }
  assert.equal(tools.length, 13);
});

test("the tools bundle registers no teaching behaviour", () => {
  const { listeners, sections } = harness("http://127.0.0.1:8765");
  assert.deepEqual(listeners, [], "tools must not hook llm/stream or agent/pre-step");
  assert.deepEqual(sections, [], "tools must not add a system-prompt section");
});

test("a tool returns a structured error when the sidecar is down", async () => {
  downFetch();
  const { byName } = harness("http://127.0.0.1:8765");
  const out = JSON.parse(await byName.kb_search.execute({ query: "导数" }, {}));
  assert.equal(out.ok, false);
  assert.equal(out.error, "sidecar_unreachable");
  assert.equal(out.tool, "kb_search");
  assert.match(out.hint, /sidecar/);
});

test("socratic_health still answers when the sidecar is down", async () => {
  downFetch();
  const { byName } = harness("http://127.0.0.1:8765");
  const out = JSON.parse(await byName.socratic_health.execute({}, {}));
  assert.equal(out.reachable, false);
});

test("tools pass through when the sidecar is up", async () => {
  upFetch({ "/v1/search": { ok: true, mode: "fts", results: [{ chunk_id: 1 }] } });
  const { byName } = harness("http://127.0.0.1:8765");
  const out = JSON.parse(await byName.kb_search.execute({ query: "导数" }, {}));
  assert.equal(out.mode, "fts");
  assert.equal(out.results.length, 1);
});

test("baseUrl override is honoured", async () => {
  const seen = [];
  globalThis.fetch = async (url) => {
    seen.push(String(url));
    return { ok: true, status: 200, text: async () => "{}", arrayBuffer: async () => new ArrayBuffer(1) };
  };
  const { byName } = harness("http://example.test:9999");
  await byName.kb_search.execute({ query: "x" }, {});
  assert.ok(seen.some((u) => u.startsWith("http://example.test:9999/health")), seen.join(","));
  assert.ok(seen.some((u) => u.startsWith("http://example.test:9999/v1/search")), seen.join(","));
});

test("socratic_step forwards expected so one-token answers can be accepted", async () => {
  const bodies = [];
  globalThis.fetch = async (url, init) => {
    if (String(url).endsWith("/v1/state/step")) bodies.push(JSON.parse(init.body));
    return { ok: true, status: 200, text: async () => "{}", arrayBuffer: async () => new ArrayBuffer(1) };
  };
  const { byName } = harness("http://127.0.0.1:8765");
  await byName.socratic_step.execute(
    { event: "asked", text: "主动词是哪个词？", rubric: "cano", expected: "cano" }, {},
  );
  assert.equal(bodies.length, 1);
  assert.equal(bodies[0].expected, "cano");
  assert.equal(bodies[0].rubric, "cano");
  assert.equal(bodies[0].text, "主动词是哪个词？");
});

test("the state tools accept an explicit session_id to resume a seeded session", async () => {
  const steps = [];
  const urls = [];
  globalThis.fetch = async (url, init) => {
    urls.push(String(url));
    if (String(url).endsWith("/v1/state/step")) steps.push(JSON.parse(init.body));
    return { ok: true, status: 200, text: async () => "{}", arrayBuffer: async () => new ArrayBuffer(1) };
  };
  const { byName } = harness("http://127.0.0.1:8765");
  // the DSH session id is new after a continue; the old teaching session still exists
  const exec = { agent: { session: { id: "session-new" } } };
  await byName.socratic_state.execute({ session_id: "session-old" }, exec);
  await byName.socratic_step.execute(
    { event: "answer", text: "canō", session_id: "session-old" }, exec,
  );
  assert.ok(urls.some((u) => u.endsWith("/v1/state/session-old")), urls.join(","));
  assert.equal(steps.length, 1);
  assert.equal(steps[0].session_id, "session-old");
  // without the override the derived DSH session id is still used
  await byName.socratic_state.execute({}, exec);
  assert.ok(urls.some((u) => u.endsWith("/v1/state/session-new")), urls.join(","));
});

test("socratic_step no longer exposes result and explains a 404 recovery", async () => {
  globalThis.fetch = async (url) => {
    if (String(url).endsWith("/v1/state/step")) {
      return { ok: false, status: 404, text: async () => JSON.stringify({ detail: "session not initialized" }) };
    }
    return { ok: true, status: 200, text: async () => "{}", arrayBuffer: async () => new ArrayBuffer(1) };
  };
  const { byName } = harness("http://127.0.0.1:8765");
  const params = byName.socratic_step.parameters.properties;
  assert.equal(params.result, undefined, "rule 8: the tutor must not fill the verdict");
  assert.ok(params.session_id, "missing session_id override");
  const out = JSON.parse(await byName.socratic_step.execute(
    { event: "answer", text: "canō" }, {},
  ));
  assert.equal(out.ok, false);
  assert.equal(out.status, 404);
  assert.ok(out.hint.includes("session_id"), out.hint);
  assert.ok(out.hint.includes("学生"), out.hint);
});
