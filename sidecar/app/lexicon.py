"""Dictionary / grammar lookup over `lexicon_headwords` (schema v2.2).

Two lookup shapes, both exact rather than vector:

  * dictionary — form → normalized key → headword row → the entry's sense
    chunks (`stream=definition`, one chunk per TEI `<sense>`, grouped by
    `entry_id`). A surface form is normalized in fixed stages, and every entry
    says which stage matched (`matched_by`): the raw headword, the folded
    lowercase form (with Latin J/I spellings), a simplemma lemma of the folded
    form, an enclitic-stripped stem, or a common-ending candidate. A pure
    cross-reference entry also carries a one-hop `cross_ref`.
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

from . import citation_policy, config, locators, textutil

try:                                    # optional: pip install simplemma
    import simplemma as _simplemma
except Exception:                       # pragma: no cover - depends on install
    _simplemma = None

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
    """Dictionary lookup keys for a surface form, in match-key order.

    The old helper mixed retrieval keys into the dictionary index; its
    4-character stems were what turned `Mūsa` into `mus` and `deum` into `de`
    (the retrieval channel in `lexical._lemma_keys` keeps them). Here the keys
    follow `lookup`: raw form, folded lowercase form, Latin J/I spellings,
    simplemma lemmas of the folded form and the common-ending candidates.
    """
    raw = str(form or "").strip()
    if not raw:
        return []
    folded = _fold(raw)
    language = _match_language(raw, lang)
    keys = [raw, folded]
    if language == "latin":
        keys += _j_variants(folded)
    for lemma in _lemma_forms(folded, raw, language):
        base = _fold(lemma)
        keys.append(base)
        if language == "latin":
            keys += _j_variants(base)
        elif lemma.lower() != base:
            keys.append(lemma.lower())
    if language == "latin":
        for key in _candidate_keys(folded):
            keys.append(key)
            keys += _j_variants(key)
    return list(dict.fromkeys(k for k in keys if k))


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


def _gloss_line(body, headword=""):
    """One-line gloss: a pure see-reference is kept whole, anything else trimmed.

    `_trim_gloss` cuts at the first citation marker and `_CITE` includes `v.`,
    which used to turn `ae, v. 1. Tros, A.` into just `ae`. Pure cross-reference
    glosses are therefore kept verbatim (still bounded by `GLOSS_MAX`) so the
    card reads where the entry points and `cross_ref` can be derived from it.
    """
    text = _norm_space(body)
    if _cross_ref_target(text, headword):
        return text.strip(" ,;:—–-")[:GLOSS_MAX]
    return _trim_gloss(body) or body[:GLOSS_MAX]


def _entry_gloss(glosses, headword=""):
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
        return _gloss_line(body, headword), source
    if not best:
        return None, "none"
    return _gloss_line(best[0], headword), best[1]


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
        gloss, gloss_source = _entry_gloss(glosses, row["headword"])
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


#: Latin endings that identify an inflected form and the citation form they
#: usually point at (`oris` → `ora`, `latio` → `latium`). Checked in order.
_CANDIDATES = (("is", "a"), ("o", "um"), ("ae", "a"), ("am", "a"),
               ("as", "a"), ("os", "us"))
#: Enclitics; the suffixes do not overlap, so a form is stripped once.
_ENCLITICS = ("que", "ve", "ne")
#: Words that merely end in a clitic-like syllable and must not be stripped:
#: `denique` is not `deni` + `-que`, `sine` is not `si` + `-ne`, `agone` is
#: not `ago` + `-ne`. Most short ones are already blocked by the stem-length
#: guard; these are the ones with a real 4+ letter stem (and the adverbs
#: `interne`/`superne`/`inferne`, whose stems are prepositions).
_ENCLITIC_WORDS = frozenset("""
    usque undique utique denique itaque plerique quisque quidque quaeque
    quodque cuiusque quibusque quicumque quaecumque quocumque quacumque
    quibuscumque utcumque quousque quoadusque quandocumque quandoque
    quomodocumque sine bene omne mane fine pane cane sane plane plene digne
    regne signe cygne ligne agone pone tene sperne sterne cerne discerne
    interne superne inferne externe anne nonne nave grave breve leve suave
    salve solve volve valve
""".split())
_VOWELS = "aeiouy"
_GREEK = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff]")


def _fold(value):
    """Case- and accent-insensitive key (`Mūsa` and `musa` → `musa`)."""
    return textutil.fold_diacritics(str(value or "")).lower()


def _match_language(form, lang):
    """The language a dictionary form is treated as: "latin" or "greek"."""
    if lang in ("latin", "greek"):
        return lang
    if lang:                            # an explicit other language: no Latin/Greek logic
        return ""
    return "greek" if _GREEK.search(str(form or "")) else "latin"


def _j_variants(key):
    """Alternative J/I spellings of a folded Latin key, in lookup order.

    L&S prints consonantal i as `j` (`Juno`, `Juppiter`, `Jovis`, `jam`,
    `ejus`, `major`); modern editions and the lesson texts print `Iūnō`,
    `Iuppiter`, `Iovis`, `iam`, `eius`, `maior`. Leading i/j is swapped, j is
    read back as i, consonantal i between vowels becomes j, and i before u
    after a consonant becomes j (`coniunx`, `iniuria`). That last rule also
    over-generates for words like `Iulius` (`juljus`) and `iudicium`
    (`judicjum`), which is why the real spellings are tried first.
    """
    if not key:
        return []
    out = []
    if key[0] == "i" and len(key) > 1 and key[1] in _VOWELS:
        out.append("j" + key[1:])
    if "j" in key:
        out.append(key.replace("j", "i"))
    between = list(key)
    for i in range(1, len(key) - 1):
        if key[i] == "i" and key[i - 1] in _VOWELS and key[i + 1] in _VOWELS:
            between[i] = "j"
    if "".join(between) != key:
        out.append("".join(between))
    after = list(key)
    for i in range(1, len(key) - 1):
        if key[i] == "i" and key[i - 1] not in _VOWELS and key[i + 1] == "u":
            after[i] = "j"
    if "".join(after) != key:
        out.append("".join(after))
    return [variant for variant in dict.fromkeys(out)
            if variant and variant != key]


def _candidate_keys(folded):
    """Citation-form guesses from common Latin endings (folded lowercase)."""
    out = []
    for suffix, ending in _CANDIDATES:
        if folded.endswith(suffix):
            stem = folded[:-len(suffix)]
            if len(stem) >= 2:
                key = stem + ending
                if key not in out:
                    out.append(key)
    return out


def _enclitic_stems(folded):
    """Folded stems left after stripping -que / -ve / -ne (stem ≥ 4 chars)."""
    if folded in _ENCLITIC_WORDS:
        return []
    out = []
    for suffix in _ENCLITICS:
        if folded.endswith(suffix):
            stem = folded[:-len(suffix)]
            if len(stem) >= 4 and stem not in out:
                out.append(stem)
    return out


def _lemma_forms(folded, raw, language):
    """simplemma lemmas for a query, in lookup order.

    Latin (`la`) wants lowercase without macrons, so only the folded form is
    lemmatized (`canō` → `cano` → `canus`, `Sāturnia` → `saturnia` →
    `Saturnius`). Greek (`grc`) wants its accents: the folded form still finds
    some lemmas, the lowercased original finds the rest (`μῆνιν` → `μῆνις`,
    `ἀνδρός` → `ἀνήρ`), so both are tried, accents first.
    """
    if _simplemma is None or language not in ("latin", "greek"):
        return []
    code = "grc" if language == "greek" else "la"
    sources = [folded]
    if language == "greek":
        low = str(raw or "").strip().lower()
        if low and low != folded:
            sources.insert(0, low)
    out = []
    for source in sources:
        try:
            lemma = _simplemma.lemmatize(source, lang=code)
        except Exception:               # a bad language or model must not break lookup
            continue
        if lemma and str(lemma) not in out:
            out.append(str(lemma))
    return out


def _lemma_query_keys(lemmas, language):
    """`lower(headword)` keys for each lemma, with Latin J/I spellings."""
    keys = []
    for lemma in lemmas:
        base = _fold(lemma)
        candidates = [base]
        if language == "latin":
            candidates += _j_variants(base)
        else:
            plain = lemma.lower()
            if plain != base:
                candidates.append(plain)
        for key in candidates:
            if key and key not in keys:
                keys.append(key)
    return keys


#: Cross-reference glosses. The target after `v.`/`from` is a citation form;
#: everything around it has to read like morphology or a reference tail, or
#: the gloss is a definition that merely mentions a word and is left alone.
_XREF_WORD = ("[A-Za-z\u00c0-\u024f\u0370-\u03ff\u1f00-\u1fff\u1e00-\u1eff]+")
_XREF_V = re.compile(
    r"(?<![A-Za-z])[vV]\.\s+(?:(?:[IVXLC]+|\d+)\s*\.?\s+)?(%s)(.*)$" % _XREF_WORD,
    re.IGNORECASE)
_XREF_FROM = re.compile(
    r"\bfrom\s+(?:(?:[IVXLC]+|\d+)\s*\.?\s+)?(%s)(.*)$" % _XREF_WORD,
    re.IGNORECASE)
#: Morphology abbreviations and pointer words that may surround a target.
_XREF_WORDS = frozenset("""
    a ae am as e em es i is o os u um us arum orum ibus ii iis onis entis
    antis atis itis ntis ns nt ans ens pl sing nom gen dat acc abl voc
    adv advv conj prep interj subst adj pron num part partic p pp pa perf sup
    act pass dep neutr tr intr freq inch inchoat sync contr etc and or for q v
    cf id ib sq foll art preced word words the under sub to of from better
    also more properly as in by with form forms used only sometimes later late
    old poet plur imp ind subj opt inf ger supine new first second third fourth
    fifth latin greek roman epic comic rare rarely usually chiefly mostly esp
    especially same name noun verb adjective adverb participle gerund gerundive
    passive active deponent neuter feminine masculine common plural singular
    case stem root kindred cognate compare see fin init med loc dim sc
    rib edd sch schol comm vahl weil lips wagner heyne conington nettleship
    serv
""".split())
#: Tokens after `v.` that mean it is the verb abbreviation (`v. n.`, `v. a.`,
#: `v. freq.`) or an English pointer (`v. the foll.`), not a citation form.
#: Latin words (`ab`, `ad`, `de`, `ex`, `quis`, `ago`, …) are deliberately
#: absent: `prep.=ab, v. ab.` is a real cross-reference.
_XREF_TARGET_SKIP = frozenset("""
    a an the this that these those his her its their our your my one two any
    all some such other same and or but nor for to of from with by as in on at
    it he she they we you i n m f c s x l q v cf id ib sq etc foll art preced
    word words below above under sub infra supra ante post see compare
    part partic p pp pa perf sup act pass dep neutr tr intr freq inch inchoat
    sync contr adv advv conj prep interj subst adj pron num plur sing nom gen
    dat acc abl voc imp ind subj opt inf ger supine new first second third
    fourth fifth name noun verb adjective adverb participle gerund gerundive
    passive active deponent neuter feminine masculine common plural singular
    case stem root kindred cognate properly better also more only sometimes
    usually rarely chiefly mostly esp especially
""".split())
_ROMAN = frozenset("""
    i ii iii iv v vi vii viii ix x xi xii xiii xiv xv xvi xvii xviii xix xx
    xxi xxii
""".split())


def _xref_tokens(text):
    return re.findall(_XREF_WORD, text or "")


def _xref_token_ok(token, allowed, headword=""):
    """Whether a gloss token can belong to a cross-reference note."""
    if len(token) <= 2:
        return True
    low = token.lower()
    if low in allowed:
        return True
    if any(ord(ch) > 127 for ch in token):      # accented Latin / Greek word
        return True
    if token[0].isupper():                      # name, author, title, Roman numeral
        return True
    if headword and low in headword:            # the headword's own stem
        return True
    return False


def _xref_prefix_ok(prefix, headword=""):
    """The text before `v.`/`from`: morphology notes only, never a definition."""
    return all(_xref_token_ok(token, _XREF_WORDS, headword)
               for token in _xref_tokens(prefix))


def _xref_rest_ok(rest):
    """The text after the target: a reference tail, not the sense's wording."""
    previous = ""
    for token in _xref_tokens(rest):
        low = token.lower()
        if (len(token) <= 2 or low in _XREF_WORDS or token[0].isupper()
                or any(ord(ch) > 127 for ch in token)):
            previous = low
            continue
        # `v. X, and from Y`, `v. X; v. Y`, `v. X, q. v.`: another citation
        # form right after a pointer is part of the reference, not a gloss.
        if previous in ("from", "v", "cf", "q"):
            previous = low
            continue
        return False
    return True


def _xref_target_ok(target):
    low = target.lower()
    if len(target) < 2 or low in _XREF_TARGET_SKIP or low in _ROMAN:
        return False
    return True


def _cross_ref_target(gloss, headword=""):
    """The citation form a pure cross-reference gloss points at, else None.

    Only a gloss that is entirely a see-reference qualifies: `v. 1. quis.`,
    `ae, v. 1. Tros, A.`, `Sātur-nĭus, ii, v. Saturnus, A.`, `a, um, Part.,
    from laedo.`, `Part. and P. a., from doleo.` — morphology notes plus a
    `v.`/`from` pointer. A definition that merely mentions a word
    (`v. n. cado, to fall…`, `a legal assistant, … v. advoco fin.`) is left
    alone: `v.` there is the verb abbreviation or a trailing aside.
    """
    text = _norm_space(gloss)
    if not text or len(text) > 160:
        return None
    for pattern in (_XREF_V, _XREF_FROM):
        for match in pattern.finditer(text):
            prefix = text[:match.start()]
            if prefix.rstrip().endswith(("s.", "S.")):
                continue                 # `s. v. X` is "sub voce X", not "see X"
            target, rest = match.group(1), match.group(2)
            if not _xref_target_ok(target):
                continue
            if not _xref_prefix_ok(prefix, headword):
                continue
            if not _xref_rest_ok(rest):
                continue
            return target
    return None


def _same_entry(a, b):
    """Whether two entry dicts are the same row (by entry id, else identity)."""
    if a.get("entry_id") is not None and b.get("entry_id") is not None:
        return a["entry_id"] == b["entry_id"]
    return ((a.get("headword"), a.get("homonym"), a.get("source"))
            == (b.get("headword"), b.get("homonym"), b.get("source")))


def _cross_ref_for(con, db, entry, lang, depth=0):
    """Resolve one hop of a pure cross-reference; returns a dict or None.

    The target is normalized with the same stages as the main query (so
    `v. Iūnō` finds `Juno`, `v. 1. Tros` finds `Tros`). The target entry is
    built without cross-reference resolution and the depth guard refuses a
    second hop, so a `v. A` → `v. B` chain stays one hop and a self-reference
    (`v. <own headword>`) cannot recurse.
    """
    if depth > 0 or not entry.get("gloss"):
        return None
    target = _cross_ref_target(entry["gloss"], entry.get("headword") or "")
    if not target:
        return None
    target_fold = _fold(target)
    self_seen = False
    for row, _matched_by in _dict_matches(con, db, target, lang, 3):
        other = _row_entry(con, db, row, "dict")
        if other is None:
            continue
        if _same_entry(entry, other):
            self_seen = True
            continue
        if self_seen and _fold(other.get("headword")) != target_fold:
            # after a self-reference only another homonym of the target
            # spelling is the target, never a candidate pulled in by the
            # later matching stages
            continue
        return {"headword": other["headword"],
                "gloss": other.get("gloss") or ""}
    return None


def _row_identity(row):
    """Dedupe key: entries are entries; alias headwords share `entry_id`."""
    entry_id = _row_get(row, "entry_id")
    if entry_id is not None:
        return ("entry", entry_id)
    return ("row", row["lang"], row["headword"], row["pos"], row["homonym"])


def _fetch_rows(con, db, column, value, lang, cap, index=None):
    """Rows where `column = value`, capped, exact-case spelling first.

    The original `lower(headword) OR lower(lemma)` predicate scanned all ~220k
    rows on every call (~30–50 ms on the real lexicon). Equality predicates let
    each column use its own index, and `INDEXED BY` names the index so SQLite
    does not pick its default `lang`-only scan on the lemma index.

    A row whose spelling equals the lookup key comes before case variants:
    `ora` (the common noun) before `Ora` (the proper name), `mus` before `Mus`.
    """
    indexes = _schema(con, db)["indexes"]
    hint = (" INDEXED BY %s" % index) if index in indexes else ""
    sql = "SELECT * FROM lexicon_headwords%s WHERE %s = ?" % (hint, column)
    params = [value]
    if lang:
        sql += " AND lang = ?"
        params.append(lang)
    sql += " ORDER BY (headword = ?) DESC, headword, homonym LIMIT ?"
    params.extend([value, cap])
    return con.execute(sql, params).fetchall()


def _headword_rows(con, db, keys, lang, limit):
    """Grammar rows for ordered keys, with `matched_by`, capped and deduped.

    Exact `headword`/`lemma` equality first; the case-insensitive pass is a
    real fallback and runs only when the exact pass found nothing and the
    expression indexes exist.
    """
    cap = max(1, min(int(limit), 50))
    rows = []
    seen = set()

    def add(new, matched_by):
        for row in new:
            if len(rows) >= cap:
                return
            key = _row_identity(row)
            if key not in seen:
                seen.add(key)
                rows.append((row, matched_by))

    for key in keys:
        add(_fetch_rows(con, db, "headword", key, lang, cap), "exact")
    if len(rows) < cap:
        for key in keys:
            add(_fetch_rows(con, db, "lemma", key, lang, cap, "idx_lex_lemma"),
                "exact")
    if not rows:
        for key in keys:
            add(_fetch_rows(con, db, "lower(headword)", key.lower(), lang, cap,
                            "idx_lex_lower_head"), "folded")
        if len(rows) < cap:
            for key in keys:
                add(_fetch_rows(con, db, "lower(lemma)", key.lower(), lang, cap,
                                "idx_lex_lower_lemma"), "folded")
    return rows


def _dict_matches(con, db, form, lang, limit):
    """Dictionary rows in match-key order, each tagged with `matched_by`.

    Stages, in order: exact headword; folded/lowercased headword (plus Latin
    J/I spellings); simplemma lemma of the folded form; enclitic-stripped stem
    (only when the first three found nothing); common-ending candidates.
    Rows are deduped by entry and capped, so a candidate only appears after
    the lemma it competes with (`oris` → `auris`, then `ora`).
    """
    cap = max(1, min(int(limit), 50))
    raw = str(form or "").strip()
    folded = _fold(raw)
    language = _match_language(raw, lang)
    latin = language == "latin"
    rows = []
    seen = set()

    def add(new, matched_by):
        for row in new:
            if len(rows) >= cap:
                return
            key = _row_identity(row)
            if key not in seen:
                seen.add(key)
                rows.append((row, matched_by))

    def lower_head(keys, matched_by):
        for key in keys:
            if len(rows) >= cap:
                return
            add(_fetch_rows(con, db, "lower(headword)", key, lang, cap,
                            "idx_lex_lower_head"), matched_by)

    def lemma_stage(base, raw_form, matched_by):
        if len(rows) >= cap:
            return
        keys = _lemma_query_keys(_lemma_forms(base, raw_form, language),
                                 language)
        if not keys:
            return
        before = len(rows)
        lower_head(keys, matched_by)
        if len(rows) == before:
            # A dictionary can spell a variant as the headword and keep the
            # citation form in `lemma`; the expression index keeps this cheap.
            for key in keys:
                if len(rows) >= cap:
                    return
                add(_fetch_rows(con, db, "lower(lemma)", key, lang, cap,
                                "idx_lex_lower_lemma"), matched_by)

    # 1. the raw form, exactly (Greek with accents, or an exact Latin entry)
    if raw:
        add(_fetch_rows(con, db, "headword", raw, lang, cap), "exact")

    # 2. folded + lowercased, then Latin J/I spellings
    if len(rows) < cap and folded:
        add(_fetch_rows(con, db, "lower(headword)", folded, lang, cap,
                        "idx_lex_lower_head"), "folded")
        if latin:
            for variant in _j_variants(folded):
                if len(rows) >= cap:
                    break
                add(_fetch_rows(con, db, "lower(headword)", variant, lang, cap,
                                "idx_lex_lower_head"), "j_variant")

    # 3. simplemma lemma of the folded form
    if len(rows) < cap and folded:
        lemma_stage(folded, raw, "lemma")

    # 4. enclitics: only when 1–3 found nothing, then 2–3 again on the stem
    if not rows and latin and folded:
        for stem in _enclitic_stems(folded):
            add(_fetch_rows(con, db, "lower(headword)", stem, lang, cap,
                            "idx_lex_lower_head"), "enclitic")
            for variant in _j_variants(stem):
                if len(rows) >= cap:
                    break
                add(_fetch_rows(con, db, "lower(headword)", variant, lang, cap,
                                "idx_lex_lower_head"), "enclitic")
            lemma_stage(stem, stem, "enclitic")
            if rows:
                break

    # 5. morphological candidates, after the lemma stage
    if latin and folded and len(rows) < cap:
        for key in _candidate_keys(folded):
            lower_head([key] + _j_variants(key), "candidate")
            if len(rows) >= cap:
                break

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

    Every entry carries `matched_by` ("exact", "folded", "j_variant", "lemma",
    "enclitic" or "candidate"): which normalization stage found the headword.
    A dictionary entry whose one-line gloss is purely a see-reference also
    carries `cross_ref` — the target's `headword` and `gloss`, resolved one
    hop with the same normalization (`laesō` → `laesus` → `laedo`); the
    entry's own `gloss` is never replaced.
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
        cap = max(1, min(int(limit), 50))
        if area == "dict":
            matches = _dict_matches(con, db_path, form, lang, cap)
            doc_filter = None
        else:
            keys, doc_filter = _section_query(form)
            fetch_limit = 50 if doc_filter else cap
            matches = _headword_rows(con, db_path, keys, lang, fetch_limit)
        # Pinned document filters (`ag=212`) must be able to fall through to
        # their own document even when an earlier document's text coincides.
        seen = None if doc_filter else set()
        for row, matched_by in matches:
            entry = _row_entry(con, db_path, row, area, entry_offset, entry_limit,
                               sense_offset, sense_limit, sense_chars,
                               examples, examples_per_sense, seen)
            if entry is None:            # a byte-identical copy of an earlier entry
                out["duplicates_hidden"] += 1
                continue
            if doc_filter and entry.get("document_id") != doc_filter:
                continue
            entry["matched_by"] = matched_by
            if area == "dict":
                cross = _cross_ref_for(con, db_path, entry, lang)
                if cross:
                    entry["cross_ref"] = cross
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
