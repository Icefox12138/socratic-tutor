// Contract tests for the teaching layer: charter, stream rewrite, pre-step summary.
import assert from "node:assert/strict";
import { test, beforeEach } from "node:test";

import {
  apply, charterText, DEFAULT_SUMMARY, MISSING_SUMMARY, makePreStepHandler, makeStreamHandler,
} from "../index.js";
import { rewrites, streamMode } from "../lib/stream-mode.js";

function downFetch() {
  globalThis.fetch = async () => { throw new Error("ECONNREFUSED 127.0.0.1:8765"); };
}

function statusFetch(status) {
  const payload = { detail: { code: "http_" + status } };
  globalThis.fetch = async () => ({
    ok: false, status,
    json: async () => payload,
    text: async () => JSON.stringify(payload),
  });
}

function upFetch(bodies) {
  globalThis.fetch = async (url) => {
    const path = String(url).replace("http://127.0.0.1:8765", "");
    const body = bodies[path.split("?")[0]] || {};
    return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
  };
}

/** Drive a plain teaching stream through the handler and collect its text. */
async function rewriteThroughStream(text) {
  const handler = makeStreamHandler(() => true);
  const src = (async function* () {
    yield { type: "text-delta", index: 0, text };
    yield { type: "block-end", index: 0, block: { type: "text", text } };
  })();
  const chunks = [];
  for await (const c of handler({ tools: [{ name: "kb_search" }] }, () => src)) chunks.push(c);
  return chunks.filter((c) => c.type === "text-delta").map((c) => c.text).join("");
}

beforeEach(() => { downFetch(); });

// ── registration ─────────────────────────────────────────────────────────────

test("apply registers the charter, the pre-step hook and the stream hook", () => {
  // SOCRATIC_HARD_REWRITE=0 (a documented runtime configuration) intentionally
  // drops the stream hook; isolate it so the registration contract holds.
  const saved = process.env.SOCRATIC_HARD_REWRITE;
  delete process.env.SOCRATIC_HARD_REWRITE;
  try {
    const listeners = [];
    const sections = [];
    const ctx = {
      on(event) { listeners.push(event); },
      systemPrompt: { section(section) { sections.push(section); } },
      tools: { register() { throw new Error("persona must not register tools"); } },
    };
    apply(ctx, { baseUrl: "http://127.0.0.1:8765" });
    assert.deepEqual(listeners.sort(), ["agent/pre-step", "llm/stream"]);
    assert.equal(sections.length, 1);
    assert.equal(sections[0].name, "socratic:charter");
    assert.equal(sections[0].order, 120);
    assert.equal(sections[0].text, charterText());
  } finally {
    if (saved === undefined) delete process.env.SOCRATIC_HARD_REWRITE;
    else process.env.SOCRATIC_HARD_REWRITE = saved;
  }
});

// ── charter ──────────────────────────────────────────────────────────────────

test("the charter keeps sixteen rules and the locator requirement", () => {
  const lines = charterText().split("\n");
  assert.equal(lines.length, 20, "intro + 规则： + 16 rules + 2 stage lines");
  for (let i = 1; i <= 16; i += 1) {
    assert.ok(lines.some((l) => l.startsWith(i + ") ")), "missing rule " + i);
  }
  const rule = (n) => lines.find((l) => l.startsWith(n + ") "));
  assert.equal(rule(11),
    "11) 问题与 rubric 同粒度：只问一件事就只给一个评分点，rubric 分点用「；」不要用「/」；单个评分点内部不要用逗号（`,` 和 `，` 都会被当成分隔符），需要补充就用顿号、括号或换句式；socratic_step 返回 warnings 时必须先按提示改好 rubric/expected 并重发 asked（WAIT 阶段也接受 asked），再继续问——不要先去读 sidecar 源码，更不要直接改 state.db 或用 pwsh 绕过工具。单 token 题用 asked 的 expected（`A|B` 表示任一可接受，给 2–4 个常见同义表述或语序变体）；answer 不接受临时改 rubric。");
  assert.equal(rule(12),
    "12) 教学工具返回 404 时（会话可能被续接/重启）：上下文里有旧的教学 session_id 就带上它重试 socratic_state/socratic_step；否则重建会话，并先回应学生最后一条（他若已作答，先回应对错），不要静默改问别的。");
  assert.equal(rule(13),
    "13) 迁移题（TRANSFER 阶段）也要先用 asked 记录问题与 rubric，再等回答。");
  assert.equal(rule(14),
    "14) 生词先释义：讲解新文本时按课程块的顺序先过词义——当前这一小块里每个首次出现的实词先给「词形 → 词元 + 中文义（词性/简注）」，再讲性数格/句法；只报性数格/句法而不给词义视为讲解不完整。分块推进：词义表是备查资料，不是讲稿，不要把整张词义表或整段讲解一次倒完；每次只处理 1–2 行（或 3–6 个生词），先给这一小块的词义，再讲语法/worked example，请学生回讲这一小块，过了再进下一块。课内词表/词义表已有的先用；其余用 lexicon_lookup 查词形（可带长音符、变格形、-que/-ve/-ne 结尾），gloss 仅为参见条目时看 cross_ref 或再查其 headword；查不到就说「词条未收」，再给书注或上下文义，不得编造释义。");
  assert.equal(rule(15),
    "15) 词义与词形断言当场核对：学生只答对结构但词义说错（如把 tenuēre 说成“建立”）必须当场纠正，迁移题也一样；讲解词义不要用“因……而……”这类占位式释义充当最终义；自己讲性数格/一致关系前先对照课内资料或 lexicon_lookup，并与自己前面已确认的结论保持一致。");
  assert.equal(rule(16),
    "16) 工具边界：只用教学工具（socratic_*、kb_*、lexicon_lookup、cards_due/card_review、curriculum_* 等）及其说明/契约文档工作；不得用 read/grep/glob/pwsh 查 sidecar 或插件源码，不得直接改 state.db，也不得用 pwsh/HTTP 绕过工具。复习用 cards_due 取到期卡、card_review 评分（again/hard/good/easy）；遇到 warnings 或工具报错先按提示重试，或如实告诉学生。");
  const all = charterText();
  for (const needle of ["L4", "kb_search", "answer_key", "locator", "socratic_init", "LEARN",
    "REVIEW", "warnings", "TRANSFER", "404", "lexicon_lookup", "cross_ref", "生词先释义",
    "cards_due", "card_review", "state.db", "read/grep"]) {
    assert.ok(all.includes(needle), "charter lost " + needle);
  }
  const review = lines.find((l) => l.startsWith("阶段：REVIEW"));
  assert.ok(review.includes("cards_due") && review.includes("card_review"), review);
});

test("charter keeps LEARN small: chunked glosses, single clear question, hint not a task", () => {
  // D10: round 4's first LEARN turn was 7,177 chars — all 66 glosses, all syntax
  // and a worked example in one message; the student replied "这个任务太大，我无从下手".
  const all = charterText();
  const rule = (n) => all.split("\n").find((l) => l.startsWith(n + ") "));
  for (const needle of ["分块推进", "1–2 行", "3–6 个生词", "不要把整张词义表",
    "回讲这一小块", "备查资料"]) {
    assert.ok(all.includes(needle), "charter lost LEARN pacing: " + needle);
  }
  assert.match(rule(14), /当前这一小块/);
  assert.match(rule(2), /这是提示，不用回答/);
  assert.match(rule(2), /唯一的提问放句末/);
  // D10: three scope warnings came from commas inside a single rubric point.
  assert.match(rule(11), /单个评分点内部不要用逗号/);
  assert.match(rule(11), /会被当成分隔符/);
});

// ── stream switch ────────────────────────────────────────────────────────────

test("stream switch defaults to buffered rewriting", () => {
  assert.equal(streamMode({}), "buffer");
  assert.equal(rewrites({}), true);
});

test("stream switch opts into passthrough", () => {
  assert.equal(streamMode({ SOCRATIC_STREAM: "stream" }), "stream");
  assert.equal(rewrites({ SOCRATIC_STREAM: "stream" }), false);
});

test("unknown stream values fall back to buffer", () => {
  assert.equal(streamMode({ SOCRATIC_STREAM: "whatever" }), "buffer");
  assert.equal(streamMode({ SOCRATIC_STREAM: "STREAM" }), "stream");
});

// ── stream rewriting ─────────────────────────────────────────────────────────

test("the stream handler forwards streams with no teaching tool", () => {
  const handler = makeStreamHandler(() => true);
  const sentinel = { untouched: true };
  assert.equal(handler({ tools: [{ name: "read" }] }, () => sentinel), sentinel);
  assert.equal(handler({}, () => sentinel), sentinel);
});

test("the stream handler softens an uncited factual sentence", async () => {
  const handler = makeStreamHandler(() => true);
  const sentence = "牛顿第二定律表明力等于质量乘以加速度。";
  const src = (async function* () {
    yield { type: "text-delta", index: 0, text: sentence };
    yield { type: "block-end", index: 0, block: { type: "text", text: sentence } };
  })();
  const chunks = [];
  for await (const c of handler({ tools: [{ name: "kb_search" }] }, () => src)) {
    chunks.push(c);
  }
  const joined = chunks.filter((c) => c.type === "text-delta").map((c) => c.text).join("");
  assert.ok(!joined.includes("等于质量"), joined);
  assert.ok(joined.includes("尚未核验"), joined);
});

test("the stream handler leaves a cited sentence alone", async () => {
  const handler = makeStreamHandler(() => true);
  const sentence = "极限的定义见 p.12。";
  const src = (async function* () {
    yield { type: "text-delta", index: 0, text: sentence };
  })();
  const chunks = [];
  for await (const c of handler({ tools: [{ name: "kb_search" }] }, () => src)) {
    chunks.push(c);
  }
  assert.equal(chunks[0].text, sentence);
});

test("the stream handler passes through when rewriting is off", async () => {
  const handler = makeStreamHandler(() => false);
  const src = (async function* () { yield { type: "text-delta", index: 0, text: "无引用断言。" }; })();
  const chunks = [];
  for await (const c of handler({ tools: [{ name: "kb_search" }] }, () => src)) {
    chunks.push(c);
  }
  assert.equal(chunks[0].text, "无引用断言。");
});

test("a locator anywhere in the message leaves the whole explanation alone", async () => {
  const text = "amō、amās、amat 的词尾分别是 -ō、-ās、-at，见 p.18。"
    + "其中 -ō 称为第一人称单数词尾，-ās 称为第二人称单数词尾。";
  const joined = await rewriteThroughStream(text);
  assert.equal(joined, text);
  assert.ok(joined.includes("称为"), "factual sentence was swallowed: " + joined);
  assert.ok(!joined.includes("尚未核验"), joined);
});

test("consecutive uncited factual sentences collapse into one declaration", async () => {
  const text = "牛顿第二定律表明力等于质量乘以加速度。动能定理表明功等于动能变化量。";
  const joined = await rewriteThroughStream(text);
  assert.equal(joined, "这一点我尚未核验，先不下结论。");
  assert.equal(joined.split("尚未核验").length - 1, 1, "declaration repeated: " + joined);
  assert.ok(!joined.includes("等于质量"), joined);
  assert.ok(!joined.includes("动能变化量"), joined);
});

test("a question between factual sentences breaks the run", async () => {
  const text = "牛顿第二定律表明力等于质量乘以加速度。这句话你同意吗？动能定理表明功等于动能变化量。";
  const joined = await rewriteThroughStream(text);
  assert.equal(joined.split("尚未核验").length - 1, 2, "run was not split: " + joined);
  assert.ok(joined.includes("这句话你同意吗？"), joined);
  assert.ok(!joined.includes("等于质量"), joined);
  assert.ok(!joined.includes("动能变化量"), joined);
});

test("a neutral verb like 表示 alone no longer triggers softening", async () => {
  const text = "amō 词尾的 -ō 表示第一人称单数。";
  assert.equal(await rewriteThroughStream(text), text);
});

// ── pre-step summary ─────────────────────────────────────────────────────────

test("the pre-step handler falls back to a local summary when the sidecar is down", async () => {
  downFetch();
  const handler = makePreStepHandler({ baseUrl: "http://127.0.0.1:8765" });
  const res = await handler({ agent: { session: { id: "s-1" } } },
    async () => ({ kind: "enter", messages: [{ role: "assistant", content: [] }] }));
  assert.equal(res.messages.length, 2);
  const injected = res.messages[0];
  assert.equal(injected.source.kind, "runtime-context");
  assert.equal(injected.content[0].text, DEFAULT_SUMMARY);
});

test("the pre-step handler uses the sidecar summary when it answers", async () => {
  upFetch({ "/v1/state/s-2": { summary: "【状态摘要】阶段=DIAGNOSE；" } });
  const handler = makePreStepHandler({ baseUrl: "http://127.0.0.1:8765" });
  const res = await handler({ agent: { session: { id: "s-2" } } },
    async () => ({ kind: "enter", messages: [] }));
  assert.equal(res.messages[0].content[0].text, "【状态摘要】阶段=DIAGNOSE；");
});

test("the pre-step handler reports a missing teaching state on 404", async () => {
  statusFetch(404);
  const handler = makePreStepHandler({ baseUrl: "http://127.0.0.1:8765" });
  const res = await handler({ agent: { session: { id: "s-404" } } },
    async () => ({ kind: "enter", messages: [] }));
  assert.equal(res.messages.length, 1);
  assert.equal(res.messages[0].content[0].text, MISSING_SUMMARY);
});

test("the pre-step handler falls back to the default summary on other HTTP errors", async () => {
  statusFetch(500);
  const handler = makePreStepHandler({ baseUrl: "http://127.0.0.1:8765" });
  const res = await handler({ agent: { session: { id: "s-500" } } },
    async () => ({ kind: "enter", messages: [] }));
  assert.equal(res.messages[0].content[0].text, DEFAULT_SUMMARY);
});

test("the pre-step handler ignores a call without a next function", async () => {
  const handler = makePreStepHandler({});
  assert.equal(await handler({ agent: { session: { id: "s-3" } } }), undefined);
});

test("the pre-step handler returns a new decision and leaves a frozen one alone", async () => {
  downFetch();
  const handler = makePreStepHandler({ baseUrl: "http://127.0.0.1:8765" });
  const messages = Object.freeze([]);
  const decision = Object.freeze({ kind: "enter", messages, startsRequestSeries: true });
  // `agent.id` is the only identity DSH 0.2.2's Agent interface guarantees.
  const out = await handler({ agent: { id: "s-4" } }, async () => decision);
  assert.notEqual(out, decision, "must not reuse the decision object");
  assert.equal(out.kind, "enter");
  assert.equal(out.startsRequestSeries, true, "spread keeps the other fields");
  assert.equal(out.messages.length, 1);
  assert.equal(decision.messages.length, 0, "the input must not be mutated");
});
