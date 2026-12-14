"""Dictionary / grammar lookup over `lexicon_headwords` (schema v2.2).

Two lookup shapes, both exact rather than vector:

  * dictionary — form → lemma → headword row → the entry's sense chunks
    (`stream=definition`, one chunk per TEI `<sense>`, grouped by `entry_id`);
  * grammar    — `§N` → the section chunk (`stream=paradigm` or `text`).

An entry is served two ways: the legacy `definition` string (all sense chunks
joined, paged by character window) and, since v2.2, a `senses` array plus a
one-line `gloss`. The optional `sense_meta` table carries what the TEI original
knows but the chunk text flattened — `level` (nesting) and `gloss` (the words
in front of the first example). Without it the entry still comes back, with a
best-effort gloss marked `gloss_source: "chunk"`.

The database is optional: a deployment without `lexicon.db` answers
`reason: "no_lexicon"` and the caller degrades, exactly like a missing public
catalogue. Nothing here writes.
"""
import hashlib
import json
import os
import re
import sqlite3
import threading

from . import citation_policy, config, lexical, locators

#: document kind by lexicon area; the policy resolves kinds to logical sources
AREA_KIND = {"dict": "dictionary", "grammar": "grammar"}


def _logical_source(area):
    """The policy's first `cite` source for this document kind, or None.

    The database stores edition names ("lsj", "ls", "alpheios"); the policy
    stores logical sources ("dict-lsj", "grammar-smyth", "grammar-ag"). Falling
    back through the policy keeps lexicon.py free of any one catalogue's source
    names — a deployment with its own lexicon.db and its own policy needs no
    code change here.
    """
    try:
        rule = citation_policy.resolve(doc_kind=AREA_KIND.get(area)) or {}
    except Exception:                     # a broken user policy must not break lookup
        return None
    for sid in rule.get("cite") or []:
        return str(sid)
    return None

#: Per-thread cache: one connection and one schema snapshot per database file.
#: Opening a 250 MB lexicon on every lookup cost ~56 ms, almost all of it in
#: repeated schema reads; the cache brings the steady state to a few ms. Tests
#: and database swaps call `reset()`.
_LOCAL = threading.local()


def _state():
    state = getattr(_LOCAL, "state", None)
    if state is None:
        state = _LOCAL.state = {"conns": {}, "schema": {}}
    return state


def available(path=None):
    return os.path.exists(path or config.LEXICON_DB)


def _connect(path=None):
    db = os.path.abspath(path or config.LEXICON_DB)
    state = _state()
    con = state["conns"].get(db)
    if con is None:
        con = sqlite3.connect(db)
        con.row_factory = sqlite3.Row
        state["conns"][db] = con
    return db, con


def reset():
    """Close the cached connections (tests and database swaps call this)."""
    state = _state()
    for con in state["conns"].values():
        try:
            con.close()
        except Exception:
            pass
    state["conns"].clear()
    state["schema"].clear()


def _schema(con, db):
    """Cached tables, `chunks` columns and lexicon indexes for one file."""
    state = _state()
    if db not in state["schema"]:
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
        cols = set()
        indexes = set()
        if "chunks" in tables:
            cols = {r[1] for r in con.execute("PRAGMA table_info(chunks)")}
        if "lexicon_headwords" in tables:
            indexes = {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='index' "
                "AND tbl_name='lexicon_headwords'")}
        state["schema"][db] = {"tables": tables, "chunk_cols": cols,
                               "indexes": indexes}
    return state["schema"][db]


def _tables(con, db):
    return _schema(con, db)["tables"]


def lemmas(form, lang=None):
    """Lookup keys for a surface form: the form itself plus lemma candidates."""
    keys = [str(form or "").strip()]
    try:
        for key in lexical._lemma_keys(str(form or ""), lang):
            if key and key not in keys:
                keys.append(key)
    except Exception:                     # simplemma absent or a bad language
        pass
    return [k for k in keys if k]


def _row_get(row, key, default=None):
    """sqlite3.Row is dict-like but raises on a missing key; databases in the
    wild predate some of the v2.1 columns."""
    try:
        return row[key]
    except (IndexError, KeyError):
        return default


def _entry_chunk_id(value):
    """`entry_id` is an INTEGER in the v2.1 DDL and `"lsj:1"` in older lexicon
    databases; both point at a `chunks.id`."""
    if isinstance(value, int):
        return value
    text = str(value or "")
    if ":" in text:
        text = text.rsplit(":", 1)[1]
    return int(text) if text.isdigit() else None


def _entry_rows(con, db, entry_id):
    """All sense chunks of one entry, ordered, else the single chunk.

    v2.1 lexicon databases set ``chunks.entry_id`` on every sense chunk so the
    whole entry can be read back; older databases have one chunk per entry and
    no such column, so fall back to the id lookup.
    """
    base = ("SELECT c.id AS chunk_id, c.ordinal AS chunk_ordinal, c.text,"
            " c.locator_json, c.section, d.title, d.canonical_url, d.source_id,"
            " d.document_id"
            " FROM chunks c LEFT JOIN documents d ON d.document_id = c.document_id")
    if "entry_id" in _schema(con, db)["chunk_cols"]:
        rows = con.execute(base + " WHERE c.entry_id = ? ORDER BY c.ordinal",
                           (entry_id,)).fetchall()
        if rows:
            return rows
    return con.execute(base + " WHERE c.id = ?", (entry_id,)).fetchall()


def _page_definition(full, entry_offset=0, entry_limit=None):
    """Slice the joined entry body; report the total so callers can page.

    A λόγος entry is ~24 KB of LSJ text, which is too much for one tool result.
    Paging is a plain character window: the caller gets `definition` plus
    `definition_total` / `next_offset` and fetches the tail with `entry_offset`.
    A window that reaches the end of the text is not "truncated", even when it
    starts in the middle.
    """
    body = full or ""
    total = len(body)
    try:
        start = max(0, int(entry_offset or 0))
    except (TypeError, ValueError):        # FastAPI Query object on direct calls
        start = 0
    if start > total:
        start = total
    if entry_limit is None:
        piece = body[start:]
        truncated = False
    else:
        try:
            limit = max(1, int(entry_limit))
        except (TypeError, ValueError):
            limit = max(1, total)          # direct endpoint calls without FastAPI
        piece = body[start:start + limit]
        truncated = start + len(piece) < total
    return {
        "definition": piece or None,
        "definition_offset": start,
        "definition_total": total,
        "definition_truncated": truncated,
        "next_offset": (start + len(piece)) if (truncated and piece) else None,
    }


#: A citation marker ends a glossary head: "a piece, remnant, fragment Cic. Or. 46, 155".
_CITE = re.compile(r"\b(?:[A-Z][a-z]{1,4}\.|id\.|ib\.|cf\.|sc\.|v\.|sq\.)\s")
#: Grammar notes ("gen. plur. armūm", "dat. m.") are not a sense gloss.
_GRAM_NOTE = re.compile(r"^(?:gen|dat|acc|abl|nom|voc|adj|adv|subst|plur|sing)\.", re.I)
#: Usage markers that never stand as an entry's one-liner.
_MARKERS = {"lit.", "trop.", "transf.", "plur.", "sing.", "fig.", "poet.",
            "prop.", "meton.", "cf.", "syn.", "contr.", "fin.", "init.",
            "med.", "loc."}
#: Lead-in words that open a usage note ("In partic.", "Neutr.", "Of persons,").
_LEAD_INS = {"in", "ex", "ad", "ab", "de", "per", "sub", "ob", "apud", "cf",
             "v", "id", "ib", "neutr", "trop", "transf", "lit", "fig", "poet",
             "pass", "act", "gen", "dat", "acc", "abl", "nom", "voc", "sing",
             "plur", "partic", "part", "imp", "perf", "fut", "pres", "inf",
             "dep", "sc", "fin", "init", "med", "loc"}
#: Cap for the entry-level one-liner (a card line, not an entry).
GLOSS_MAX = 240
#: Default character window of one sense body.
SENSE_CHARS = 320


def _norm_space(text):
    return " ".join(str(text or "").split())


def _short_gloss(text, limit=160):
    """Best-effort gloss from a flattened chunk (no `sense_meta` available).

    An entry chunk reads "gloss, gloss — example, author ref, …"; cut before
    the first citation marker, then at a word boundary. The API marks this
    `gloss_source: "chunk"` so no caller mistakes it for the edition's own
    definition.
    """
    body = _norm_space(text).lstrip("—–-·,;:. ")
    if not body:
        return None
    match = _CITE.search(body)
    if match and match.start() >= 3:
        body = body[:match.start()]
    body = body.strip(" ,;:.—–-")
    if len(body) > limit:
        cut = body.rfind(" ", 0, limit)
        body = body[:cut if cut > limit // 3 else limit].strip(" ,;:.—–-")
    return body if len(body) >= 3 else None


def _guess_level(n):
    """Sense nesting when `sense_meta.level` is missing: I → 1, A → 2, 1 → 3, a → 4."""
    label = str(n or "").strip().strip("()").strip(".").strip()
    if re.fullmatch(r"[IVXLC]+", label):
        return 1
    if re.fullmatch(r"[A-Z]", label):
        return 2
    if re.fullmatch(r"\d+", label):
        return 3
    if re.fullmatch(r"[a-z]", label):
        return 4
    if re.match(r"^[A-Z]\.\s*\d", label):
        return 2
    return 1


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _int_or(value, default):
    """Endpoint defaults are FastAPI `Query` objects on a direct call, not ints."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _sense_meta(con, db, chunk_ids):
    """`{chunk_id: row}` from the optional sense_meta table ({} when absent)."""
    ids = [value for value in chunk_ids if value is not None]
    if not ids or "sense_meta" not in _tables(con, db):
        return {}
    rows = con.execute(
        "SELECT chunk_id, level, gloss, examples_json FROM sense_meta"
        " WHERE chunk_id IN (%s)" % ",".join("?" * len(ids)), ids).fetchall()
    return {row["chunk_id"]: row for row in rows}


def _sense_gloss(row, meta):
    """(gloss, source) for one sense: the edition's own words, else a cut."""
    if meta is not None:
        body = _norm_space(_row_get(meta, "gloss"))
        if body:
            return body, "tei"
    body = _short_gloss(row["text"])
    return (body, "chunk") if body else (None, "none")


def _trim_gloss(body, limit=GLOSS_MAX):
    """Cut a one-liner at the first author reference and at a word boundary."""
    text = _norm_space(body)
    match = _CITE.search(text)
    if match and match.start() >= 3:
        text = text[:match.start()]
    text = text.strip(" ,;:—–-")
    if len(text) > limit:
        cut = text.rfind(" ", 0, limit)
        text = text[:cut if cut > limit // 3 else limit].rstrip(" ,;:—–-")
    return text


def _entry_gloss(glosses):
    """The first gloss that reads like a definition, for the card's first line.

    A L&S entry often opens with a grammar note ("gen. plur. armūm, Pac. ap.
    …", "imp. cante = canite") or a bare usage marker ("Lit.", "In gen.:");
    those tell a learner nothing, so skip them and fall back to the first
    non-empty gloss.
    """
    best = None
    for body, source in glosses:
        if not body:
            continue
        if best is None:
            best = (body, source)
        low = body.lower()
        words = low.split()
        if _GRAM_NOTE.match(low) or low.rstrip(".") in _MARKERS:
            continue
        # "imp." / "v." / "cf.": an abbreviated grammar note, not a definition
        if words and re.fullmatch(r"[a-z]{1,5}\.", words[0]):
            continue
        # "In partic." / "Neutr." / "Of persons,": a lead-in, not a definition
        head = re.split(r"[\s.,:;]+", low, 1)[0]
        if head in _LEAD_INS and len(words) <= 4:
            continue
        # a short lead-in that ends in a colon ("In gen.:", "Special usages:")
        if low.endswith(":") and len(words) <= 4:
            continue
        if len(words) < 2 or not re.search(r"[a-z]", low):
            continue
        return _trim_gloss(body) or body[:GLOSS_MAX], source
    if not best:
        return None, "none"
    return _trim_gloss(best[0]) or best[0][:GLOSS_MAX], best[1]


def _examples(raw):
    """`examples_json` is a JSON array of `{q, t, a, r}`; a bad column degrades."""
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def _sense(row, meta, gloss, sense_chars, examples, examples_per_sense):
    """One sense: label, nesting, gloss and a character window of its text."""
    text = row["text"] or ""
    total = len(text)
    body = text[:sense_chars]
    label = _row_get(row, "section") or None
    level = _as_int(_row_get(meta, "level")) if meta is not None else None
    out = {
        "n": label,
        "level": level if level is not None else _guess_level(label),
        "gloss": gloss[0],
        "gloss_source": gloss[1],
        "text": body or None,
        "text_chars": total,
        "truncated": len(body) < total,
    }
    if examples and meta is not None:
        items = _examples(_row_get(meta, "examples_json"))
        out["examples"] = items[:examples_per_sense]
        out["examples_total"] = len(items)
    return out


def _senses(con, db, rows, sense_offset=0, sense_limit=8, sense_chars=SENSE_CHARS,
            examples=False, examples_per_sense=2):
    """The entry as an ordered sense list plus the data behind its one-liner."""
    metas = _sense_meta(con, db, [row["chunk_id"] for row in rows])
    glosses = [_sense_gloss(row, metas.get(row["chunk_id"])) for row in rows]
    total = len(rows)
    start = max(0, min(_int_or(sense_offset, 0), total))
    limit = max(1, min(_int_or(sense_limit, 8), 50))
    cap = max(40, min(_int_or(sense_chars, SENSE_CHARS), 4000))
    examples_per_sense = max(0, min(_int_or(examples_per_sense, 2), 12))
    end = min(start + limit, total)
    items = [_sense(rows[i], metas.get(rows[i]["chunk_id"]), glosses[i], cap,
                    examples, examples_per_sense)
             for i in range(start, end)]
    truncated = end < total
    return items, total, truncated, (end if truncated else None), glosses


def _row_entry(con, db, row, area, entry_offset=0, entry_limit=None,
               sense_offset=0, sense_limit=8, sense_chars=SENSE_CHARS,
               examples=False, examples_per_sense=2, seen=None):
    """Attach the entry body (sense chunks) and the policy citation to one headword.

    `seen` collapses byte-identical entries from the same source and returns
    None for a repeat: a database built from two copies of the same edition
    (the Perseus Latin TEI ships L&S/1879 twice) would otherwise answer every
    word twice, with only the homonym number to tell the copies apart.
    """
    raw_entry = _row_get(row, "entry_id")
    source = _row_get(row, "source_id")
    if not source and isinstance(raw_entry, str) and ":" in str(raw_entry):
        source = str(raw_entry).split(":", 1)[0]
    entry = {
        "headword": row["headword"],
        "lemma": _row_get(row, "lemma"),
        "pos": _row_get(row, "pos", ""),
        "homonym": _row_get(row, "homonym", 0) or 0,
        "entry_id": raw_entry,
        "source": source,
    }
    loc = {"scheme": area, "headword": row["headword"], "pos": entry["pos"]}
    if area == "grammar":
        loc = {"scheme": "grammar",
               "section": str(row["headword"]).lstrip("§"),
               "title": entry["lemma"]}
    doc = {}
    text = None
    rows = []
    chunk_id = _entry_chunk_id(raw_entry)
    if chunk_id is not None and "chunks" in _tables(con, db):
        rows = _entry_rows(con, db, chunk_id)
        if rows:
            text = " ".join(r["text"] for r in rows if r["text"]) or None
            stored = locators.loads(rows[0]["locator_json"])
            if stored:
                loc = stored
            if rows[0]["section"] and area == "grammar":
                loc.setdefault("title", rows[0]["section"])
            doc = {"title": rows[0]["title"], "canonical_url": rows[0]["canonical_url"]}
            source = source or _row_get(rows[0], "source_id")
            entry["document_id"] = _row_get(rows[0], "document_id")
    entry["source"] = source or _logical_source(area) or AREA_KIND[area]
    entry.update(_page_definition(text, entry_offset, entry_limit))
    senses, senses_total, senses_truncated, next_sense, glosses = ([], 0, False, None, [])
    if rows and area == "dict":
        senses, senses_total, senses_truncated, next_sense, glosses = _senses(
            con, db, rows, sense_offset, sense_limit, sense_chars,
            examples, examples_per_sense)
    if area == "grammar":
        # A grammar section is one chunk, so the section title is its one-liner.
        gloss = _norm_space(loc.get("title")) or None
        gloss_source = "title" if gloss else "none"
    else:
        gloss, gloss_source = _entry_gloss(glosses)
    entry["gloss"] = gloss
    entry["gloss_source"] = gloss_source
    entry["senses"] = senses
    entry["senses_total"] = senses_total
    entry["senses_truncated"] = senses_truncated
    entry["next_sense_offset"] = next_sense
    entry["locator"] = loc
    entry["citation"] = _cite(entry, doc)
    if seen is not None and text:
        signature = (entry["source"], entry["headword"],
                     hashlib.sha1(_norm_space(text).encode("utf-8")).hexdigest())
        if signature in seen:
            return None
        seen.add(signature)
    return entry


def _cite(entry, doc=None):
    tier, estimated = citation_policy.tier_for_source(entry["source"])
    if tier == "unknown":
        # The database names the edition ("lsj"); the policy names the logical
        # source ("dict-lsj"). Resolve the fallback through the policy instead
        # of hardcoding a catalogue name, so any deployment benefits.
        area = "grammar" if entry["locator"].get("scheme") == "grammar" else "dict"
        logical = _logical_source(area)
        if logical:
            tier, estimated = citation_policy.tier_for_source(logical)
    loc = entry["locator"]
    return {
        "scheme": loc.get("scheme"),
        "locator": loc,
        "label": locators.default_label(loc, doc),
        "url": locators.url(loc, doc),
        "tier": tier,
        "tier_estimated": estimated,
        "role": "cite",
        "policy_version": citation_policy.version(),
    }


def _headword_rows(con, db, keys, lang, limit):
    """Headword rows, one indexed equality per column and per key.

    The original `lower(headword) OR lower(lemma)` predicate scans all ~220k
    rows on every call (~30–50 ms on the real lexicon). Equality predicates let
    each column use its own index, and `INDEXED BY` names the index so SQLite
    does not pick its default `lang`-only scan on the lemma index. The
    case-insensitive pass is a real fallback: it runs only when the exact pass
    finds nothing and the expression indexes exist.
    """
    cap = max(1, min(int(limit), 50))
    indexes = _schema(con, db)["indexes"]
    rows = []
    seen = set()

    def fetch(column, value, index=None):
        hint = (" INDEXED BY %s" % index) if index in indexes else ""
        sql = "SELECT * FROM lexicon_headwords%s WHERE %s = ?" % (hint, column)
        params = [value]
        if lang:
            sql += " AND lang = ?"
            params.append(lang)
        sql += " ORDER BY headword LIMIT ?"
        return con.execute(sql, params + [cap]).fetchall()

    def add(new):
        for row in new:
            # alias headwords ("§212" and "smythp=212") point at the same
            # entry chunk, so dedupe by entry_id when the row carries one.
            entry_id = _row_get(row, "entry_id")
            key = (("entry", entry_id) if entry_id is not None
                   else ("row", row["lang"], row["headword"], row["pos"],
                         row["homonym"]))
            if key not in seen and len(rows) < cap:
                seen.add(key)
                rows.append(row)

    for key in keys:
        add(fetch("headword", key))
    if len(rows) < cap:
        for key in keys:
            add(fetch("lemma", key, "idx_lex_lemma"))
    if not rows:
        for key in keys:
            add(fetch("lower(headword)", key.lower(), "idx_lex_lower_head"))
        if len(rows) < cap:
            for key in keys:
                add(fetch("lower(lemma)", key.lower(), "idx_lex_lower_lemma"))
    return rows


#: Grammar-source prefixes for section queries. A&G (Latin) and Smyth (Greek)
#: both number their sections §1…; a bare §N therefore matches both and the
#: prefix picks one ("ag=419", "smyth=2297", "smythp=2297").
SECTION_PREFIX = (("ag=", "ag"), ("allen=", "ag"),
                  ("smyth=", "smyth"), ("smythp=", "smyth"))


def _section_query(form):
    """(keys, document filter) for a grammar query."""
    raw = str(form or "").strip()
    low = raw.lower()
    for prefix, doc in SECTION_PREFIX:
        if low.startswith(prefix):
            bare = raw.split("=", 1)[1].strip()
            digits = "".join(ch for ch in bare if ch.isdigit())
            keys = [raw]
            if digits:
                for candidate in ("§" + digits, "smythp=" + digits, digits):
                    if candidate not in keys:
                        keys.append(candidate)
            return keys, doc
    return _section_keys(raw), None


def lookup(form, lang=None, area="dict", view="student", limit=10, path=None,
           entry_offset=0, entry_limit=None, sense_offset=0, sense_limit=8,
           sense_chars=SENSE_CHARS, examples=False, examples_per_sense=2):
    """Headword rows for a surface form, with their entry body when present.

    `area` is "dict" or "grammar"; `form` is the headword for a dictionary and
    the section label ("§212", "212", "smythp=2297", "ag=419") for a grammar.
    A bare §N matches every grammar that has that number (A&G and Smyth share
    the numbering), each with its own citation; the prefix pins one document.

    `entry_offset` / `entry_limit` page the *entry body* (characters): a long
    LSJ entry (λόγος is ~24 KB) comes back as a window plus `next_offset`, so
    one tool result never has to carry the whole entry.

    `sense_offset` / `sense_limit` page the *sense list* instead (one TEI
    `<sense>` per chunk); `sense_chars` windows each sense body and
    `examples=True` adds the entry's `<cit>` examples when the database has
    them. Readers should prefer `senses` + `gloss`: the joined `definition`
    loses the sense boundaries a learner needs.
    """
    area = "grammar" if area == "grammar" else "dict"
    db = path or config.LEXICON_DB
    out = {"query": form, "area": area, "lang": lang, "available": available(db),
           "streams": list(citation_policy.streams_for(AREA_KIND[area])),
           "entries": [], "duplicates_hidden": 0, "reason": None}
    if not out["available"]:
        out["reason"] = "no_lexicon"
        return out
    if not str(form or "").strip():
        out["reason"] = "empty_query"
        return out

    db_path, con = _connect(db)
    try:
        if "lexicon_headwords" not in _tables(con, db_path):
            out["reason"] = "no_table"
            return out
        if area == "dict":
            keys, doc_filter = lemmas(form, lang), None
        else:
            keys, doc_filter = _section_query(form)
        cap = max(1, min(int(limit), 50))
        fetch_limit = 50 if doc_filter else cap
        rows = _headword_rows(con, db_path, keys, lang, fetch_limit)
        # Pinned document filters (`ag=212`) must be able to fall through to
        # their own document even when an earlier document's text coincides.
        seen = None if doc_filter else set()
        for row in rows:
            entry = _row_entry(con, db_path, row, area, entry_offset, entry_limit,
                               sense_offset, sense_limit, sense_chars,
                               examples, examples_per_sense, seen)
            if entry is None:            # a byte-identical copy of an earlier entry
                out["duplicates_hidden"] += 1
                continue
            if doc_filter and entry.get("document_id") != doc_filter:
                continue
            out["entries"].append(entry)
            if len(out["entries"]) >= cap:
                break
    finally:
        # the connection stays cached (see `reset`); nothing to close per call
        pass
    if not out["entries"]:
        out["reason"] = "not_found"
    return out


def _section_keys(form):
    """Accept "§212" and "212". `smythp=NNNN` is a *different* numbering, so it
    stays an exact key instead of being guessed into a section number."""
    raw = str(form or "").strip()
    if raw.lower().startswith("smythp="):
        bare = raw.split("=", 1)[1].strip()
        return [raw] + ([bare] if bare else [])
    digits = "".join(ch for ch in raw if ch.isdigit())
    keys = [raw]
    if digits:
        for candidate in ("§" + digits, digits):
            if candidate not in keys:
                keys.append(candidate)
    return keys
