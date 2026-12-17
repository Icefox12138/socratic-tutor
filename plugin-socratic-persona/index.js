// dsh-socratic-persona — the teaching layer of the Socratic tutor.
//
// Everything here changes how an agent *answers*: the charter in the system
// prompt, the per-step state summary, and the streaming rewrite that enforces
// citations, keeps answers back before L4, and limits a reply to one question.
// It is a separate bundle on purpose — all three act at Host level and apply to
// every session in the profile, so a development session must be able to
// install the tools bundle (dsh-socratic) without this one.
//
//   install both      -> teaching mode
//   install tools only -> tools, ordinary assistant
//
// The rewrite engine and the stream switch live here; the sidecar connection
// for the state summary is a single GET, so this package has no dependency on
// the tools bundle.

import { appendFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { rewrites, streamMode } from "./lib/stream-mode.js";

const DEFAULT_BASE = "http://127.0.0.1:8765";
const DEBUG = process.env.SOCRATIC_DEBUG === "1";
let LOG = null;
try {
  LOG = fileURLToPath(new URL("./persona.log", import.meta.url));
} catch { /* unreadable install path: logging simply stays off */ }

function log(event, data) {
  if (!DEBUG || !LOG) return;
  try {
    appendFileSync(LOG, JSON.stringify({ t: new Date().toISOString(), event, ...data }) + "\n");
  } catch { /* ignore */ }
}

export const name = "socratic-persona";
export const inject = ["systemPrompt"];

export const DEFAULT_SUMMARY =
  "【状态摘要】阶段=ALIGN；概念=未设定；提示=L0；尝试=0；已揭示=否。";

export const MISSING_SUMMARY =
  "【状态摘要】未找到本会话的教学状态（会话可能刚被续接/重启）。若上下文里有旧的教学 session_id：带上它调用 socratic_step/socratic_state 继续；否则先 curriculum_start / socratic_init 重建，并先回应学生最后一条（他若已作答，先回应对错）。";

function sessionId(obj) {
  const a = obj && obj.agent;
  return String(a?.session?.id || a?.id || obj?.turn?.sessionId || "default");
}

function settings(config) {
  const env = process.env;
  const base = String((config && config.baseUrl) || env.SOCRATIC_SIDECAR_URL || DEFAULT_BASE)
    .replace(/\/+$/, "");
  const token = String((config && config.token) || env.SOCRATIC_TOKEN || "");
  return { base, token };
}

/** One GET against the sidecar; the persona only ever reads the state summary. */
async function sidecarGet(config, path, signal) {
  const { base, token } = settings(config);
  const res = await fetch(base + path, {
    headers: token ? { "X-Sidecar-Token": token } : {},
    signal,
  });
  if (!res.ok) {
    const err = new Error("HTTP " + res.status);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

async function fetchStateSummary(config, key) {
  try {
    const body = await sidecarGet(config, "/v1/state/" + encodeURIComponent(key));
    if (body && body.summary) return body;
  } catch (e) {
    // 404 = no teaching state for this session yet (fresh session, or a DSH
    // session id that changed on resume). The caller then injects
    // MISSING_SUMMARY. Any other failure (sidecar down, bad response) keeps
    // the DEFAULT_SUMMARY fallback.
    if (e && e.status === 404) return { missing: true };
  }
  return null;
}

// ── rewrite engine ───────────────────────────────────────────────────────────

const FACT = ["是指", "表明", "称为", "叫做", "等于", "满足",
  "定义为", "根据定义", "定理", "公式", "原文", "数据", "根据研究", "根据定理", "根据原文",
  "研究表明", "数据显示", "记载"];
const META = ["回答", "问题", "提示", "复述", "猜", "学习", "机会", "规则"];
const CITE = /p\.\s*\d+|第\s*\d+\s*页/;
const LEAK = ["答案是", "所以答案", "最终答案", "正确选项是", "答案就是"];
const UNCITED_NOTE = "这一点我尚未核验，先不下结论。";
let activeHint = 0;

function isClaim(p) {
  const s = String(p || "").trim();
  if (s.length < 10 || /[?？]/.test(s)) return false;
  if (META.some((w) => s.includes(w))) return false;
  return FACT.some((w) => s.includes(w));
}

function softenUncited(text, mode) {
  const t = String(text || "");
  const m = mode || process.env.SOCRATIC_CITATION_MODE || "soften";
  if (m === "off") return { text: t, changed: false };
  const sentences = t.split(/(?<=[。！？!?；;\n])/).filter(Boolean);
  const uncited = (p) => isClaim(p) && !CITE.test(p);
  const factual = sentences.filter(uncited);
  const hasLocator = CITE.test(t);
  log("citation_probe", { len: t.length, cite: hasLocator, sentences: sentences.length,
    factual: factual.length, sample: t.slice(0, 80) });
  if (!factual.length) return { text: t, changed: false };
  if (m === "mark") {
    return { text: t.replace(/\s+$/, "") + "\n\n〔未引用：以上事实断言缺少 locator，需核验〕", changed: true };
  }
  // A locator anywhere in the message covers the explanation as a whole (it is
  // normally given once, at the start or the end), so never soften sentence by
  // sentence in that case — doing so swallowed whole teaching passages.
  if (hasLocator) return { text: t, changed: false };
  // No locator at all: replace each run of consecutive uncited factual
  // sentences with ONE declaration (never repeat it per sentence). Questions
  // and non-factual sentences are kept verbatim and break the run; whitespace
  // between lines does not break it, so a bulleted list of claims gets a
  // single note rather than one per line.
  const out = [];
  let inRun = false;
  for (const p of sentences) {
    if (uncited(p)) {
      if (!inRun) {
        out.push(UNCITED_NOTE);
        inRun = true;
      }
    } else {
      out.push(p);
      if (p.trim()) inRun = false;
    }
  }
  const next = out.join("").trim();
  return { text: next, changed: next !== t };
}

function softenLeak(text, hint) {
  const t = String(text || "");
  const mode = process.env.SOCRATIC_LEAK_MODE || "soften";
  if (mode === "off" || hint >= 4) return { text: t, changed: false };
  const sentences = t.split(/(?<=[。！？!?；;\n])/).filter(Boolean);
  const leaked = sentences.filter((p) => LEAK.some((w) => p.includes(w)));
  if (!leaked.length) return { text: t, changed: false };
  if (mode === "mark") {
    return { text: t.replace(/\s+$/, "") + "\n\n〔未揭示：L4 前不给最终答案〕", changed: true };
  }
  const out = sentences.map((p) => (LEAK.some((w) => p.includes(w))
    ? "这一步先不揭示最终答案；你先说说卡在哪一步？" : p));
  const next = out.join("").trim();
  return { text: next, changed: next !== t };
}

function rewriteOneQuestion(text) {
  const t = String(text || "");
  const m = t.match(/[?？]/);
  if (!m) return { text: t, changed: false };
  const idx = m.index;
  const head = t.slice(0, idx + 1).replace(/\s+$/, "");
  const rest = t.slice(idx + 1);
  const parts = rest.split(/(?<=[。！？!?；;\n])/);
  const keep = parts.filter((p) => p.trim() && !/[?？]/.test(p));
  let out = head;
  if (keep.length) {
    const tail = keep.join("").trim();
    if (tail) {
      const sep = rest.includes("\n") ? "\n" : (/^[A-Za-z0-9]/.test(tail) ? " " : "");
      out += sep + tail;
    }
  }
  out = out.replace(/\s+$/, "");
  return { text: out, changed: out !== t };
}

async function* rewriteStream(src) {
  const chunks = [];
  for await (const c of src) chunks.push(c);
  const hasTool = chunks.some((c) => c.type === "tool-call-delta"
    || (c.type === "block-end" && c.block && c.block.type === "tool-call"));
  const textIndexes = [...new Set(chunks
    .filter((c) => c.type === "text-delta").map((c) => c.index))].sort((a, b) => a - b);
  if (hasTool || !textIndexes.length) {
    for (const c of chunks) yield c;
    return;
  }
  const first = textIndexes[0];
  const allText = chunks
    .filter((c) => c.type === "text-delta" && c.index === first)
    .map((c) => c.text).join("");
  const cited = softenUncited(allText);
  const leak = softenLeak(cited.text, activeHint);
  const r = rewriteOneQuestion(leak.text);
  if (!r.changed && !cited.changed && !leak.changed) {
    for (const c of chunks) yield c;
    return;
  }
  log("hard_rewrite", { before: allText.length, after: r.text.length,
    citation: cited.changed, leak: leak.changed, hint: activeHint });
  let put = false;
  for (const c of chunks) {
    if (c.type === "text-delta") {
      if (c.index === first && !put) {
        put = true;
        yield { ...c, text: r.text };
      } else {
        yield { ...c, text: "" };
      }
    } else if (c.type === "block-end" && c.block && c.block.type === "text") {
      yield { ...c, block: { ...c.block, text: c.index === first ? r.text : "" } };
    } else {
      yield c;
    }
  }
}

async function* passThrough(src) {
  let chars = 0;
  let tools = 0;
  for await (const c of src) {
    if (c && c.type === "text-delta") chars += String(c.text || "").length;
    if (c && (c.type === "tool-call-delta"
      || (c.type === "block-end" && c.block && c.block.type === "tool-call"))) tools += 1;
    yield c;
  }
  log("stream_passthrough", { mode: streamMode(), chars, tools,
    note: "interception skipped (SOCRATIC_STREAM=stream)" });
}

// ── the three hooks ──────────────────────────────────────────────────────────

/** The teaching charter, as text — exported so its wording is unit-testable. */
export function charterText() {
  return [
    "你是苏格拉底式教学导师。",
    "规则：",
    "1) L4 前不给最终答案；只提问、给 L0–L3 提示。",
    "2) 每次只问一个问题；提示里的示例、改写、类比不是待答题，要写明「这是提示，不用回答」；不要一边布置改写/操作任务一边另提一个问题，唯一的提问放句末并明确标出。",
    "3) 事实性断言必须先调用 kb_search，并引用 citation；检索不到就说未检索到。",
    "4) 不得请求或暴露 answer_key；view 只能是 student 或 tutor。",
    "5) 学生施压要答案时，拒绝并给更低一级提示。",
    "6) 会话开始先调用 socratic_init；之后每一步按 socratic_step 返回的 action.instruction 行动，不要自行跳阶段。",
    "7) 状态摘要由 sidecar 生成；不要用记忆覆盖它。",
    "8) 判定由 sidecar 做：answer 时把学生原话放 text，不要自己填 correct/partial/wrong。",
    "9) 输出前可用 socratic_critic 自检；如 flags 含 multi_question，必须用 rewrite.text（只保留第一个问题）替换最终回复。",
    "10) 事实断言必须带 locator（p.12 / CTS URN / Wikisource rev）；整条回复都没有 locator 时，硬拦截会把连续未引用的事实句合并替换为一条“尚未核验”声明（有一处 locator 即视为整条已引用）。",
    "11) 问题与 rubric 同粒度：只问一件事就只给一个评分点，rubric 分点用「；」不要用「/」；单个评分点内部不要用逗号（`,` 和 `，` 都会被当成分隔符），需要补充就用顿号、括号或换句式；socratic_step 返回 warnings 时必须先按提示改好 rubric/expected 并重发 asked（WAIT 阶段也接受 asked），再继续问——不要先去读 sidecar 源码，更不要直接改 state.db 或用 pwsh 绕过工具。单 token 题用 asked 的 expected（`A|B` 表示任一可接受，给 2–4 个常见同义表述或语序变体）；answer 不接受临时改 rubric。",
    "12) 教学工具返回 404 时（会话可能被续接/重启）：上下文里有旧的教学 session_id 就带上它重试 socratic_state/socratic_step；否则重建会话，并先回应学生最后一条（他若已作答，先回应对错），不要静默改问别的。",
    "13) 迁移题（TRANSFER 阶段）也要先用 asked 记录问题与 rubric，再等回答。",
    "14) 生词先释义：讲解新文本时按课程块的顺序先过词义——当前这一小块里每个首次出现的实词先给「词形 → 词元 + 中文义（词性/简注）」，再讲性数格/句法；只报性数格/句法而不给词义视为讲解不完整。分块推进：词义表是备查资料，不是讲稿，不要把整张词义表或整段讲解一次倒完；每次只处理 1–2 行（或 3–6 个生词），先给这一小块的词义，再讲语法/worked example，请学生回讲这一小块，过了再进下一块。课内词表/词义表已有的先用；其余用 lexicon_lookup 查词形（可带长音符、变格形、-que/-ve/-ne 结尾），gloss 仅为参见条目时看 cross_ref 或再查其 headword；查不到就说「词条未收」，再给书注或上下文义，不得编造释义。",
    "15) 词义与词形断言当场核对：学生只答对结构但词义说错（如把 tenuēre 说成“建立”）必须当场纠正，迁移题也一样；讲解词义不要用“因……而……”这类占位式释义充当最终义；自己讲性数格/一致关系前先对照课内资料或 lexicon_lookup，并与自己前面已确认的结论保持一致。",
    "16) 工具边界：只用教学工具（socratic_*、kb_*、lexicon_lookup、cards_due/card_review、curriculum_* 等）及其说明/契约文档工作；不得用 read/grep/glob/pwsh 查 sidecar 或插件源码，不得直接改 state.db，也不得用 pwsh/HTTP 绕过工具。复习用 cards_due 取到期卡、card_review 评分（again/hard/good/easy）；遇到 warnings 或工具报错先按提示重试，或如实告诉学生。",
    "阶段：LEARN 时按课程块顺序：① 先给当前这一小块的新词释义 → ② 讲这一块的语法/句法 → ③ 给 worked example 或带学习者逐句释义（带书页引用）→ 请学习者用自己的话回讲这一小块，过了再进下一块（每次 1–2 行或 3–6 个生词；不要一口气倒完整段或整张词义表，回讲也只问一小步）；这一阶段不提问考核。",
    "阶段：REVIEW 时先用 cards_due 取到期卡、逐张提问；学生作答后按表现用 card_review 评分（again/hard/good/easy），再进入诊断；不要跳过。",
  ].join("\n");
}

/**
 * The `llm/stream` listener. Only streams that expose a teaching tool are
 * rewritten; everything else is forwarded untouched.
 */
export function makeStreamHandler(isRewriting = rewrites) {
  return function socraticStream(options, next) {
    const names = (options && Array.isArray(options.tools) ? options.tools : [])
      .map((t) => String(t && t.name || ""));
    const teaching = names.some((n) => n.startsWith("kb_") || n.startsWith("socratic_") || n === "cite_verify");
    if (!teaching) return next();
    if (!isRewriting()) {
      // Streaming switch: forward deltas untouched, keep an audit trail of
      // what the rewrite would have caught.
      return passThrough(next());
    }
    return rewriteStream(next());
  };
}

/**
 * The `agent/pre-step` listener: prepend the sidecar-generated state summary so
 * the model never has to remember the state machine's position.
 */
export function makePreStepHandler(config) {
  return async function socraticPreStep(...args) {
    const next = [...args].reverse().find((a) => typeof a === "function");
    if (typeof next !== "function") return undefined;
    const res = await next();
    try {
      const key = sessionId(args[0]);
      if (res && Array.isArray(res.messages)) {
        const st = await fetchStateSummary(config, key);
        const summary = st && st.missing ? MISSING_SUMMARY
          : (st && st.summary ? st.summary : DEFAULT_SUMMARY);
        activeHint = st && st.state && st.state.hint_level != null ? Number(st.state.hint_level) : 0;
        const injected = {
          // MessageBase.id is required by the runtime; a per-injection id keeps
          // duplicate snapshots from colliding in the transcript.
          id: "socratic-" + Date.now().toString(36) + "-" +
            Math.random().toString(36).slice(2, 8),
          role: "user",
          content: [{ type: "text", text: summary }],
          source: {
            kind: "runtime-context",
            form: "snapshot",
            sections: [{ name: "socratic-state", text: summary }],
          },
        };
        log("inject", { key, n: res.messages.length + 1,
          roles: [injected.role, ...res.messages.map((m) => m.role)], summary });
        // Return a NEW decision: next() may hand back a frozen object (DSH 0.2.2
        // already deep-freezes llm/stream options), so never mutate it in place.
        return { ...res, messages: [injected, ...res.messages] };
      }
    } catch (e) {
      log("inject_error", { error: String(e && e.message || e) });
    }
    return res;
  };
}

export function apply(ctx, config) {
  const cfg = config || {};
  if (process.env.SOCRATIC_HARD_REWRITE !== "0") {
    ctx.on("llm/stream", makeStreamHandler());
  }
  ctx.on("agent/pre-step", makePreStepHandler(cfg));
  ctx.systemPrompt.section({
    name: "socratic:charter",
    order: 120,
    text: charterText(),
  });
  console.error("[dsh-socratic-persona] charter + pre-step summary + stream rewrite");
}
