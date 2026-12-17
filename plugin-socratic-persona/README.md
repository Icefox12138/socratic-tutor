# dsh-socratic-persona

The teaching layer for the Socratic tutor — split out of `dsh-socratic` so a
development session can install the tools without being turned into a student.

| Installed | Behaviour |
|---|---|
| `dsh-socratic` only | 16 tools + console cards, ordinary assistant |
| `dsh-socratic` + this package | teaching charter, per-step state summary, citation/leak/single-question rewriting |

## What it adds

| Hook | Effect |
|---|---|
| `systemPrompt` section `socratic:charter`, order 120 | 16 rules: no answer before L4, one question per turn (examples/rewrites inside a hint are not tasks — say "这是提示，不用回答"), every factual claim needs a `kb_search` citation with a locator, never reveal `answer_key`, question/rubric same granularity (no commas inside one rubric point), fix `warnings` by re-issuing `asked` before continuing (don't read sidecar source or edit `state.db`), 404 recovery (retry with the old session id or rebuild and answer the student first), TRANSFER questions recorded with `asked`, **new words get their meaning before morphology/syntax** and LEARN is chunked (glossary is a reference, 1–2 lines / 3–6 new words at a time; lesson vocab/glosses first, then `lexicon_lookup` incl. macrons/inflected forms/cross_ref; say "词条未收" instead of inventing), wrong glosses/word-form claims are corrected on the spot, and **tool boundary**: use the teaching tools only — no `read`/`grep`/`pwsh` on sidecar/plugin source, no direct `state.db` edits, no HTTP workarounds; review cards go through `cards_due` / `card_review` |
| `agent/pre-step` | prefixes the sidecar's state summary (`【状态摘要】阶段=…`) so the model never has to remember the state machine; a 404 injects a "no teaching state for this session" hint instead (old session id, or rebuild and answer the student's last message first) |
| `llm/stream` | buffers the reply, then rewrites: when the whole message has no locator, runs of uncited factual sentences collapse into one "尚未核验" note (a locator anywhere covers the whole message; `mark` appends a note instead); answer leaks → withheld; multiple questions → only the first is kept |

All three act at Host level and therefore apply to **every session in the
profile**. That is the reason for the split: there is no per-session switch.

## Install

```powershell
# both bundles, for teaching
dsh plugin --profile tutor add "link:/path/to/socratic-tutor/plugin-socratic"
dsh plugin --profile tutor add "link:/path/to/socratic-tutor/plugin-socratic-persona"
```

`SOCRATIC_HARD_REWRITE=0` disables the stream hook only (the charter and the
summary still apply). `SOCRATIC_STREAM=stream` keeps the hook but forwards deltas
untouched — it costs the interception, so use it for demos only.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `SOCRATIC_SIDECAR_URL` | `http://127.0.0.1:8765` | where the state summary comes from |
| `SOCRATIC_TOKEN` | empty | sent as `X-Sidecar-Token` when set |
| `SOCRATIC_STREAM` | `buffer` | `buffer` rewrites, `stream` passes deltas through |
| `SOCRATIC_HARD_REWRITE` | (on) | `0` removes the `llm/stream` hook entirely |
| `SOCRATIC_CITATION_MODE` | `soften` | `soften` / `mark` / `off` |
| `SOCRATIC_LEAK_MODE` | `soften` | `soften` / `mark` / `off` (L4+ always passes) |
| `SOCRATIC_DEBUG` | off | `1` writes `persona.log` next to this package |

The sidecar is optional: with it down (or on a non-404 error) the summary falls
back to `【状态摘要】阶段=ALIGN…`; a 404 (fresh session or a changed DSH session
id) injects the missing-state hint instead, and everything else still works.

## Tests

```powershell
node --test --test-isolation=none test/persona.test.mjs
```

20 tests, no sidecar and no live session needed: charter wording (16 rules), the
chunked-LEARN / hint-is-not-a-task / no-comma-in-rubric wording (D10), the
stream switch, rewriting of uncited / cited / non-teaching streams (including
whole-message citation scope and collapsing consecutive claims), and the
pre-step summary with the sidecar up, returning 404, erroring, down, or with no
`next()` call.
