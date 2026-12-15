// Contract tests for the client console: slot shape and the lexicon card.
// The bundle evaluates through window.__ModuleLoader__, so the test loads
// client.js with a stub loader and a stub React (no DOM needed).
import assert from 'node:assert/strict';
import { test } from 'node:test';

let factory = null;
const slotted = [];

globalThis.window = {
  __ModuleLoader__: { load(spec) { factory = spec.factory; } },
  addEventListener() {},
  removeEventListener() {},
  dispatchEvent() {},
};
globalThis.document = { hidden: false, addEventListener() {}, removeEventListener() {} };
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.CustomEvent = class CustomEvent {
  constructor(type, init) { this.type = type; this.detail = init && init.detail; }
};

const React = {
  useState(init) { return [init, () => {}]; },
  useEffect(fn) { fn(); return undefined; },
  useRef(init) { return { current: init }; },
  useMemo(fn) { return fn(); },
  useCallback(fn) { return fn; },
  createElement(type, props, ...children) {
    return { type, props: props || {}, children };
  },
};

await import('../client.js');
const app = factory((name) => (name === 'react' ? React : undefined));

function texts(node, out = []) {
  if (node == null || typeof node === 'boolean') return out;
  if (typeof node === 'string' || typeof node === 'number') {
    out.push(String(node));
    return out;
  }
  if (Array.isArray(node)) {
    node.forEach((n) => texts(n, out));
    return out;
  }
  (node.children || []).forEach((n) => texts(n, out));
  return out;
}

test('the module exposes slots and registers the four views', () => {
  assert.deepEqual(app.inject, ['slots']);
  const ctx = {
    slots: {
      inject(name, fn) { fn(); },
      register(spec, component) { slotted.push({ spec, component }); },
    },
  };
  app.apply(ctx);
  const ids = slotted.map((row) => row.spec.id).sort();
  assert.deepEqual(ids, [
    'socratic-lexicon', 'socratic-panel', 'socratic-policy', 'socratic-turn-citations',
  ]);
  for (const row of slotted) {
    assert.equal(typeof row.component, 'function', row.spec.id);
  }
  const lexicon = slotted.find((row) => row.spec.id === 'socratic-lexicon');
  assert.equal(lexicon.spec.order, 220);
});

test('the lexicon card renders closed by default', () => {
  const lexicon = slotted.find((row) => row.spec.id === 'socratic-lexicon').component;
  const text = texts(lexicon({})).join(' ');
  assert.ok(text.includes('词条'), 'missing chip');
  assert.ok(text.includes('查词'), 'missing hint');
});

test('the panel and policy cards render their closed chips', () => {
  const panel = slotted.find((row) => row.spec.id === 'socratic-panel').component;
  const policy = slotted.find((row) => row.spec.id === 'socratic-policy').component;
  assert.ok(texts(panel({})).join(' ').includes('教学台'));
  assert.ok(texts(policy({})).join(' ').includes('策略'));
});

test('the turn tail renders nothing without citations', () => {
  const turn = slotted.find((row) => row.spec.id === 'socratic-turn-citations').component;
  assert.equal(turn({}), null);
});

test('only dictionary and grammar citations offer the word-card jump', () => {
  const { lexiconQueryFor } = app.__test;
  assert.equal(lexiconQueryFor({ scheme: null, locator: 'book p.18' }), '');
  assert.equal(lexiconQueryFor({ scheme: 'page', locator: 'book p.18' }), '');
  assert.equal(lexiconQueryFor({}), '');
  assert.equal(lexiconQueryFor({ scheme: 'dict', locator: 'arma · s.I' }), 'arma');
  assert.equal(
    lexiconQueryFor({ scheme: 'grammar', locator: '§419 ABLATIVE ABSOLUTE' }),
    '§419',
  );
});

test('senseLines turns the sense layer into indented display rows', () => {
  const { senseLines } = app.__test;
  const long = 'x'.repeat(200);
  const lines = senseLines({
    senses: [
      { n: 'I', level: 1, gloss: 'defensive armour', text: 'ignored', text_chars: 242 },
      { n: 'A. 1.', level: 3, gloss: null, text: long, text_chars: 512 },
      { n: null, level: null, text: 'short sense', text_chars: 11 },
    ],
  });
  assert.equal(lines.length, 3);
  assert.deepEqual(lines[0], {
    n: 'I', level: 1, indent: 0, line: 'defensive armour', chars: 242,
  });
  assert.equal(lines[1].indent, 24, 'level 3 sits two 12px steps in');
  assert.equal(lines[1].line.length, 120, 'falls back to a 120-char text head');
  assert.equal(lines[1].line, long.slice(0, 120));
  assert.equal(lines[1].chars, 512);
  assert.equal(lines[2].indent, 0, 'missing level behaves like level 1');
  assert.equal(lines[2].line, 'short sense');
});

test('senseLines returns [] without a sense layer (old sidecar / grammar)', () => {
  const { senseLines } = app.__test;
  assert.deepEqual(senseLines({ senses: [] }), []);
  assert.deepEqual(senseLines({}), []);
  assert.deepEqual(senseLines({ definition: 'raw legacy text only' }), []);
  assert.deepEqual(senseLines(null), []);
});

test('entryHeadline prefers gloss and falls back to the definition head', () => {
  const { entryHeadline } = app.__test;
  const rich = entryHeadline({
    headword: 'arma', pos: 'n.', homonym: 0,
    gloss: 'defensive armour', gloss_source: 'tei',
    definition: 'gen. plur. Cic. Or. ...',
  });
  assert.equal(rich.headword, 'arma');
  assert.equal(rich.pos, 'n.');
  assert.equal(rich.homonym, 0);
  assert.equal(rich.gloss, 'defensive armour');
  assert.equal(rich.glossSource, 'tei');
  assert.equal(rich.fallbackText, 'gen. plur. Cic. Or. ...');

  const long = 'y'.repeat(200);
  const old = entryHeadline({ headword: 'in', definition: long });
  assert.equal(old.gloss, null, 'old responses have no gloss');
  assert.equal(old.fallbackText, long.slice(0, 80));
  assert.equal(old.fallbackText.length, 80);

  const empty = entryHeadline({ headword: 'sine' });
  assert.equal(empty.gloss, null);
  assert.equal(empty.fallbackText, '');
  assert.equal(entryHeadline({}).headword, '');
});

test('crossRefLine renders the see-also row and tolerates old sidecars', () => {
  const { crossRefLine } = app.__test;
  // Old sidecars have no cross_ref at all: render nothing rather than "参见： — ".
  assert.equal(crossRefLine({ headword: 'laesus', gloss: 'part. of laedo' }), null);
  assert.equal(crossRefLine(null), null);
  assert.equal(crossRefLine({ cross_ref: null }), null);
  assert.equal(crossRefLine({ cross_ref: {} }), null, 'a ref without a headword is useless');
  assert.equal(crossRefLine({ cross_ref: { headword: '  ' } }), null);

  const full = crossRefLine({ cross_ref: { headword: 'laedo', gloss: 'to hurt, wound' } });
  assert.deepEqual(full, {
    headword: 'laedo',
    gloss: 'to hurt, wound',
    text: '参见：laedo — to hurt, wound',
  });
  const bare = crossRefLine({ cross_ref: { headword: 'quis' } });
  assert.equal(bare.text, '参见：quis', 'missing gloss degrades to the headword alone');
});
