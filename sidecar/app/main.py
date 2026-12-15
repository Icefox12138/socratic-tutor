"""Minimal Socratic sidecar: health, search, chunks, pages, compute."""
import os
import threading
from typing import Optional
from urllib.parse import quote

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import (catalog, citation_policy, citations, classifier, config, critic,
               curriculum, evaluations, evaluator, lexicon, llm,
               learner, lexical, pages, policy, review, search, state_machine,
               state_store, toc)
from .compute import (BackendUnavailable, ComputeError, backend_status,
                      sandbox_status, compute)
from . import logsetup

# `--log-file` / SOCRATIC_LOG_FILE: one rotating handler for uvicorn and this app.
logsetup.configure()

app = FastAPI(title="socratic-sidecar", version=config.VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=config.CORS_ORIGIN_REGEX,
    allow_methods=["*"],
    allow_headers=["*"],
)
_SESSIONS = {}


def _get_session(session_id):
    s = _SESSIONS.get(session_id)
    if s is not None:
        return s
    loaded, _n = state_store.load_state(session_id)
    if loaded is not None:
        _SESSIONS[session_id] = loaded
    return loaded


def require_token(x_sidecar_token: Optional[str] = Header(default=None),
                  authorization: Optional[str] = Header(default=None)):
    """Accept the project header or the community-standard Bearer form.

    X-Sidecar-Token is what the DSH plugin sends; Authorization: Bearer is what
    every other RAG gateway/MCP bridge expects, so both are honoured.
    """
    # Called directly from tests the defaults are Header markers, not strings.
    x_sidecar_token = x_sidecar_token if isinstance(x_sidecar_token, str) else None
    authorization = authorization if isinstance(authorization, str) else None

    if not config.TOKEN:
        if config.REQUIRE_AUTH:
            raise HTTPException(status_code=503, detail="sidecar token is not configured")
        return
    bearer = ""
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization[7:].strip()
    if config.TOKEN not in (x_sidecar_token, bearer):
        raise HTTPException(status_code=401, detail="invalid sidecar token")


@app.on_event("startup")
def _startup():
    if not (config.PRELOAD and config.BGE):
        return
    loader = (search._load_v2_bge if config.schema_version() == "v2"
              else search._load_bge)
    threading.Thread(target=loader, daemon=True).start()


def _schema_version_or_none():
    """The schema probe opens the database again; when the index is unusable that
    must not turn the no_index report into a 500."""
    try:
        return config.schema_version()
    except Exception:
        return None


@app.get("/health")
def health():
    """Liveness plus index status.

    A fresh install has no RAG database yet. That is a normal state on the way
    to a working deployment, not a broken service, so this always answers 200
    and reports the reason in the body instead of failing the transport.
    """
    try:
        info = search.health()
    except Exception as e:
        return {
            "ok": False,
            "reason": "no_index",
            "version": config.VERSION,
            "data": config.DATA,
            "db": config.DB,
            "vectors": config.BGE_VECTORS,
            "ids": config.BGE_IDS,
            "toc": config.toc_db(),
            "schema": _schema_version_or_none(),
            "bge": "missing: " + config.BGE_VECTORS if config.BGE else "disabled",
            "chunks": 0,
            "detail": str(e)[:200],
            "hint": "按 docs/RAG-DB-SCHEMA.md 建库，或用 SOCRATIC_DB 指向已有的库",
            "cache": search.cache_stats(),
            "llm": llm.provenance(),
        }
    return {"ok": True, "available": True, "version": config.VERSION, **info,
            "llm": llm.provenance(),
            "cache": search.cache_stats()}


@app.get("/v1/policy", dependencies=[Depends(require_token)])
def v1_policy():
    """The effective citation policy: sources, channels, rules, and origins.

    Read-only diagnostics. M0 exposes the structure only — `enforced: false`
    says the serving path does not consult it yet (see
    docs/CITATION-POLICY-PLAN.md).
    """
    return citation_policy.effective()


@app.get("/v1/channels", dependencies=[Depends(require_token)])
def v1_channels():
    """Every configured channel with its capabilities, availability and whether
    the serving path is actually using it right now.

    Network channels report `unprobed`: this endpoint never touches the network.
    """
    rows = citation_policy.channels()
    db = os.path.abspath(config.DB)
    public = os.path.abspath(config.PUBLIC_DB)
    roots = {os.path.abspath(p) for p in pages.ROOTS.values()}
    for row in rows:
        addr = str(row.get("address") or "")
        if row["kind"] == "rag-sqlite":
            row["in_use"] = os.path.abspath(citation_policy.sqlite_path(addr)) in (db, public)
        elif row["kind"] == "local-file" and addr:
            row["in_use"] = os.path.abspath(addr) in roots
        else:
            row["in_use"] = False
    return {"policy_version": citation_policy.version(),
            "serving": {"db": config.DB, "public_db": config.PUBLIC_DB,
                        "page_roots": dict(pages.ROOTS)},
            "channels": rows}


@app.post("/v1/policy/reload", dependencies=[Depends(require_token)])
def v1_policy_reload():
    """Re-read the policy files. A bad file keeps the previously loaded policy."""
    ok, errors = citation_policy.reload()
    if ok:
        pages.refresh_roots()       # M1: page roots follow the local-file channels
    return {"ok": ok, "errors": errors,
            "policy_version": citation_policy.version(),
            "page_roots": dict(pages.ROOTS),
            "last_reload_error": citation_policy.last_error()}


@app.get("/ui")
def ui():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "index.html")
    if not os.path.exists(p):
        raise HTTPException(status_code=404, detail="ui not built")
    return FileResponse(p, media_type="text/html")


@app.get("/v1/verify", dependencies=[Depends(require_token)])
def v1_verify(
    quote: str = Query(..., min_length=1, max_length=400),
    book: Optional[str] = None,
    page: Optional[int] = Query(None, ge=1),
    source: Optional[str] = None,
    document_id: Optional[str] = None,
    section: Optional[str] = None,
    revision: Optional[str] = None,
):
    """Check a quotation against the stored text of one citation target.

    v1: ``book`` + ``page`` (or ``document_id`` = ``source:book``, with an
    optional page; the whole book when omitted). v2: ``document_id`` (optionally
    ``section`` and a pinned ``revision``). Comparison folds diacritics and
    full-width forms, so an unmacronised quote matches a macronised edition.
    Works without PDFs or PDFium: it answers "does this string appear in the
    indexed text", which catches fabricated citations even when page images are
    unavailable.
    """
    if not document_id and (not book or page is None):
        raise HTTPException(status_code=400,
                            detail="book+page or document_id is required")
    try:
        return search.verify(book=book, page=page, quote=quote, source=source,
                             document_id=document_id, section=section,
                             revision=revision)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=503,
                            detail={"code": "no_index", "detail": str(e)[:200]})


@app.get("/v1/grep", dependencies=[Depends(require_token)])
def v1_grep(
    q: str = Query(..., min_length=1, max_length=300),
    view: str = Query("student"),
    limit: int = Query(20, ge=1, le=50),
    source: Optional[str] = None,
    lang: Optional[str] = None,
    book: Optional[str] = None,
    document_id: Optional[str] = None,
    section: Optional[str] = None,
):
    """Exact substring search: quotes, names, formulas, identifiers."""
    try:
        return lexical.grep(q, view=view, limit=limit, source=source, lang=lang,
                            book=book, document_id=document_id, section=section)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=503,
                            detail={"code": "no_index", "detail": str(e)[:200]})


@app.get("/v1/lexicon", dependencies=[Depends(require_token)])
def v1_lexicon(
    q: str = Query(..., min_length=1, max_length=120),
    lang: Optional[str] = None,
    area: str = Query("dict"),
    view: str = Query("student"),
    limit: int = Query(10, ge=1, le=50),
    entry_offset: int = Query(0, ge=0, le=4_000_000),
    entry_limit: Optional[int] = Query(None, ge=1, le=20000),
    sense_offset: int = Query(0, ge=0, le=1000),
    sense_limit: int = Query(8, ge=1, le=50),
    sense_chars: int = Query(320, ge=40, le=4000),
    examples: bool = Query(False),
    examples_per_sense: int = Query(2, ge=0, le=12),
):
    """Exact lookup: a dictionary headword, or a grammar section (§N).

    Never a vector search: the entry is the answer, so the source is the entry
    itself. A deployment without `lexicon.db` answers `reason: "no_lexicon"`
    instead of failing, the same way a missing public catalogue degrades.

    `entry_offset` / `entry_limit` page a long entry body (λόγος is ~24 KB);
    the entry then carries `definition_total`, `definition_truncated` and
    `next_offset` so a client can fetch the tail without guessing.

    Every entry also carries `gloss` (one readable line, `gloss_source` says
    whether it is the edition's own words or a heuristic) and `senses` — one
    item per TEI `<sense>`, paged by `sense_offset` / `sense_limit`, each body
    windowed by `sense_chars`. Databases without the optional `sense_meta`
    table still answer, with `gloss_source: "chunk"` and levels guessed from
    the sense labels. `examples=True` adds `<cit>` examples when present.
    """
    if view not in ("student", "tutor"):
        raise HTTPException(status_code=400, detail="view must be student or tutor")
    if area not in ("dict", "grammar"):
        raise HTTPException(status_code=400, detail="area must be dict or grammar")
    return policy.redact(lexicon.lookup(q, lang=lang, area=area, view=view, limit=limit,
                                        entry_offset=entry_offset,
                                        entry_limit=entry_limit,
                                        sense_offset=sense_offset,
                                        sense_limit=sense_limit,
                                        sense_chars=sense_chars,
                                        examples=examples,
                                        examples_per_sense=examples_per_sense))


@app.get("/v1/curriculum", dependencies=[Depends(require_token)])
def v1_curriculum():
    """Lesson packs found in the curriculum directory (empty when none installed).

    The engine ships the contract, not the courses: hosts point
    `SOCRATIC_CURRICULUM` at a directory of lesson JSON files.
    """
    return curriculum.catalog()


@app.get("/v1/curriculum/{lesson_id}", dependencies=[Depends(require_token)])
def v1_curriculum_lesson(lesson_id: str):
    """One lesson pack; vocabulary resolves against lexicon.db when one exists."""
    out = curriculum.lesson(lesson_id)
    if out is None:
        raise HTTPException(status_code=404, detail="lesson not found")
    return out


@app.get("/v1/lemma", dependencies=[Depends(require_token)])
def v1_lemma(
    q: str = Query(..., min_length=1, max_length=300),
    view: str = Query("student"),
    limit: int = Query(20, ge=1, le=50),
    source: Optional[str] = None,
    lang: Optional[str] = None,
    book: Optional[str] = None,
    document_id: Optional[str] = None,
    section: Optional[str] = None,
):
    """Inflection-tolerant search over a v2 clean-text catalogue."""
    try:
        return lexical.lemma_search(q, view=view, limit=limit, source=source,
                                    lang=lang, book=book,
                                    document_id=document_id, section=section)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=503,
                            detail={"code": "no_index", "detail": str(e)[:200]})


@app.get("/v1/search", dependencies=[Depends(require_token)])
def v1_search(
    q: str = Query(..., min_length=1, max_length=200),
    view: str = Query("student"),
    limit: int = Query(8, ge=1, le=20),
    source: Optional[str] = None,
    lang: Optional[str] = None,
    book: Optional[str] = None,
    chapter: Optional[str] = None,
    document_id: Optional[str] = None,
    section: Optional[str] = None,
    scope: str = Query("auto"),
    subject: Optional[str] = None,
    doc_kind: Optional[str] = None,
    session_id: Optional[str] = None,
    turn: Optional[int] = None,
    step: Optional[int] = None,
    call_id: Optional[str] = None,
):
    try:
        return search.search(q, view=view, limit=limit, source=source,
                             lang=lang, book=book, chapter=chapter,
                             document_id=document_id, section=section,
                             scope=scope,
                             subject=subject, doc_kind=doc_kind,
                             toc_source=source or "library",
                             session_id=session_id,
                             turn=turn, step=step, call_id=call_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        # no index yet is a precondition, not an internal error
        raise HTTPException(status_code=503,
                            detail={"code": "no_index", "detail": str(e)[:200]})


@app.get("/v1/cache", dependencies=[Depends(require_token)])
def v1_cache():
    return search.cache_stats()


@app.post("/v1/cache/clear", dependencies=[Depends(require_token)])
def v1_cache_clear():
    search.clear_cache()
    return search.cache_stats()


@app.get("/v1/chunks/{chunk_id}", dependencies=[Depends(require_token)])
def v1_chunk(chunk_id: int, view: str = Query("student")):
    if view not in ("student", "tutor"):
        raise HTTPException(status_code=400, detail="view must be student or tutor")
    if config.schema_version() == "v2":
        row = catalog.chunk(chunk_id, view=view)
        if not row:
            raise HTTPException(status_code=404, detail="chunk not found")
        return row
    vis = "tutor"
    con = search._connect()
    try:
        row = con.execute(
            "SELECT id, source, book, lang, page, text FROM chunks "
            "WHERE id = ? AND visibility = ?", (chunk_id, vis)).fetchone()
    finally:
        con.close()
    if not row:
        raise HTTPException(status_code=404, detail="chunk not found")
    image = "/v1/pages?source=%s&book=%s&page=%d" % (
        quote(row["source"]), quote(row["book"]), row["page"])
    tier, tier_estimated = citation_policy.tier_for_source(row["source"])
    doc_kind, subject = citation_policy.book_kind(row["book"], row["source"])
    citation = {"locator": f"{row['book']} p.{row['page']}",
                "tier": tier, "tier_estimated": tier_estimated,
                "role": "cite",
                "policy_version": citation_policy.version(),
                "page_image": image}
    if doc_kind:
        citation["doc_kind"] = doc_kind
    if subject:
        citation["subject"] = subject
    return policy.redact({
        "chunk_id": row["id"], "source": row["source"], "book": row["book"],
        "lang": row["lang"], "page": row["page"], "text": row["text"],
        "citation": citation,
    })


@app.get("/v1/pages", dependencies=[Depends(require_token)])
def v1_pages(
    source: str = Query(...),
    book: str = Query(...),
    page: int = Query(..., ge=1),
    dpi: int = Query(150, ge=72, le=300),
    bbox: Optional[str] = None,
):
    if not config.render_enabled():
        raise HTTPException(status_code=501, detail={
            "code": "page_rendering_disabled",
            "detail": "SOCRATIC_RENDER=off (or the library/PDFium is missing); "
                      "citations carry a locator but no page image",
        })
    box = None
    if bbox:
        try:
            box = [float(x) for x in bbox.split(",")]
            if len(box) != 4:
                raise ValueError
        except ValueError:
            raise HTTPException(status_code=400, detail="bbox must be x0,y0,x1,y1")
    try:
        data = pages.render(source, book, page, dpi=dpi, bbox=box)
    except citation_policy.CapabilityMissing as e:
        raise HTTPException(status_code=422, detail=e.detail())
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="book not found")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return Response(content=data, media_type="image/png")


class ReviewIn(BaseModel):
    session_id: str
    state: Optional[dict] = None
    answers: Optional[list[str]] = None
    record: bool = True


@app.get("/v1/chapter", dependencies=[Depends(require_token)])
def v1_chapter(source: str = Query("library"), book: str = Query(...),
               q: Optional[str] = None, page: Optional[int] = None):
    """One chapter by title/number, or the chapter that contains a page."""
    rows = toc.load(source, book)
    if not rows:
        raise HTTPException(status_code=404, detail="no chapter index for this book")
    if page is not None:
        row = toc.at(rows, page)
        if not row:
            raise HTTPException(status_code=404, detail="page %d is outside the index" % page)
    else:
        row = toc.find(rows, q) if q else rows[0]
        if not row:
            raise HTTPException(status_code=404, detail="chapter not found: %s" % q)
    level = row.get("level") or 1
    same = [r for r in rows if (r.get("level") or 1) == level]
    idx = same.index(row)
    prev = same[idx - 1] if idx > 0 else None
    nxt = same[idx + 1] if idx + 1 < len(same) else None
    return {"source": source, "book": book, "chapter": row,
            "prev": prev, "next": nxt,
            "pages": [{"page": p, "page_image": "/v1/pages?source=%s&book=%s&page=%d&dpi=150"
                       % (quote(source), quote(book), p)}
                      for p in range(row["page_start"], row["page_end"] + 1)]}


@app.get("/v1/books", dependencies=[Depends(require_token)])
def v1_books():
    """Volumes that carry a chapter index (built from OCR of the running header)."""
    if config.schema_version() == "v2":
        # v2 has no page-level toc; documents are the discoverable units.
        return {"books": [], "schema": "v2",
                "documents": catalog.document_list(limit=500)}
    return {"books": toc.books()}


@app.get("/v1/sources", dependencies=[Depends(require_token)])
def v1_sources():
    """Declared corpora: adapter, licence, redistribution and rate limit."""
    if config.schema_version() != "v2":
        raise HTTPException(status_code=404, detail={
            "code": "schema_v1", "detail": "sources need a v2 catalogue"})
    return {"schema": "v2", "sources": catalog.source_list()}


@app.get("/v1/documents", dependencies=[Depends(require_token)])
def v1_documents(source: Optional[str] = None, lang: Optional[str] = None,
                 limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    """Documents in a v2 catalogue, without their text."""
    if config.schema_version() != "v2":
        raise HTTPException(status_code=404, detail={
            "code": "schema_v1", "detail": "documents need a v2 catalogue"})
    return {"schema": "v2",
            "documents": catalog.document_list(source=source, lang=lang,
                                               limit=limit, offset=offset)}


@app.get("/v1/documents/{document_id:path}", dependencies=[Depends(require_token)])
def v1_document(document_id: str):
    """One document: metadata, section list and chunk count."""
    if config.schema_version() != "v2":
        raise HTTPException(status_code=404, detail={
            "code": "schema_v1", "detail": "documents need a v2 catalogue"})
    doc = catalog.document(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="document not found")
    return doc


@app.get("/v1/toc", dependencies=[Depends(require_token)])
def v1_toc(source: str = Query(...), book: str = Query(...)):
    chapters = toc.load(source, book)
    if not chapters:
        raise HTTPException(status_code=404, detail="no chapter index for this book")
    pages_error = None
    try:
        total = pages.count(source, book)
    except FileNotFoundError:
        total = None
    except citation_policy.CapabilityMissing as e:
        total, pages_error = None, e.detail()
    payload = {"source": source, "book": book, "pages": total,
               "chapters": chapters}
    if pages_error:
        payload["pages_unavailable"] = pages_error
    return payload


@app.get("/browse")
def browse():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "browse.html")
    if not os.path.exists(p):
        raise HTTPException(status_code=404, detail="browse page not built")
    return FileResponse(p, media_type="text/html")


@app.post("/v1/review", dependencies=[Depends(require_token)])
def v1_review(body: ReviewIn):
    """Freeze one session and review it: claims -> verdict -> error -> practice."""
    st = body.state
    if st is None:
        s = _get_session(body.session_id)
        if s is None:
            raise HTTPException(status_code=404, detail="unknown session")
        st = s.to_dict()
    try:
        return review.review(body.session_id, st, answers=body.answers, record=body.record)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


class ComputeIn(BaseModel):
    expression: str
    operation: str = "simplify"
    variable: str = "x"
    point: str = "0"
    backend: str = "auto"
    target: Optional[str] = None
    data: Optional[dict] = None


class StateInitIn(BaseModel):
    session_id: str
    goal: str = ""
    concept: str = ""
    lang: str = "zh"
    #: curriculum hooks: open with REVIEW, insert a LEARN pass, follow a lesson
    review: bool = False
    learn: bool = False
    lesson: str = ""


class StateStepIn(BaseModel):
    session_id: str
    event: str
    result: Optional[str] = None
    text: Optional[str] = None
    rubric: Optional[str] = None
    expected: Optional[str] = None


class EvaluateIn(BaseModel):
    question: str
    answer: str
    rubric: Optional[str] = None
    expected: Optional[str] = None
    use_llm: bool = True


class CriticIn(BaseModel):
    text: str
    hint_level: int = 0
    has_citation: bool = False


class RewriteIn(BaseModel):
    text: str


class CitationIn(BaseModel):
    text: str
    mode: str = "soften"


class LeakIn(BaseModel):
    text: str
    hint_level: int = 0
    mode: str = "soften"


class CardIn(BaseModel):
    term: str
    definition: str = ""
    lang: str = "zh"


class CardReviewIn(BaseModel):
    rating: str


@app.get("/v1/mastery/{concept}", dependencies=[Depends(require_token)])
def get_mastery(concept: str):
    return learner.get(concept)


@app.get("/v1/mastery", dependencies=[Depends(require_token)])
def list_mastery():
    return {"mastery": learner.list_all()}


@app.post("/v1/cards", dependencies=[Depends(require_token)])
def add_card(body: CardIn):
    try:
        return learner.add_card(body.term, body.definition, body.lang)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))


@app.post("/v1/cards/{card_id}/review", dependencies=[Depends(require_token)])
def review_card(card_id: int, body: CardReviewIn):
    try:
        return learner.review_card(card_id, body.rating)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/v1/cards/due", dependencies=[Depends(require_token)])
def cards_due(limit: int = 20):
    return {"cards": learner.due_cards(limit)}


@app.post("/v1/evaluate", dependencies=[Depends(require_token)])
def v1_evaluate(body: EvaluateIn):
    ev = evaluator.evaluate(body.question, body.answer, body.rubric, body.expected, body.use_llm)
    return ev


@app.post("/v1/critic", dependencies=[Depends(require_token)])
def v1_critic(body: CriticIn):
    return critic.check(body.text, body.hint_level, body.has_citation)


@app.post("/v1/critic/rewrite", dependencies=[Depends(require_token)])
def v1_critic_rewrite(body: RewriteIn):
    return critic.rewrite_one_question(body.text)


@app.post("/v1/critic/citation", dependencies=[Depends(require_token)])
def v1_critic_citation(body: CitationIn):
    if body.mode not in ("soften", "mark", "off"):
        raise HTTPException(status_code=400, detail="mode must be soften/mark/off")
    return critic.soften_uncited(body.text, body.mode)


@app.post("/v1/critic/leak", dependencies=[Depends(require_token)])
def v1_critic_leak(body: LeakIn):
    if body.mode not in ("soften", "mark", "off"):
        raise HTTPException(status_code=400, detail="mode must be soften/mark/off")
    return critic.soften_leak(body.text, body.hint_level, body.mode)


@app.get("/v1/evaluations/{session_id}", dependencies=[Depends(require_token)])
def v1_evaluations(session_id: str, limit: int = 50):
    return {"session_id": session_id, "evaluations": evaluations.list_for(session_id, limit)}


@app.get("/v1/citations/{session_id}", dependencies=[Depends(require_token)])
def v1_citations(session_id: str, limit: int = 20, turn: Optional[int] = None):
    return {"session_id": session_id,
            "citations": citations.list_for(session_id, limit, turn=turn)}


class ClassifyIn(BaseModel):
    text: str


@app.post("/v1/classify", dependencies=[Depends(require_token)])
def v1_classify(body: ClassifyIn):
    return classifier.classify(body.text)


@app.post("/v1/state/init", dependencies=[Depends(require_token)])
def state_init(body: StateInitIn):
    s = state_machine.init(body.session_id, goal=body.goal, concept=body.concept,
                           lang=body.lang, review=body.review, learn=body.learn,
                           lesson=body.lesson)
    if body.concept:
        s.mastery = learner.get(body.concept)["p"]
    state_store.create_session(body.session_id, goal=body.goal, concept=body.concept,
                               lang=body.lang, state=s)
    _SESSIONS[body.session_id] = s
    # A bound lesson brings its review cards: the pack declares them, the engine
    # only imports them (and never invents cards of its own).
    lesson = curriculum.lesson(body.lesson) if body.lesson else None
    cards = None
    if lesson:
        try:
            cards = learner.add_cards(lesson.get("review_cards") or [],
                                      lang=body.lang)
        except RuntimeError as exc:            # fsrs extra not installed
            cards = {"error": str(exc)}
    return {"state": s.to_dict(), "summary": state_machine.summary(s),
            "allowed_events": state_machine.allowed(s),
            "lesson": body.lesson or None, "cards": cards}


@app.post("/v1/state/step", dependencies=[Depends(require_token)])
def state_step(body: StateStepIn):
    s = _get_session(body.session_id)
    if not s:
        raise HTTPException(status_code=404, detail="session not initialized")
    ev = None
    ev_id = None
    m = None
    ignored = []
    if body.event == "answer":
        # The grading key is the one recorded with the question. Accepting a
        # rubric/expected override here let a tutor loosen the rubric after
        # seeing the answer (D8 P1-6); it is ignored and reported instead.
        if body.rubric and body.rubric != s.rubric:
            ignored.append("rubric")
        if body.expected and body.expected != s.expected:
            ignored.append("expected")
        if body.result:
            result = body.result
        else:
            ev = evaluator.evaluate(s.question or s.concept, body.text or "",
                                    rubric=s.rubric, expected=s.expected)
            result = ev["result"]
        if ev is None:
            ev = {"result": result, "confidence": 1.0, "misconceptions": [],
                  "reason": "manual", "source": "manual"}
        ev_id = evaluations.save(s.session_id, s.question or s.concept,
                                 body.text or "", ev)
    else:
        result = body.result
    try:
        out = state_machine.step(s, body.event, result, text=body.text,
                                 rubric=body.rubric if body.event == "asked" else None,
                                 expected=body.expected if body.event == "asked" else None)
    except state_machine.InvalidTransition as e:
        raise HTTPException(status_code=409, detail=str(e))
    if ignored:
        out["warnings"] = (out.get("warnings") or []) + [
            "answer 忽略覆盖的 %s；按当前问题的 rubric/expected 判定" % "/".join(ignored)]
    if body.event == "answer":
        m = learner.record(s.concept or "未设定", result, revealed=s.revealed)
        s.mastery = m["after"]
        out["summary"] = state_machine.summary(s)
        out["mastery"] = m
        out["evaluation"] = ev
        out["evaluation_id"] = ev_id
    state_store.append_event(s.session_id, body.event, {
        "event": body.event, "result": result, "text": body.text,
        "rubric": s.rubric if body.event == "answer" else body.rubric,
        "expected": s.expected if body.event == "answer" else body.expected,
        "evaluation": ev, "evaluation_id": ev_id, "mastery": m,
    }, s)
    _SESSIONS[body.session_id] = s
    return out


@app.get("/v1/state/{session_id}", dependencies=[Depends(require_token)])
def state_get(session_id: str):
    s = _get_session(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="session not initialized")
    return {"state": s.to_dict(), "summary": state_machine.summary(s),
            "allowed_events": state_machine.allowed(s)}


@app.get("/v1/state/{session_id}/events", dependencies=[Depends(require_token)])
def state_events(session_id: str):
    return {"session_id": session_id, "events": state_store.events(session_id)}


@app.post("/v1/state/{session_id}/replay", dependencies=[Depends(require_token)])
def state_replay(session_id: str):
    _SESSIONS.pop(session_id, None)
    loaded, n = state_store.load_state(session_id)
    if loaded is None:
        raise HTTPException(status_code=404, detail="session not initialized")
    _SESSIONS[session_id] = loaded
    return {"replayed": True, "events": n, "state": loaded.to_dict(),
            "summary": state_machine.summary(loaded),
            "allowed_events": state_machine.allowed(loaded)}


@app.get("/v1/compute/backends", dependencies=[Depends(require_token)])
def v1_compute_backends():
    return {"backends": backend_status(), "sandbox": sandbox_status()}


@app.post("/v1/compute", dependencies=[Depends(require_token)])
def v1_compute(body: ComputeIn):
    try:
        return compute(body.expression, body.operation, body.variable,
                       body.point, backend=body.backend, target=body.target,
                       data=body.data)
    except BackendUnavailable as e:
        raise HTTPException(status_code=503,
                            detail={"code": "backend_unavailable",
                                    "detail": str(e),
                                    "backends": backend_status()})
    except ComputeError as e:
        raise HTTPException(status_code=400, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8765, reload=False,
                timeout_keep_alive=75)
