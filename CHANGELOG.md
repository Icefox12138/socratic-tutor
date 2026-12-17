# Changelog

Five independently versioned packages live in this repository (sidecar, classics-index,
socratic-mcp, dsh-socratic, dsh-socratic-persona, dsh-socratic-curriculum); calcbox and
ragpages live in their own repositories. Sections are per package; dates are release
dates, not commit dates.

## Repository

### 2026-12-17
- **Dogfood round 4 (D10; `review/D10-DOGFOOD-ROUND4.md`).** First run under
  the tutor-only `socratic` preset (DSH 0.3.0-rc.3, session
  `session-e51954f7…`, 32 turns / 107 tool calls). No `read`/`grep`/`pwsh`, no
  source or `state.db` access; `cards_due`/`card_review`, `lexicon_lookup`,
  `socratic_critic` and warned-`asked` recovery all worked. Issues fixed here:
  host Computer Use's `cua_run_code` was still offered (preset 0.1.1); the
  first LEARN message was 7,177 chars — the full 66-entry glossary + all syntax
  + a worked example — and the student replied "这个任务太大，我无从下手"
  (persona 0.1.4 / curriculum 0.1.5); a rewrite hint read as a question
  (persona rule 2); three rubric scope warnings came from commas inside one
  rubric point (persona rule 11 + sidecar 0.3.7 warning text).
- The same session was seeded/continued at 18:42:34 (`isSeeded: true`; new DSH
  id `session-e51954f7…`, teaching state old id `session-ce511f3f…`): the
  persona pre-step reported state missing and the curriculum block stopped
  injecting; the tutor passed the old `session_id` explicitly to
  `socratic_state`/`socratic_step(stop)` and finished the round (P0-4 recovery
  verified). The course-block gap after a seed stays as a follow-up.
- `scripts/dogfood.ps1` now requires `ui-cua`/`cua-runtime` disabled in both
  local-link and `-Registry` mode (the 0.1.1 pin landed in `bfca6b2`).
- **Released 2026-12-17**: PyPI `socratic-sidecar` **0.3.7**; npm
  `dsh-socratic-persona` **0.1.4**, `dsh-socratic-curriculum` **0.1.5**,
  `dsh-socratic-preset` **0.1.1** (OIDC + provenance; registry versions and
  attestations verified; PyPI install smoke `socratic-sidecar 0.3.7`). Tags
  `sidecar-v0.3.7`, `dsh-socratic-persona-v0.1.4`,
  `dsh-socratic-curriculum-v0.1.5`, `dsh-socratic-preset-v0.1.1` point at
  release-prep commit `bfca6b2`. The tag pushes did not create Actions runs
  again; published through the documented `workflow_dispatch` recovery path
  (runs 50037212115 / 50037220968 / 50037234985 / 50037250482 all success).
  `market/index.json` lists the new versions and `-Registry` pins them.

### 2026-12-15
- `scripts/dogfood.ps1 -Action setup` now installs the local
  `dsh-socratic-preset` bundle alongside the three socratic bundles and verifies
  the composed tree (`preset-socratic`, `default: socratic`, coding presets and
  non-teaching host tool rows disabled); `-Registry` still installs only the
  published bundles. `scripts/publish_lint.py` now also lints
  `plugin-socratic-curriculum` and `plugin-socratic-preset`; the CI plugin job
  runs `test/preset.test.mjs`.
- `scripts/dogfood.ps1 -Registry` pins the currently released bundles again
  (`dsh-socratic@0.5.5`, `dsh-socratic-persona@0.1.2`,
  `dsh-socratic-curriculum@0.1.3`) — it still pointed at 0.5.3 / 0.1.2 / 0.1.2.

### 2026-11-11
- Compute moved to the standalone **calcbox** package (MIT). `sidecar/app/compute.py`
  is now a thin adapter; `compute_worker.py` and `sandbox_policy.py` are gone.
- `config.open_db()` opens an index that lives on read-only media: normal connection,
  then `?mode=ro`, then `?mode=ro&immutable=1`. Fixes /health, /v1/grep and search on
  a database the process cannot write to.
- /health no longer 500s when the schema probe cannot open the index.

### 2026-11-06 → 2026-11-17 (shipped; kept for history)
- `sidecar/` renders pages with **pypdfium2** instead of PyMuPDF. The whole
  repository is MIT again: no AGPL dependency remains. (Shipped in sidecar 0.3.0.)
- Release prep for 2026-11-06: sidecar 0.2.1, socratic-mcp 0.2.0,
  dsh-socratic 0.3.1; Dockerfile + compose for the sidecar.

## sidecar

### 0.3.7 — 2026-12-17
- **The rubric scope warning names its separators (D10).** Round 4 produced
  three "1 个要求 / 2 个评分点" warnings, all from a comma inside a single rubric
  point (`fertur 加完成不定式表传闻，即…`, `关系从句表目的（相对目的从句），故…`).
  The warning now lists the separator set (`, ， ; ； |`) and says not to use a
  comma inside one point (use 顿号/括号/换句式). The WAIT re-ask path itself
  worked: three warnings, three in-place `asked` corrections, no attempt
  consumed, no source/`state.db` access. 1 new test. 476 tests.

### 0.3.6 — 2026-12-15
- **`/v1/verify` works on a v1 (scanned-PDF) index when addressed by
  `document_id`.** The v2 document path queried `locator_json`, which a v1
  `chunks` table does not have, so `cite_verify` answered 503
  (`no such column: locator_json`) for a library book (dogfood round 2, D8
  P0-1). On a v1 database the id is now read as its `source:book` pair: with
  `page` that page is checked, without one the whole book is. 9 new tests.
- **Verification and `grep` fold diacritics.** `Arma virumque cano` now
  verifies against a stored `canō` (it used to require the macron; D8 P0-2);
  Greek breathings fold too. `grep` maps `match.start/end` back to the original
  text (so the snippet shows `fātō`) and falls back to a folded scan of the
  filtered rows when the raw-character SQL prefilter finds nothing. A query
  that already matches raw text does not scan folded variants — a documented
  limitation that a mixed macronised/unmacronised library can hit. 4 new tests.
- **The grading key is fixed when the question is asked (D8 P1-6).**
  `answer` events no longer accept a `rubric` / `expected` override: the
  evaluator uses the state's values, and a differing override comes back as a
  `warnings` entry instead of silently loosening the key after the learner
  answered (a tutor did exactly that in the dogfood round). `asked` is now
  allowed in `TRANSFER`, so the transfer question can be recorded through
  `asked` rather than smuggled in on the answer event; the transfer action says
  so.
- **`expected` accepts `A|B` alternatives (D8 P1-5).** One correct answer can be
  a form or the term for it (`词尾|-ō`); any alternative matches after folding,
  before falling back to the rubric.
- **The word lookup resolves inflected and macronised forms (D9 P0-2).**
  `/v1/lexicon` used to be an exact-headword table: `nūmine`, `laesō`, `impulerit`,
  `tenuēre`, `Mūsa`, `Troiae`, `virumque`, `Iūnō` answered `not_found` (or matched
  the wrong entry: `Mūsa`→`mus`, `colōnī`→`colo`, `deum`→`de`) and a default
  install had no Latin lemmatiser. The lookup now tries, in order: raw exact
  headword → folded + lowercase (`lower(headword)`, Latin J/I variants) →
  `simplemma` lemma run on the folded form → `-que`/`-ve`/`-ne` stripped base →
  conservative morphological candidates (`-is`→`+a`, `-o`→`+um`, …). The
  4-character stem from the retrieval channel is no longer used for entries.
  Each entry carries `matched_by`; a gloss that is only a cross-reference
  (`v. 1. quis`, `Part. from laedo`) adds a one-hop `cross_ref: {headword, gloss}`
  (`laesō`→`laesus`→`laedo`, `quid`→`quis`). `simplemma>=2.0` moved from the
  optional `[lemma]` extra to core dependencies (the old extra remains an empty
  alias). `test_lexicon.py`: 25→46 tests (incl. no-simplemma paths, J/I,
  enclitics, candidates, cross-ref, Greek, grammar).
- **A warned `asked` can be corrected in WAIT (D9 P1-1).** The scope warning tells
  the tutor to fix the rubric and re-ask, but `asked` was only allowed in
  ASK/HINT/TRANSFER — the dogfood tutor ended up editing `state_events` in
  `state.db` and calling `/replay` because there was no supported way to
  re-register the question. WAIT now accepts `asked` (replace
  question/rubric/expected; no attempt is consumed and the learner has not
  answered yet); a compliant re-ask clears `scope_warning`. 1 new test
  (`test_state_step.py`: 7).
- **The scope warning survives the step that raised it (D8 P1-7).** `asked`
  stores it on the state (`scope_warning`) and `summary` carries it as
  `注意=…` until a properly scoped `asked` clears it. `asks()` also counts
  interrogatives joined with `、`/`，` ("第几人称、什么数？" is two, not one).
- 469 tests.

### 0.3.5 — 2026-12-14
- **A correct answer is no longer graded wrong for its diacritics.** The rule
  evaluator only lowercased and stripped whitespace, so a learner answering
  `canō` to a rubric written `cano` scored 0/1 hits and was marked wrong (then
  hinted and asked again). `evaluator._norm` now folds NFKC, combining marks
  (macrons, breathings, final sigma) and case via `textutil.fold_diacritics`, so
  `canō`/`cano`, `Ītaliam`/`Italiam`, `θεὰ`/`θεά` and full-width typing all
  match. 6 new tests.
- **Rubric scope is checked.** A rubric is a list of AND-points and the rule
  needs 80% of them, so a question that asks one thing while grading three
  guarantees a false negative. `POST /v1/state/step` with `event=asked` now
  returns `warnings` (and appends to `action.instruction`) when the rubric has
  more points than the question has asks; `curriculum.validate` rejects the same
  mismatch in lesson packs and rejects `/` in a rubric (it is not a separator —
  the whole point was compared as one literal string). 9 new tests.
- **One-token questions can declare `expected`.** The state machine already
  accepted it; lesson packs may now carry `questions[].expected` (string), and
  the evaluator's expected-check runs before the rubric with the same folding.
  `sidecar/app/rubric.py` owns the point/ask counting for both checks.
- **Lesson and review sessions survive a sidecar restart.** `state_store._replay`
  rebuilt every session with `init()` defaults, so a session created with
  `learn=True` replayed `diagnosed` into PLAN and then raised on the recorded
  `learn_done`: every `/v1/state/*` read answered 500 after the process was
  restarted (found by the dogfood round, which resumed such a session). Replay
  now restores the init snapshot's `learn`, `review` (phase) and `lesson`.
  2 tests.
- 426 tests.

### 0.3.4 — 2026-12-14
- **Word cards are readable (schema v2.2)**: a dictionary entry now carries
  `senses[]` — one item per TEI `<sense>`, with the original sense label and its
  nesting level — plus a one-line `gloss`, instead of only the sense chunks joined
  into one string (an L&S `arma` entry was 4.8 KB of abbreviations, examples and
  author references with no structure). New `sense_offset` / `sense_limit` page the
  sense list, `sense_chars` windows each sense body, and `examples=true` adds the
  entry's `<cit>` examples when the database has them. The optional
  `sense_meta(chunk_id, level, gloss)` table supplies the edition's own gloss (the
  words before the first example) and nesting; without it the endpoint still
  answers, with a heuristic gloss marked `gloss_source:"chunk"` and levels guessed
  from the sense labels. `definition` and its character window are unchanged, so
  older clients keep working. **Duplicate entries are collapsed**: the same
  `source` answering a headword whose entry body is byte-identical returns one
  entry and counts the rest in `duplicates_hidden` (real homonyms such as `in`
  the preposition and `in-` the prefix are untouched). 11 new tests (408
  total); contract:
  `docs/SIDECAR-CONTRACT.md` §4d, design notes: `review/D6-LEXICON-CONTRACT.md`.
- Data (rag-build, not packaged): the lexicon database is **rebuilt** from the
  Perseus TEI with the tail bug fixed — M1's `sense_text()` dropped every child
  element's `tail`, so entry text lost its connecting words and punctuation
  (`What is fitted defensive armor` instead of `What is fitted to the body for
  its protection, defensive armor, …`) and the FTS index never held them.
  `e7_parse.py` now writes `sense_meta` (`level` + `gloss`) and the whole text;
  `e7_enrich.py` backfills an existing database in place (aligning chunk ids by
  replaying the old filter, verifying `section` and the legacy text, then
  rewriting `chunks.text` / `chunks_fts`). The Perseus Latin TEI ships the **same
  edition twice** (`lat.ls.perseus-eng1` and `eng2` share 51,564 of 51,596 entry
  keys), so the old build carried the whole Latin dictionary twice; `e7_parse.py`
  now dedupes by entry key and by content (51,579 duplicate entries skipped).
  Rebuilt database: **283,115** dictionary chunks (was 391,382), `ls` entries
  103,241 → 51,662, no identical-text duplicates left, 264,198 senses with a
  nesting level, 277,761 with a gloss, grammar unchanged (Smyth §3048 + A&G
  §640), 345 MB → 248 MB. Previous databases kept as
  `lexicon.db.bak-20261214-v22pre` / `-v22b`.
- **Lesson vocabulary** resolves to the entry's `gloss` line instead of a
  400-character slice of the body (`curriculum._resolve_vocab`).
- **File log**: `--log-file PATH` (or `SOCRATIC_LOG_FILE`) adds one rotating
  handler to the root logger, to `uvicorn` (its `error` child propagates there)
  and to `uvicorn.access`, so a deployment, a dogfood run or a supervisor that
  owns the console still keeps the request log on disk. The console output is
  unchanged.
  Rotation defaults to 5 MiB × 3 (`SOCRATIC_LOG_MAX_BYTES`,
  `SOCRATIC_LOG_BACKUPS`), the level comes from `--log-level` /
  `SOCRATIC_LOG_LEVEL`, and a missing directory is created. Idempotent for the
  same path; a new path switches files. `app/logsetup.py`, 6 tests.

### 0.3.3 — 2026-11-24
- **Two grammars, one §-namespace**: A&G (Latin) and Smyth (Greek) both number
  their sections from §1, so a bare `§N` now returns each document's section as
  its own entry (own citation/URL) and `ag=N` / `smyth=N` / `smythp=N` pin one
  document. Alias headwords that point at the same entry chunk (`§212` and
  `smythp=212`) are de-duplicated by `entry_id`; entries carry `document_id`.
- Data (rag-build, not packaged): Smyth's *Greek Grammar for Colleges* §1–§3048
  ingested from Digital Smyth's TEI (3048 chunks, `smythp=N` anchors as aliases);
  see `eval/ingest_smyth.py`. Combined with A&G's 640/642 sections the grammar
  catalogue is complete.
- 391 tests (new: prefix disambiguation and alias de-duplication).

### 0.3.2 — 2026-11-24
- **Lesson cards**: `/v1/state/init` with `lesson=...` imports the pack's
  `review_cards` into the FSRS queue (`learner.add_cards`, terms de-duplicated so a
  repeated init cannot flood the review queue). The response carries
  `lesson` and `cards: {added, skipped}`. The engine still invents no cards: the
  pack declares them (docs/CURRICULUM-SCHEMA.md) and the engine only imports.
- **`cards` extra**: `pip install "socratic-sidecar[cards]"` pulls FSRS. Without it
  card import degrades to `cards: {error: "fsrs not installed"}` and the /v1/cards
  endpoints keep their 503 behaviour; lesson binding itself still works.
- **Neutral lexicon sourcing**: `lexicon.py` no longer hardcodes `dict-lsj` /
  `grammar-smyth`. An edition name ("lsj") resolves its tier through the policy's
  `doc_kind → cite` rule, and the entry's `source` comes from
  `lexicon_headwords.source_id` → `documents.source_id`; a deployment with its own
  lexicon.db and policy needs no code change.
- 390 tests (new: lesson-card import/dedupe at learner and state-init level, and the
  policy fallback for lexicon tiers). CI installs `fsrs` so the card path is
  exercised instead of skipped.

### 0.3.1 — 2026-11-24
- **M2 — long entries page**: `/v1/lexicon` accepts `entry_offset` / `entry_limit`
  (characters) and returns `definition_offset`, `definition_total`,
  `definition_truncated` and `next_offset`. λόγος is 24 KB / 64 senses; a client no
  longer has to pull the whole entry into one result.
- **M2 — lookup latency**: one cached connection plus a cached schema snapshot per
  lexicon file, and per-column indexed equality lookups. The old
  `lower(headword) OR lower(lemma)` predicate scanned ~220k rows on every call.
  Real lexicon (219,738 entries): hit 56 ms → **0.3 ms**, miss 57 ms → **0.14 ms**;
  `schema.ensure_v2` now also creates `idx_lex_lower_head` / `idx_lex_lower_lemma`
  for the case-insensitive fallback.
- **M3 — grammar data**: A&G *New Latin Grammar* 640/642 sections ingested as
  grammar chunks (§1–§640; §641–§642 are the *Parallel Constructions* appendix
  tables), so `area=grammar&q=§419` answers with the section body and a citation.
  The Alpheios/DCC HTML edition lacks §607–629 and §639–642; those are filled
  section-by-section from the same 1903 text on Perseus. Ingestion lives in
  rag-build (`eval/ingest_ag.py`, `eval/lexicon_indexes.py`) and is idempotent.
- Grammar citation labels use the section title (`§419 ABLATIVE ABSOLUTE`) instead of
  the document title, and no longer double the `§`.

### 0.3.0 — 2026-11-17
- **Schema v2.1**: `documents.kind` (textbook/edition/dictionary/grammar…), the
  `chunks.stream` vocabulary grows to ten values, and a new `lexicon_headwords`
  table holds the exact-match index for dictionaries and grammars. All additive:
  `ensure_v2()` adds the column in place, and `migrate_v1_stream()` gives a v1
  database the inert `stream` column. `scripts/migrate_schema.py` wraps both with
  a timestamped backup and is idempotent.
- **Stream visibility is per document kind** (`citation_policy.streams_for`):
  a dictionary student sees `definition`/`example`, a textbook `formula`/`table`/
  `code`, an edition `commentary`/`apparatus`; `SOCRATIC_STUDENT_STREAMS` still
  overrides the whole table. `search`, `catalog` and the lexical channels all read
  through it, so no reader keeps its own list.
- **`/v1/lexicon`**: form → lemma → entry (dictionary) or `§N` (grammar), from
  `lexicon_headwords`; a missing database answers `no_lexicon` instead of failing.
- **Lexicon entries are read back whole**: v2.1 lexicon databases set
  `chunks.entry_id` on every sense chunk, so a multi-sense entry now returns all
  its senses joined (was: one chunk). Databases without the column keep the old
  single-chunk behaviour.
- **Curriculum framework (schema v1)**: `/v1/curriculum` serves lesson packs from
  `SOCRATIC_CURRICULUM` (a directory of JSON files), resolving vocab against
  `lexicon.db` when present; `scripts/curriculum_check.py` validates a pack
  directory. The engine ships the contract, not the courses (docs/CURRICULUM-SCHEMA.md).
- **LEARN / REVIEW phases** (opt-in on `/v1/state/init`): a preview pass (brief
  instruction + one worked example + self-explanation) between DIAGNOSE and PLAN,
  and a spaced-review opening. Both default off, so existing hosts see the old flow.
  The persona charter gains the two phase hints.
- The builtin policy gains `dict-lsj` / `grammar-smyth` / `grammar-ag`
  (tier A, `catalogue: lexicon`) and two `doc_kind` rules ahead of the catch-all;
  the default rule and `rrf` merge are unchanged.
- 383 tests (was 355).

### 0.2.1 — 2026-11-06
- Removed the Windows AppContainer path; compute worker now always uses the
  audit policy sandbox (network/subprocess denied, temp-only writes).
- Cross-platform: removed hard-coded `D:\` API-key path; portable font fallback;
  SQLite read-only URI via `pathlib`.
- Sidecar Dockerfile/compose kept for Linux.

### 0.2.0 — 2026-11-06
- Public corpora v2: Wikisource / Perseus CTS adapters, locator/stream/license,
  revision/URN citations, BGE-M3 vectors, FTS + BGE + rerank.
- Query translation: offline glossary + optional LLM only for OOV terms;
  Chinese-history domain gate.
- Lexical channels: `/v1/grep`, `/v1/lemma`; grep/lemma fused into v2 RRF.
- v1 retrieval: selective non-Chinese translation and base top-1 anchoring;
  opt-in Greek lemma / commentary / edition alignment experiments.
- Federated search: `scope=all` and `scope=routed` (`v1+v2`).
- Compute backends: SymPy/SciPy/pint/control; optional Wolfram/Lean; killed
  subprocess worker; audit sandbox; credentials + disputed marker.
- 263 sidecar tests.

## classics-index

### 0.1.4 — 2026-11-20
- `__version__` synced with `pyproject.toml` (was 0.1.0 while the manifest said
  0.1.3) and a test now enforces the two agree.
- Removed the duplicated `enrich()` in `core.py`: the first copy shadowed the
  second, and only one of them was reachable.
- README: license is MIT and the package is on PyPI (the old text said the
  license was undecided and "do not publish"); the OCR scripts are in the
  private rag-build project, not in this repo; added a boundary table (pure
  logic in the package, OCR/storage/paths outside it).
- No API change.

### 0.1.3 — 2026-11-04
- README: states that this package is the build-time dependency of the separate
  private ingestion project, and that ingestion code does not live here.

### 0.1.2 — 2026-11-04
- README: the prerequisite is a database that satisfies `docs/RAG-DB-SCHEMA.md`;
  ingestion is not part of this repository.
- The optional `ocr` extra no longer pulls PyMuPDF (AGPL); OCR helpers use
  `paddleocr` + `pillow` only. Keyword list follows.

### 0.1.1 — 2026-11-04
- Metadata only: `Homepage` / `Repository` / `Issues` now point at this repository
  (the package subdirectory), so the PyPI sidebar reaches the source.

### 0.1.0 — 2026-11-04
- First release. `volumes` / `pian` / `hui` / `find` / `at` subcommands.
- Pure standard library: no third-party runtime dependency.
- Bundled synthetic example book (`examples/`) used by the CLI tests.

## socratic-mcp

### 0.2.1 — 2026-11-23
- `__init__.__version__` and `tools.VERSION` now agree with the package version;
  the 0.2.0 wheel on PyPI still answered `initialize` with
  `serverInfo.version = "0.1.0"`.
- No API change.

### 0.2.0 — 2026-11-06
- New `kb_lexical` tool (grep / lemma) for exact quotations and inflected forms.
- `kb_search` accepts `scope=all|routed` for federated v1+v2 routing.
- `kb_search` / `kb_lexical` pass `source/lang/book/document_id/section`.
- 6 tests.

### 0.1.1 — 2026-11-04
- Metadata only: repository URLs added.

### 0.1.0 — 2026-11-04
- First release. MCP server over stdio exposing `kb_search`, `kb_read`,
  `chapter_lookup`, `review_session`, `socratic_state`, `socratic_health`.
- Speaks JSON-RPC 2.0 directly; no MCP SDK dependency.
- A missing sidecar yields `sidecar_unreachable` with `isError: true` instead of
  a dropped connection.

## dsh-socratic

### 0.5.6 — 2026-12-15
- **`cards_due` / `card_review` tools (D9 follow-up).** Round 3 had no DSH tool for
  the FSRS review queue, so the tutor read `main.py` and called `/v1/cards/*` with
  `pwsh`. `cards_due(limit)` now lists due cards (`ok:true`, `count`, `cards`; an
  empty queue stays `ok:true` with a hint) and `card_review(card_id, rating)` rates
  one (`again|hard|good|easy`) and returns the next due/reps/lapses; 404/400 carry
  actionable hints. 6 new plugin tests (19 total).
- **`lexicon_lookup` tool (D9).** The tutor can now look a word up before
  explaining it: `q` (macronised, inflected, `-que`/`-ve`/`-ne` forms accepted),
  `area=dict|grammar`, optional `lang`, `limit`, `sense_limit`, `sense_chars`;
  returns the sidecar's gloss/senses/citation and `cross_ref`, and refuses to let
  an empty lookup read as a definition (`ok:false` + hint). The word card renders
  a clickable `参见：…` row for `cross_ref` and its `not_found` text/placeholder
  now say inflected/macronised forms are accepted. 4 new plugin tests, 1 new
  client test (19 + 9 with the card tools above).
- **Resume a teaching session whose DSH id changed (D8 P0-4).** A DSH session
  that was continued/seeded gets a new id while the sidecar state stays under
  the old one. `socratic_init`, `socratic_step` and `socratic_state` now accept
  an optional `session_id` override, so the tutor can carry on with the old
  teaching session it saw in earlier tool results; without the override the
  derived DSH id is still used.
- **`socratic_step` no longer exposes `result`.** The verdict is the sidecar's
  (rule 8); the field stays server-side for manual testing only. A 404 now
  returns a recovery hint (resume with the old `session_id`, otherwise rebuild
  and answer the student's last message first) instead of just "call
  socratic_init". `rubric` / `expected` descriptions say that they are
  `asked`-only and that `expected` accepts `A|B` alternatives. 2 new tests
  (19 total together with the `lexicon_lookup` and card-tool tests above).

### 0.5.5 — 2026-12-14
- **`socratic_step` forwards `expected`.** The state machine and the sidecar
  already accepted the field, but the tool schema did not declare it, so a tutor
  that passed `{"expected": "cano"}` had it silently dropped — the state kept
  `expected: ""` and the rubric-only grading decided the verdict. The tool now
  declares `expected` (single-token answers) and forwards it; the `rubric`
  description says to separate points with `；`. 1 new test.

### 0.5.4 — 2026-12-14
- **The word card reads like a dictionary entry.** It now shows the entry's
  one-line `gloss` first (tooltip marks a heuristic gloss when the database has
  no `sense_meta`), then the senses as indented rows carrying the sense label,
  each with its own 原文 fetch (one sense at 4000 characters), and 更多义项
  paging through the sidecar's cursor. Entries without a sense layer — grammar
  sections and sidecars older than 0.3.4 — keep the previous raw-definition
  window and its 更多 paging untouched. Two pure view-model helpers
  (`entryHeadline`, `senseLines`) are exported through `__test` and asserted by
  three new client tests.
- **Citation rows only offer the word card when the citation is a dictionary or
  grammar locator.** Both the console panel and the per-turn card used to send
  the raw locator ("book p.18") into the word lookup, which filled the search
  box with a book name and answered "not found". Page citations keep their
  page-image link instead; the helper is asserted by a new client test.

### 0.5.3 — 2026-12-14
- **`engines.dsh` gains the audited 0.3 line**: `|| >=0.3.0-rc.1 <0.4.0-0`
  (0.2.x arms unchanged). 0.5.1/0.5.2 refused every 0.3.x, so on DSH 0.3.0-rc.1
  `dsh plugin add` failed before pnpm ran (`incompatible-version`) and a composed
  profile skipped the bundle. Nothing in the tool contract changed: `parameters`
  stay raw JSON Schema, `output.render`, `exec.callId` and `exec.signal` are still
  the 0.3 shapes (`@deepseek-ai/dsh-tools/src/entries.ts`, `src/contracts.ts`).
- Verified by a source-level audit against DSH 0.3.0-rc.1's shipped `src/`, not yet
  by a runtime smoke test — that is the first step after installing this release.
- Known at 0.3.0-rc.1: the React 19 client runtime and the new `[data-slot-item]`
  list wrappers are unverified — re-check the three cards on the first install.
  (`exec.agent.phase.turn/step` still reaches the sidecar: the running Agent is
  `dsh-agent-loop`'s `ReactLoopAgent`, whose private `phase` carries both during a
  step, so `kb_search` requests keep their audit fields.)

### 0.5.2 — 2026-11-24
- **Word-card UI** in the embedded console (`conversation.composer.dock`, order
  220): search a headword or a grammar section (`§419`) against `/v1/lexicon`,
  render headword/POS/lemma/definition with the citation tier badge, page long
  entries by character window (`更多 1200/24481`), and jump from any citation
  row's 「词条 ↗」 straight to the matching entry (the locator decides dict vs
  `§N`). Degrades honestly: `no_lexicon` and `not_found` are shown as such.
- `client.js` gains a contract test (stub loader + stub React) covering slot
  registration and the closed-state chips; CI runs it next to the tools tests.

### 0.5.1 — 2026-11-12
- `engines.dsh` widened to `>=0.2.1-rc.2 <0.3.0-0 || >=0.2.2-rc.2 <0.3.0-0`.
  Strict semver excludes a prerelease unless a comparator carries the same
  `major.minor.patch`, so the old single range did **not** strictly match
  `0.2.2-rc.2` even though DSH (which evaluates with `includePrerelease`) accepted
  it. The union matches `0.2.2-rc.2` strictly, keeps the 0.2.1 releases, and still
  refuses every 0.3.x. Verified against DSH 0.2.2-rc.2's own semver.

### 0.5.0 — 2026-11-06
- **Breaking:** the teaching layer moved to the new `dsh-socratic-persona`
  bundle. This package now ships the 13 tools and the console cards only — no
  charter, no per-step state summary, no stream rewriting.
- The `persona` config option is gone: installing (or not installing) the
  persona bundle is the switch. Presence is clearer than a flag, and it works
  per profile instead of forcing a development session to sit inside a teaching
  charter.
- `lib/stream-mode.js` moved with it; `lib/transport.js` stays here.

### 0.4.2 — 2026-11-06
- Refactor only: `charterText()`, `makeStreamHandler()` and `makePreStepHandler()`
  are exported, so the charter wording and both Host hooks can be asserted in
  unit tests instead of by reading a live session. 8 new tests (20 total); no
  behaviour change.

### 0.4.1 — 2026-11-06
- New `persona` config option (**default on**). With `persona: false` the plugin
  registers its 13 tools and nothing else: no teaching charter in the system
  prompt, no per-step state summary, no `llm/stream` rewriting. Those three all
  apply to every session in the profile, which is wrong for a development
  session that only wants the tools.
- 4 new contract tests (12 total).

### 0.4.0 — 2026-11-06
- Embedded console gained a read-only **policy card**: policy version, what is
  enforced, the source table (tier / role) and every channel with its
  availability and whether the serving path is using it.
- Turn citations now show the **trust tier** (`A`–`D`, `*` when estimated) and
  the **role in the answer** (`anchor` / `corroborating`), read from the
  citation row the sidecar persists. Rows written before those columns existed
  stay blank rather than being labelled `unknown`.
- Both cards keep the panel's resilience rules: per-endpoint `allSettled`, no
  polling on the policy card, and a visible `last_reload_error`.
- Requires sidecar ≥ 0.2.1; against an older sidecar the new fields are simply
  absent and the badges do not render.

### 0.3.1 — 2026-11-06
- Documentation only: README/SMOKE use portable `/path/to/...` placeholders
  instead of a machine-specific `D:\...` path.

### 0.3.0 — 2026-11-06
- New `lexical_search` tool: grep exact strings / lemma inflected forms.
- `kb_search` accepts `scope=all` (merge v1+v2) and `scope=routed`.
- `compute_math` supports backend/target/data: SymPy, SciPy, pint, control,
  optional Wolfram/Lean; unavailable backends return 503.
- `compute_math` renders credentials/disputed metadata.
- `files` whitelist keeps logs/screenshots out of the tarball.

### 0.2.4 — 2026-11-04
- `cite_verify` accepts an optional `quote`: with it the check runs against the
  indexed text of that page (`/v1/verify`), so citations stay verifiable in a
  text-only deployment where page rendering is switched off.

### 0.2.3 — 2026-11-04
- README: prerequisite is a RAG database built elsewhere; a missing index yields
  `no_index` tool results instead of a crash.

### 0.2.2 — 2026-11-04
- Metadata: `author` added.

### 0.2.1 — 2026-11-04
- Metadata only: `repository.directory`, `homepage`, `bugs`.

### 0.2.0 — 2026-11-04
- First npm release. Twelve tools registered.
- Transport extracted into `lib/transport.js`; every tool answers with a
  structured `sidecar_unreachable` error when the service is down (`socratic_health`
  excepted, so the failure is diagnosable).
- `SOCRATIC_STREAM=stream` opt-in passthrough for token-by-token output; buffered
  rewriting remains the default so interception still sees the whole reply.
- `files` whitelist so screenshots, logs and tests never enter the tarball.

## dsh-socratic-persona

### 0.1.4 — 2026-12-17
- **LEARN is chunked (D10).** Round 4's first LEARN message was 7,177 chars:
  the full 66-entry glossary, all three syntax strands, a worked example and a
  retell question on lines 12–14; the student answered "这个任务太大，我无从
  下手". Rule 14 and the LEARN stage line now say the glossary is a reference,
  not a script: 1–2 lines (or 3–6 new words) at a time — meanings → grammar /
  worked example → retell that small chunk → next chunk; never dump the whole
  table/passage; the retell asks one small step.
- **A hint is not a task (D10).** Rule 2: examples, rewrites and analogies
  inside a hint are not questions — write "这是提示，不用回答"; don't pair a
  rewrite/operation task with another question; put the single question at the
  end. (Round 4: the student answered the `ut` rewrite hint twice, "原来这句
  话不是题目".)
- **Rubric commas (D10).** Rule 11 now warns that `,` and `，` are rubric
  separators: a single point must not contain commas (use 顿号/括号/换句式).
  Three round-4 scope warnings were caused this way. 1 new test (20).

### 0.1.3 — 2026-12-15
- **Word meanings before morphology (D9).** Rule 14: in a new text, give each
  new content word's meaning (word form → lemma + Chinese gloss) before
  case/agreement/syntax; use lesson vocab/glosses first, then `lexicon_lookup`
  (macrons/inflected forms/`cross_ref`), say "词条未收" instead of inventing.
  Rule 15: correct a wrong meaning or word-form claim on the spot (including
  transfer answers; `tenuēre` as "建立"), never use a placeholder gloss
  ("因……而……") as the final meaning, and check word-form claims against the
  lesson/lexicon and earlier statements. Rule 11 now says: fix the rubric/expected
  and re-issue `asked` as soon as `warnings` arrives (don't read sidecar source
  first), and list 2–4 paraphrase alternatives in `expected`. LEARN stage line
  follows the curriculum block order (glosses → grammar → walkthrough → retell).
- **Tool boundary rule 16 (D9 follow-up).** Use the teaching tools (and their
  descriptions / `docs/SIDECAR-CONTRACT.md`) only: no `read`/`grep`/`glob`/`pwsh`
  on sidecar or plugin source, no direct `state.db` edits, no HTTP workarounds;
  review cards go through `cards_due` / `card_review` (the REVIEW stage line says
  so). This pairs with the new `dsh-socratic-preset` bundle, which removes those
  tools from a teaching profile in the first place.
- **The citation hard rewrite no longer swallows teaching text (D8 P0-3).**
  A locator anywhere in the reply now covers the whole message, so `soften`
  stops replacing sentence after sentence (dogfood turn 3 lost its `amō/amās/
  amat` block and showed the same "尚未核验" line five times). When a message
  has no locator at all, each run of uncited factual sentences collapses into
  one declaration. `FACT` drops the over-broad 表示 / 说明 / 列出.
- **A 404 from `/v1/state/…` injects a missing-state hint** (`MISSING_SUMMARY`)
  instead of the misleading "阶段=ALIGN；概念=未设定" default: try the old
  teaching `session_id` from context, otherwise rebuild and answer the
  student's last message first (D8 P0-4). Other failures keep the old fallback.
- **Charter rules 11–13**: question/rubric granularity (heed `warnings`;
  `expected` may list `A|B`; `answer` cannot loosen the rubric), 404 recovery,
  and recording TRANSFER questions with `asked`. 6 new tests (19 total).

### 0.1.2 — 2026-12-14
- Same `engines.dsh` widening as the tools bundle (`|| >=0.3.0-rc.1 <0.4.0-0`).
- Hook contract unchanged at 0.3.0-rc.1: `agent/pre-step` still answers
  `{kind:'reject'} | {kind:'enter', messages}`, `llm/stream` still takes
  `(options, next)`, and `ctx.systemPrompt.section({name, order, text})` still
  accepts a numeric `order`.
- Known: the per-step summary is injected as a user message whose
  `source.kind` is `runtime-context`. 0.3's `MessageSourceMap` names only
  `user` / `model` / `tool` / `system-prompt`, so consumers treat the source as an
  unknown kind and fall through (no error). Planned: switch to `{kind:'user'}`
  before the next behavioural release.

### 0.1.1 — 2026-11-12
- The `agent/pre-step` handler no longer mutates the decision returned by
  `next()`; it returns `{ ...decision, messages: [injected, ...messages] }`.
  DSH 0.2.2 deep-freezes `llm/stream` options, so mutating a returned object is a
  hazard worth avoiding before it bites.
- Same `engines.dsh` widening as the tools bundle.
- 13 contract tests (one new: a frozen decision is returned intact, and the
  identity fallback `agent.id` is covered).

### 0.1.0 — 2026-11-06
- First release: the charter (`systemPrompt` section `socratic:charter`), the
  `agent/pre-step` state summary, and the `llm/stream` rewrite that enforces
  citations, withholds answer leaks and keeps one question per turn.
- Standalone: one `GET /v1/state/<session>` is the only sidecar call, so this
  package does not depend on the tools bundle.
- 12 contract tests.

## dsh-socratic-curriculum

### 0.1.5 — 2026-12-17
- **The lesson block tells the tutor to pace the glossary (D10).** The
  `词义表` line now says "这是备查资料，按当前小块取用，不要一次全部列出", and
  the LEARN order says 1–2 lines / 3–6 new words per chunk, retell each chunk
  before moving on, and never dump the whole table or passage. The
  `test/curriculum.test.mjs` assertions cover the pacing text (12 tests).

### 0.1.4 — 2026-12-15
- **Passage glossary `glosses` (D9).** Lesson packs may carry
  `glosses: [{headword, gloss}]` — short authored Chinese meanings for every
  content word of the passage, in reading order (not resolved against the
  lexicon; validated for non-empty/unique headwords). The injected lesson block
  now renders a `词义表（按词元；先给词义再讲形态/句法；…）` line plus the
  updated LEARN order, and tells the model to use `lexicon_lookup` for words
  outside the glossary. A pack without `glosses` still gets a one-line
  "meaning first" reminder. The three Latin lessons ship glosses (1-01: 68,
  1-02: 66, 1-03: 68 entries). 2 new tests (12).
- **Teaching order for beginners** (0.1.3, below) now actually starts from word
  meanings: the gloss line precedes grammar and the background.

### 0.1.3 — 2026-12-14
- **Teaching order for beginners**: the injected lesson block now reads
  **new words → grammar/syntax → background/example → questions**, and spells the
  LEARN order out (① give a gloss for each new word ② explain the grammar
  ③ walk through the running translation line by line, page image as the source
  of truth). Dogfood feedback: the first wall for a Latin beginner is
  vocabulary, not the sentence.

### 0.1.2 — 2026-12-14
- Same `engines.dsh` widening as the tools bundle (`|| >=0.3.0-rc.1 <0.4.0-0`).
- Tool registration and the `agent/pre-step` lesson injection are unchanged at
  DSH 0.3.0-rc.1.

### 0.1.1 — 2026-11-24
- `curriculum_start` passes the engine's card-import report through:
  `cards: {added, skipped}` (sidecar 0.3.2 imports the pack's `review_cards`
  when the lesson binds). The tool description notes the import; the stub-based
  contract test asserts the field survives the tool boundary.

### 0.1.0 — 2026-11-24
- First release: the course layer. Three tools (`curriculum_list`,
  `curriculum_lesson`, `curriculum_start`) over the sidecar's `/v1/curriculum`
  endpoints, and one `agent/pre-step` hook that injects the active lesson block
  at the first step of each turn (never mutating the decision returned by
  `next()`).
- `curriculum_start` binds a lesson to the session state machine:
  `/v1/state/init` with `lesson=<id>, learn=true`, or `review=true` for a
  review-first opening.
- The engine ships the contract, not the courses: lesson packs live in
  `SOCRATIC_CURRICULUM` and are validated with `scripts/curriculum_check.py`.
  Without packs the tools answer `lessons: []` and the hook is inert.
- 10 contract tests.
- npm: https://www.npmjs.com/package/dsh-socratic-curriculum (0.1.0, OIDC + provenance).

## dsh-socratic-preset

### 0.1.1 — 2026-12-17
- **Computer Use removed from the tutor preset (D10).** DSH's CUA provider
  registers `cua_run_code` for every preset other than its configured
  `agentPreset` (`ptc`); round 4's socratic session therefore offered
  `cua_run_code` (20 tools: 16 socratic + 3 curriculum + it) even though the
  coding presets were disabled. The bundle now also disables `ui-cua` and
  `cua-runtime`, so the tool is not registered; the tutor never called it.
  1 new test (6); `scripts/dogfood.ps1` checks both rows in local-link mode.

### 0.1.0 — 2026-12-15
- **Tutor-only agent preset (D9 follow-up).** A configuration-only bundle for a
  profile dedicated to teaching: it inserts the `socratic` agent preset (only
  `@deepseek-ai/dsh-persona` + compaction), sets
  `agent-preset-registry.default: socratic`, and disables the shipped coding
  presets (`standard`, `chat`, `ptc`, `minimal`, `cordis`) plus the two
  host-level non-teaching tool rows (`tool-agent-team` →
  `list_agents`/`send_message`/`team_task_*`; `workspace-dependencies` →
  `load_workspace_dependencies`). The three socratic bundles are Host-level
  rows, so the teaching tools and hooks remain available. This closes the
  dogfood round-3 finding that the default coding preset let the tutor read
  sidecar source, edit `state.db`, and call HTTP with `pwsh`.
- `scripts/dogfood.ps1 -Action setup` installs it in local-link mode and
  verifies the composed tree (`preset-socratic` present, `default: socratic`,
  five coding presets and the two host rows disabled); `-Registry` keeps the
  three published bundles until this one is published.
- Install **only** in a teaching profile: it is profile-scoped and disables the
  coding presets there. Existing sessions keep the preset they started with;
  open a new session. 5 contract tests (`test/preset.test.mjs`).
- npm: https://www.npmjs.com/package/dsh-socratic-preset (0.1.0, OIDC + provenance).
  First publish was bootstrapped once with a throwaway placeholder (`0.0.1` +
  npm 12's `0.0.0-stage` stub) and a manually configured trusted publisher; the
  placeholders are not releases and can be deprecated.
