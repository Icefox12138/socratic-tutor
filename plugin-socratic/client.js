window.__ModuleLoader__.load({
  id: 'dsh-socratic',
  factory(require) {
    const React = require('react');
    const h = React.createElement;

    // Fixed overlays must live outside the docked composer (its container is a
    // containing block, so a position:fixed child can be clipped). ReactDOM is
    // normally in the host module table; when it is not, fall back to inlining
    // the overlay so the console still works instead of throwing at load time.
    let createPortal = null;
    try {
      createPortal = (require('react-dom') || {}).createPortal || null;
    } catch (e) {
      createPortal = null;
    }

    function Overlay(props) {
      return createPortal ? createPortal(props.children, document.body) : props.children;
    }

    // Jump to the lexicon card from any citation row. "§419 ABLATIVE ABSOLUTE"
    // is a grammar section; "λόγος · s.I" is a headword. The card decides
    // whether the section actually exists.
    function openLexicon(locator) {
      const text = String(locator || '').trim();
      if (!text) return;
      const grammar = /^§/.test(text);
      const q = grammar ? text.split(/\s+/)[0] : text.split(' · ')[0];
      try {
        window.dispatchEvent(new CustomEvent('socratic-lexicon', {
          detail: { q, area: grammar ? 'grammar' : 'dict' },
        }));
      } catch (e) { /* no window: nothing to jump to */ }
    }

    // A citation row can open the word card only when the citation IS a
    // dictionary or grammar locator ("arma · s.I", "§419 ABLATIVE ABSOLUTE").
    // Page citations ("book p.18") have their own page-image link; feeding that
    // book name into the lookup box only produced "not found" noise.
    function lexiconQueryFor(citation) {
      if (!citation) return '';
      const scheme = String(citation.scheme || '');
      if (scheme !== 'dict' && scheme !== 'grammar') return '';
      const locator = String(citation.locator || '').trim();
      if (!locator) return '';
      return locator.split(' · ')[0].split(/\s+/)[0].trim();
    }

    // Pure view-model for a lexicon entry. The card can only render its closed
    // chip under the stub React used by tests, so the headline text is computed
    // here and asserted directly. `gloss` is the new one-line readable
    // definition (API v1.1); old sidecars only send the raw `definition`, which
    // degrades to its first 80 characters.
    function entryHeadline(entry) {
      const e = entry || {};
      const definition = typeof e.definition === 'string' ? e.definition : '';
      const gloss = typeof e.gloss === 'string' && e.gloss.trim() ? e.gloss : null;
      return {
        headword: e.headword == null ? '' : String(e.headword),
        pos: e.pos == null ? '' : String(e.pos),
        homonym: e.homonym == null ? null : e.homonym,
        gloss,
        glossSource: e.gloss_source || null,
        fallbackText: definition ? definition.slice(0, 80) : '',
      };
    }

    // cross_ref is the one-hop "see also" target for a dictionary entry whose
    // own gloss is only a reference ("v. 1. quis", "from laedo"). Old sidecars
    // omit the field, so no row is rendered; a ref without a headword is
    // useless and likewise ignored. The row stays clickable as a whole so the
    // target headword can be looked up again with one click (query is set too).
    function crossRefLine(entry) {
      const ref = entry && entry.cross_ref;
      if (!ref || typeof ref !== 'object') return null;
      const headword = ref.headword == null ? '' : String(ref.headword).trim();
      if (!headword) return null;
      const gloss = ref.gloss == null ? '' : String(ref.gloss).trim();
      return {
        headword,
        gloss,
        text: '参见：' + headword + (gloss ? ' — ' + gloss : ''),
      };
    }

    // Sense rows: `n` is the printed number, `level` drives the 12px/level
    // indent, `line` is what the row shows (gloss, else the first 120 chars of
    // the sense text), `chars` is the full sense length for the "共 N 字" hint.
    function senseLines(entry) {
      const senses = (entry && Array.isArray(entry.senses)) ? entry.senses : [];
      return senses.map((raw) => {
        const s = raw || {};
        const level = typeof s.level === 'number' ? s.level : null;
        const text = typeof s.text === 'string' ? s.text : '';
        const gloss = typeof s.gloss === 'string' && s.gloss.trim() ? s.gloss : '';
        return {
          n: s.n == null ? null : String(s.n),
          level,
          indent: Math.max(0, (level || 1) - 1) * 12,
          line: gloss || text.slice(0, 120),
          chars: typeof s.text_chars === 'number' ? s.text_chars : text.length,
        };
      });
    }

    function useSocratic(sessionId, open) {
      const [state, setState] = React.useState(null);
      const [citations, setCitations] = React.useState([]);
      const [error, setError] = React.useState('');
      const misses = React.useRef(0);
      React.useEffect(() => {
        if (!open || !sessionId) return undefined;
        let alive = true;
        const base = localStorage.getItem('socratic_sidecar') || 'http://127.0.0.1:8765';
        // 404 是正常答案（sidecar 还没有这个会话的状态）；其余非 ok 才算该端点失败。
        const getJson = async (url) => {
          const res = await fetch(url, { cache: 'no-store' });
          if (res.status === 404) return { notFound: true };
          if (!res.ok) throw new Error('HTTP ' + res.status);
          return res.json();
        };
        const load = async () => {
          // 两个端点各自成败：一个失败不该把另一个的结果也丢掉。
          const [s, c] = await Promise.allSettled([
            getJson(base + '/v1/state/' + encodeURIComponent(sessionId)),
            getJson(base + '/v1/citations/' + encodeURIComponent(sessionId) + '?limit=8'),
          ]);
          if (!alive) return;
          if (s.status === 'fulfilled') setState(s.value.notFound ? null : s.value);
          if (c.status === 'fulfilled') setCitations((c.value && c.value.citations) || []);
          const failed = [s, c].filter((r) => r.status === 'rejected');
          if (!failed.length) { misses.current = 0; setError(''); return; }
          // 偶发一次多半是连接层的瞬断；连续两次才提示，且保留上一次数据。
          misses.current += 1;
          if (misses.current >= 2) {
            const why = failed[0].reason;
            const name = (why && why.name) || 'Error';
            const text = (why && why.message) || String(why);
            const where = (typeof location !== 'undefined' ? location.origin : '?') + ' → ' + base;
            setError(name + ': ' + text
              + '（已连续 ' + misses.current + ' 次；' + where + '）');
          }
        };
        const tick = () => {
          // 后台标签页不必轮询；回到前台会立刻补一次。
          if (typeof document !== 'undefined' && document.hidden) return;
          load();
        };
        load();
        const timer = setInterval(tick, 15000);
        const onVisible = () => { if (!document.hidden) load(); };
        document.addEventListener('visibilitychange', onVisible);
        return () => {
          alive = false;
          clearInterval(timer);
          document.removeEventListener('visibilitychange', onVisible);
        };
      }, [sessionId, open]);
      return { state, citations, error };
    }

    function Panel(props) {
      const hookId = props.useSession
        ? props.useSession((s) => s && (s.id || s.sessionId))
        : undefined;
      const sessionId = props.sessionId || hookId
        || (typeof localStorage !== 'undefined' ? localStorage.getItem('socratic_session') : '')
        || '';
      const [open, setOpen] = React.useState(false);
      const [img, setImg] = React.useState('');
      const { state, citations, error } = useSocratic(sessionId, open);
      const base = (typeof localStorage !== 'undefined' && localStorage.getItem('socratic_sidecar'))
        || 'http://127.0.0.1:8765';
      const st = state && state.state ? state.state : null;
      const level = st ? (st.mastery < 0.35 ? '未掌握' : st.mastery <= 0.75 ? '在学' : '已掌握') : '—';

      const chip = {
        display: 'inline-flex', alignItems: 'center', gap: 6,
        border: '1px solid rgba(127,127,127,.35)', borderRadius: 8,
        padding: '4px 8px', fontSize: 12, cursor: 'pointer',
        background: 'rgba(127,127,127,.06)', color: 'inherit',
      };
      const box = {
        marginTop: 6, border: '1px solid rgba(127,127,127,.3)', borderRadius: 10,
        padding: 10, fontSize: 12, background: 'rgba(127,127,127,.04)',
        maxHeight: 300, overflow: 'auto',
      };
      const row = { display: 'flex', justifyContent: 'space-between', gap: 8, margin: '2px 0' };
      const link = { color: 'inherit', textDecoration: 'underline', cursor: 'pointer' };

      // Same badges as the turn card; NULL means "not recorded", so render nothing.
      const badge = (text, color, title) => h('span', {
        style: { marginLeft: 6, fontSize: 10, lineHeight: '16px', padding: '0 5px',
          borderRadius: 6, border: '1px solid ' + color, color: color },
        title,
      }, text);
      const tierBadge = (c) => {
        const tier = c.tier || null;
        if (!tier) return null;
        const est = c.tier_estimated === 1 || c.tier_estimated === true;
        const color = { A: '#12b76a', B: '#2e90fa', C: '#f79009', D: '#98a2b3' }[tier]
          || '#98a2b3';
        return badge(tier + (est ? '*' : ''), color,
          est ? '层级为粗判：库内没有校对层元数据' : '层级来自引用策略');
      };
      const roleBadge = (c) => {
        const role = c.role_in_answer || null;
        if (!role) return null;
        return badge(role === 'anchor' ? '锚点' : '佐证',
          role === 'anchor' ? '#6941c6' : '#667085',
          role === 'anchor' ? '本轮该来源是锚点：据此翻页核对'
            : '旁证来源，不占锚点席位');
      };

      return h('div', { style: { margin: '4px 0' } },
        h('div', { style: { display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' } },
          h('button', { style: chip, onClick: () => setOpen(!open), title: '苏格拉底教学台' },
            '教学台', st ? ' · ' + st.phase : '', open ? ' ▾' : ' ▸'),
          h('span', { style: { fontSize: 11, opacity: 0.65 } },
            '引用卡 / 提示级别 / 页图'),
        ),
        open && h('div', { style: box },
          error && h('div', { style: { color: '#b42318' } }, 'sidecar: ' + error),
          !sessionId && h('div', { style: { opacity: 0.7 } }, '当前会话没有 sessionId，无法读取状态。'),
          sessionId && !st && !error && h('div', { style: { opacity: 0.7 } },
            'sidecar 里还没有这个会话的状态；先让导师调用 socratic_init。'),
          st && h('div', null,
            h('div', { style: row }, h('span', null, '阶段'), h('b', null, st.phase)),
            h('div', { style: row }, h('span', null, '概念'), h('b', null, st.concept || '未设定')),
            h('div', { style: row }, h('span', null, '提示'), h('b', null, 'L' + (st.hint_level || 0))),
            h('div', { style: row }, h('span', null, '尝试/连对'),
              h('b', null, (st.attempts || 0) + ' / ' + (st.correct_streak || 0))),
            h('div', { style: row }, h('span', null, '掌握'), h('b', null, level)),
          ),
          h('div', { style: { marginTop: 8, fontWeight: 600 } }, '最近引用'),
          !citations.length && h('div', { style: { opacity: 0.65 } }, '还没有引用；让导师调用 kb_search。'),
          citations.map((c) => {
            const lex = lexiconQueryFor(c);
            return h('div', {
              key: c.id,
              style: { borderTop: '1px dashed rgba(127,127,127,.25)', padding: '6px 0' },
            },
              h('div', { style: { fontWeight: 600, wordBreak: 'break-all' } },
                c.locator || '', tierBadge(c), roleBadge(c),
                lex ? h('span', { style: link, onClick: () => openLexicon(lex) }, '词条 ↗') : null),
              c.url && h('a', {
                style: link, href: c.url, target: '_blank', rel: 'noreferrer',
              }, '原文 ↗'),
              h('div', { style: { opacity: 0.75, margin: '2px 0' } },
                (c.snippet || '').slice(0, 120)),
              c.page_image && h('span', { style: link, onClick: () => setImg(c.page_image) }, '查看页图'),
            );
          }),
          h('div', { style: { marginTop: 8 } },
            h('a', {
              style: link,
              href: base + '/ui?session=' + encodeURIComponent(sessionId),
              target: '_blank', rel: 'noreferrer',
            }, '打开完整教学台 ↗'),
          ),
        ),
        img && h(Overlay, null, h('div', {
          style: { position: 'fixed', inset: 0, zIndex: 9999, background: 'rgba(0,0,0,.62)',
            display: 'flex', alignItems: 'center', justifyContent: 'center' },
          onClick: () => setImg(''),
        },
          h('img', { src: base + img, style: { maxWidth: '92vw', maxHeight: '88vh', background: '#fff' } }),
        )),
      );
    }

    function TurnCitations(props) {
      const turn = props.turn && typeof props.turn === 'object' ? props.turn.turn : props.turn;
      const hookId = props.useSession
        ? props.useSession((s) => s && (s.id || s.sessionId))
        : undefined;
      const sessionId = props.sessionId || hookId
        || (typeof localStorage !== 'undefined' ? localStorage.getItem('socratic_session') : '')
        || '';
      const [items, setItems] = React.useState([]);
      const [img, setImg] = React.useState('');
      const base = (typeof localStorage !== 'undefined' && localStorage.getItem('socratic_sidecar'))
        || 'http://127.0.0.1:8765';
      React.useEffect(() => {
        if (!sessionId || turn == null) return undefined;
        let alive = true;
        const url = base + '/v1/citations/' + encodeURIComponent(sessionId)
          + '?turn=' + encodeURIComponent(turn);
        const pull = (attempt) => {
          fetch(url, { cache: 'no-store' })
            .then((r) => r.ok ? r.json() : { citations: [] })
            .then((d) => { if (alive) setItems(d.citations || []); })
            .catch(() => {
              // 连接层瞬断值得一次安静的重试；两次都失败就按"本轮无引用"处理。
              if (alive && attempt === 0) setTimeout(() => { if (alive) pull(1); }, 1500);
            });
        };
        pull(0);
        return () => { alive = false; };
      }, [sessionId, turn]);
      if (!items.length) return null;
      return h('div', {
        style: { margin: '8px 0 2px', borderTop: '1px solid rgba(127,127,127,.22)', paddingTop: 6 },
      },
        h('div', { style: { fontSize: 11, opacity: 0.65, marginBottom: 4 } }, '本轮引用'),
        items.map((c) => {
          const greek = c.lang === 'greek';
          const pageOnly = c.lang === 'page';
          const lex = lexiconQueryFor(c);
          // tier/role come from the citation row; NULL means "not recorded",
          // which is not the same as tier "unknown" — render nothing then.
          const tier = c.tier || null;
          const estimated = c.tier_estimated === 1 || c.tier_estimated === true;
          const role = c.role_in_answer || null;
          const tierColor = { A: '#12b76a', B: '#2e90fa', C: '#f79009', D: '#98a2b3' }[tier] || '#98a2b3';
          const pill = (color) => ({
            fontSize: 10, lineHeight: '16px', padding: '0 5px', borderRadius: 6,
            border: '1px solid ' + color, color: color, whiteSpace: 'nowrap',
          });
          return h('div', {
            key: c.id,
            style: { display: 'flex', gap: 8, alignItems: 'center', fontSize: 12,
              padding: '2px 0', flexWrap: 'wrap' },
          },
            h('span', { style: { fontWeight: 600, wordBreak: 'break-all' } }, c.locator || ''),
            tier && h('span', {
              style: pill(tierColor),
              title: estimated
                ? '层级为粗判：库内没有校对层元数据'
                : '层级来自引用策略',
            }, tier + (estimated ? '*' : '')),
            role && h('span', {
              style: pill(role === 'anchor' ? '#6941c6' : '#667085'),
              title: role === 'anchor'
                ? '本轮该来源是锚点：据此翻页核对'
                : '旁证来源，不占锚点席位',
            }, role === 'anchor' ? '锚点' : '佐证'),
            c.url && h('a', {
              style: { color: 'inherit', textDecoration: 'underline' },
              href: c.url, target: '_blank', rel: 'noreferrer',
            }, '原文 ↗'),
            lex ? h('span', {
              style: { color: 'inherit', textDecoration: 'underline', cursor: 'pointer' },
              onClick: () => openLexicon(lex),
            }, '词条 ↗') : null,
            pageOnly
              ? h('span', { style: { opacity: 0.75 } }, '扫描本：章回页图')
              : (greek
                ? h('span', { style: { opacity: 0.75 } }, '希腊原文：OCR 不可用，仅页图')
                : h('span', { style: { opacity: 0.7 } }, (c.snippet || '').slice(0, 80))),
            pageOnly && c.page_image && c.book
              ? h('a', {
                style: { color: 'inherit', textDecoration: 'underline', cursor: 'pointer' },
                onClick: () => {
                  window.open(base + '/browse?book=' + encodeURIComponent(c.book)
                    + '&page=' + encodeURIComponent(c.page), '_blank', 'noreferrer');
                },
              }, '打开章回 ↗')
              : null,
            (greek || pageOnly) && c.page_image
              ? h('img', {
                src: base + c.page_image,
                style: { maxHeight: 120, maxWidth: 240, cursor: 'zoom-in',
                  border: '1px solid rgba(127,127,127,.3)', background: '#fff' },
                onClick: () => setImg(c.page_image),
              })
              : c.page_image && h('a', {
                style: { color: 'inherit', textDecoration: 'underline', cursor: 'pointer' },
                onClick: () => setImg(c.page_image),
              }, '页图'),
          );
        }),
        img && h(Overlay, null, h('div', {
          style: { position: 'fixed', inset: 0, zIndex: 9999, background: 'rgba(0,0,0,.62)',
            display: 'flex', alignItems: 'center', justifyContent: 'center' },
          onClick: () => setImg(''),
        }, h('img', { src: base + img, style: { maxWidth: '92vw', maxHeight: '88vh', background: '#fff' } }))),
      );
    }

    // PolicyCard: read-only diagnostics over /v1/policy and /v1/channels.
    // Answers "why did this citation come from that source" — the sidecar side
    // of that question already exists (M0/M1); this is only the view.
    function PolicyCard() {
      const [open, setOpen] = React.useState(false);
      const [data, setData] = React.useState(null);
      const [error, setError] = React.useState('');
      const [busy, setBusy] = React.useState(false);
      const base = (typeof localStorage !== 'undefined' && localStorage.getItem('socratic_sidecar'))
        || 'http://127.0.0.1:8765';

      const getJson = async (url) => {
        const res = await fetch(url, { cache: 'no-store' });
        if (!res.ok) throw new Error('HTTP ' + res.status);
        return res.json();
      };

      const load = async () => {
        setBusy(true);
        const [p, c] = await Promise.allSettled([
          getJson(base + '/v1/policy'),
          getJson(base + '/v1/channels'),
        ]);
        setBusy(false);
        if (p.status === 'rejected' && c.status === 'rejected') {
          setError(String((p.reason && p.reason.message) || p.reason));
          return;
        }
        setError('');
        setData({
          policy: p.status === 'fulfilled' ? p.value : null,
          channels: c.status === 'fulfilled' ? (c.value.channels || []) : [],
        });
      };

      React.useEffect(() => {
        if (open && !data && !busy) load();
      }, [open]);

      const chip = {
        display: 'inline-flex', alignItems: 'center', gap: 6,
        border: '1px solid rgba(127,127,127,.35)', borderRadius: 8,
        padding: '4px 8px', fontSize: 12, cursor: 'pointer',
        background: 'rgba(127,127,127,.06)', color: 'inherit',
      };
      const box = {
        marginTop: 6, border: '1px solid rgba(127,127,127,.3)', borderRadius: 10,
        padding: 10, fontSize: 12, background: 'rgba(127,127,127,.04)',
        maxHeight: 320, overflow: 'auto',
      };
      const row = { display: 'flex', justifyContent: 'space-between', gap: 8, margin: '2px 0' };
      const th = { opacity: 0.6, fontWeight: 600 };
      const policy = data && data.policy;
      const channels = (data && data.channels) || [];
      const dot = (a) => (a === 'ready' ? '#12b76a' : a === 'missing' ? '#b42318' : '#98a2b3');
      const parts = policy && policy.enforced_parts
        ? Object.keys(policy.enforced_parts).map((k) => (
          policy.enforced_parts[k] ? k : k + '(未开)')).join(' · ')
        : '';

      return h('div', { style: { margin: '4px 0' } },
        h('div', { style: { display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' } },
          h('button', { style: chip, title: '引用策略与语料通道（只读）',
            onClick: () => setOpen(!open) },
            '策略', policy && policy.policy_version ? ' · v' + policy.policy_version : '',
            open ? ' ▾' : ' ▸'),
          h('span', { style: { fontSize: 11, opacity: 0.65 } }, '来源 / 通道 / 生效范围'),
        ),
        open && h('div', { style: box },
          error && h('div', { style: { color: '#b42318' } }, 'sidecar: ' + error),
          busy && !policy && h('div', { style: { opacity: 0.7 } }, '读取中…'),
          policy && !policy.enforced && h('div', { style: { opacity: 0.75, marginBottom: 6 } },
            '排序尚未由策略接管（' + parts + '）'),
          policy && policy.last_reload_error && h('div', { style: { color: '#b42318' } },
            '上次重载失败：' + policy.last_reload_error),
          policy && h('div', null,
            h('div', { style: { marginTop: 6, fontWeight: 600 } }, '源'),
            Object.keys(policy.sources || {}).map((sid) => {
              const s = policy.sources[sid] || {};
              return h('div', { key: 's-' + sid, style: row },
                h('span', { style: { wordBreak: 'break-all' } }, sid),
                h('b', null, (s.tier || '—') + (s.tier_estimated ? '*' : '')
                  + ' · ' + (s.role || '?')),
              );
            }),
            h('div', { style: { marginTop: 8, fontWeight: 600 } }, '通道'),
            h('div', { style: { ...row, ...th } },
              h('span', null, 'kind'), h('span', null, '状态')),
            channels.map((c, i) => h('div', { key: 'c-' + i, style: row },
              h('span', { style: { display: 'inline-flex', gap: 6, alignItems: 'center' } },
                h('span', { style: { width: 8, height: 8, borderRadius: 4,
                  background: dot(c.availability) } }),
                c.source + ' · ' + c.kind),
              h('span', { style: { opacity: 0.8 } },
                c.availability + (c.in_use ? ' · 在用' : '')),
            )),
            h('div', { style: { marginTop: 8 } },
              h('a', { style: { color: 'inherit', textDecoration: 'underline', cursor: 'pointer' },
                onClick: () => { setData(null); load(); } }, busy ? '刷新中…' : '刷新'),
            ),
          ),
          !policy && !error && !busy && h('div', { style: { opacity: 0.7 } },
            'sidecar 未返回策略；确认它已在 8765 运行。'),
        ),
      );
    }

    // LexiconCard: word / grammar-section cards over /v1/lexicon (M3 data).
    // Long entries page in character windows ("更多"), and a citation row can
    // jump here through the 'socratic-lexicon' event. M2 gave the endpoint that
    // window; this is only the view.
    function LexiconCard() {
      const [open, setOpen] = React.useState(false);
      const [query, setQuery] = React.useState('');
      const [area, setArea] = React.useState('dict');
      const [busy, setBusy] = React.useState(false);
      const [error, setError] = React.useState('');
      const [reason, setReason] = React.useState('');
      const [entries, setEntries] = React.useState([]);
      const [expanding, setExpanding] = React.useState('');
      // Expanded sense原文, keyed by "entry_id:index" (index = global sense offset).
      const [senseText, setSenseText] = React.useState({});
      const base = (typeof localStorage !== 'undefined' && localStorage.getItem('socratic_sidecar'))
        || 'http://127.0.0.1:8765';

      // `extra` lets one call override the sense window (a single sense at 4000
      // chars for "原文", or a later page for "更多义项").
      const lookup = async (q, target, offset, extra) => {
        const qs = new URLSearchParams({
          q: String(q), area: target, view: 'student', limit: '5', entry_limit: '1200',
          sense_offset: '0', sense_limit: '8', sense_chars: '320',
        });
        if (offset != null) qs.set('entry_offset', String(offset));
        Object.keys(extra || {}).forEach((k) => {
          if (extra[k] != null) qs.set(k, String(extra[k]));
        });
        const res = await fetch(base + '/v1/lexicon?' + qs.toString(), { cache: 'no-store' });
        if (!res.ok) throw new Error('HTTP ' + res.status);
        return res.json();
      };

      const run = async (q, asked) => {
        const text = String(q || '').trim();
        if (!text) return;
        // "§419" and bare numbers are grammar sections; everything else is a
        // headword (grammar titles are not a lookup key).
        const target = /^§/.test(text) || /^\d+$/.test(text) ? 'grammar'
          : (asked === 'grammar' ? 'grammar' : 'dict');
        setBusy(true);
        setError('');
        setReason('');
        setEntries([]);
        setSenseText({});
        try {
          const body = await lookup(text, target);
          setArea(target);
          if (body && body.available === false) {
            setReason('no_lexicon');
          } else if (body && !(body.entries || []).length) {
            setReason(body.reason || 'not_found');
          } else {
            setEntries(body.entries || []);
          }
        } catch (e) {
          setError(String((e && e.message) || e));
        }
        setBusy(false);
      };

      // Page one entry: fetch the next character window and append it.
      const more = async (entry) => {
        if (!entry || entry.next_offset == null) return;
        setExpanding(String(entry.entry_id) + ':' + entry.next_offset);
        try {
          const body = await lookup(entry.headword, area, entry.next_offset);
          const next = body && body.entries && body.entries[0];
          if (next && next.definition) {
            setEntries((list) => list.map((e) => (
              String(e.entry_id) === String(entry.entry_id)
                ? { ...e,
                  definition: (e.definition || '') + next.definition,
                  definition_offset: next.definition_offset,
                  definition_total: next.definition_total,
                  definition_truncated: next.definition_truncated,
                  next_offset: next.next_offset }
                : e)));
          }
        } catch (e) {
          setError(String((e && e.message) || e));
        }
        setExpanding('');
      };

      // The refetch returns entries by headword, so match the entry_id before
      // trusting entries[0] (homonyms make entries[0] ambiguous).
      const pickEntry = (body, entry) => {
        const list = (body && body.entries) || [];
        return list.find((e) => String(e.entry_id) === String(entry.entry_id))
          || list[0] || null;
      };

      // "原文": re-fetch exactly one sense with a 4000-char window and show it
      // in place. The sense index is the global offset in the entry's sense
      // list, so appending later pages keeps it valid.
      const revealSense = async (entry, index) => {
        const senseKey = String(entry.entry_id) + ':' + index;
        if (senseText[senseKey]) {
          setSenseText((map) => {
            const next = { ...map };
            delete next[senseKey];
            return next;
          });
          return;
        }
        setExpanding('sense:' + senseKey);
        setError('');
        try {
          const body = await lookup(entry.headword, area, null, {
            sense_offset: index, sense_limit: 1, sense_chars: 4000,
          });
          const hit = pickEntry(body, entry);
          const sense = hit && (hit.senses || [])[0];
          if (sense && typeof sense.text === 'string') {
            setSenseText((map) => ({ ...map, [senseKey]: {
              text: sense.text,
              chars: sense.text_chars || sense.text.length,
              truncated: !!sense.truncated,
            } }));
          }
        } catch (e) {
          setError(String((e && e.message) || e));
        }
        setExpanding('');
      };

      // "更多义项": append the next sense page to this entry and keep the
      // sidecar's own cursor/counters authoritative.
      const moreSenses = async (entry) => {
        const next = entry.next_sense_offset;
        if (next == null) return;
        const busyKey = 'senses:' + String(entry.entry_id);
        setExpanding(busyKey);
        setError('');
        try {
          const body = await lookup(entry.headword, area, null, { sense_offset: next });
          const hit = pickEntry(body, entry);
          const page = hit ? (hit.senses || []) : [];
          setEntries((list) => list.map((e) => {
            if (String(e.entry_id) !== String(entry.entry_id)) return e;
            return {
              ...e,
              senses: (e.senses || []).concat(page),
              next_sense_offset: hit && hit.next_sense_offset != null
                ? hit.next_sense_offset : null,
              senses_total: hit && hit.senses_total != null
                ? hit.senses_total : e.senses_total,
              senses_truncated: hit && hit.senses_truncated != null
                ? hit.senses_truncated : e.senses_truncated,
            };
          }));
        } catch (e) {
          setError(String((e && e.message) || e));
        }
        setExpanding('');
      };

      React.useEffect(() => {
        const jump = (ev) => {
          const d = (ev && ev.detail) || {};
          if (!d.q) return;
          setOpen(true);
          setQuery(String(d.q));
          run(String(d.q), d.area);
        };
        window.addEventListener('socratic-lexicon', jump);
        return () => window.removeEventListener('socratic-lexicon', jump);
      }, [base]);

      const chip = {
        display: 'inline-flex', alignItems: 'center', gap: 6,
        border: '1px solid rgba(127,127,127,.35)', borderRadius: 8,
        padding: '4px 8px', fontSize: 12, cursor: 'pointer',
        background: 'rgba(127,127,127,.06)', color: 'inherit',
      };
      const box = {
        marginTop: 6, border: '1px solid rgba(127,127,127,.3)', borderRadius: 10,
        padding: 10, fontSize: 12, background: 'rgba(127,127,127,.04)',
        maxHeight: 360, overflow: 'auto',
      };
      const link = { color: 'inherit', textDecoration: 'underline', cursor: 'pointer' };
      const ghost = {
        background: 'transparent', border: '1px solid rgba(127,127,127,.3)',
        borderRadius: 6, padding: '2px 6px', fontSize: 11, cursor: 'pointer',
        color: 'inherit',
      };
      const tierColor = { A: '#12b76a', B: '#2e90fa', C: '#f79009', D: '#98a2b3' };
      const citeBadge = (entry) => {
        const c = (entry && entry.citation) || null;
        if (!c || !c.tier) return null;
        const color = tierColor[c.tier] || '#98a2b3';
        return h('span', {
          style: { fontSize: 10, lineHeight: '16px', padding: '0 5px', borderRadius: 6,
            border: '1px solid ' + color, color: color },
          title: c.tier_estimated ? '层级为粗判' : '层级来自引用策略',
        }, c.tier);
      };
      const missing = (why) => {
        if (why === 'no_lexicon') return '该 sidecar 没有 lexicon.db；词条卡需要 M1 词典数据。';
        if (why === 'not_found') {
          return '没有查到：可输入词元（如 laedo / doleo）；变格形、带/不带长音符、'
            + '-que/-ve 结尾都可直接查；查 § 语法节用 §N。';
        }
        if (why === 'empty_query') return '请输入词形或 §N。';
        return why ? '未返回词条（' + why + '）' : '';
      };

      return h('div', { style: { margin: '4px 0' } },
        h('div', { style: { display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' } },
          h('button', { style: chip, title: '词典 / 语法词条卡',
            onClick: () => setOpen(!open) }, '词条', open ? ' ▾' : ' ▸'),
          h('span', { style: { fontSize: 11, opacity: 0.65 } },
            '查词 / 查 § 语法节 / 长词条分页'),
        ),
        open && h('div', { style: box },
          h('div', { style: { display: 'flex', gap: 6, alignItems: 'center' } },
            h('input', {
              value: query,
              placeholder: '词形（可带长音符/变格形），如 arma / nūmine / §419',
              style: { flex: 1, fontSize: 12, padding: '4px 6px', borderRadius: 6,
                border: '1px solid rgba(127,127,127,.35)', background: 'transparent',
                color: 'inherit' },
              onChange: (e) => setQuery(e.target.value),
              onKeyDown: (e) => { if (e.key === 'Enter') run(query, area); },
            }),
            h('button', {
              style: ghost, onClick: () => run(query, area), disabled: busy,
            }, busy ? '查询中…' : '查词'),
            h('button', {
              style: Object.assign({}, ghost, {
                background: area === 'grammar' ? 'rgba(127,127,127,.14)' : 'transparent',
              }),
              onClick: () => { setArea('grammar'); run(query, 'grammar'); },
            }, '§ 语法'),
          ),
          error && h('div', { style: { color: '#b42318', marginTop: 6 } }, 'sidecar: ' + error),
          !error && !entries.length && reason && h('div', { style: { opacity: 0.75, marginTop: 6 } }, missing(reason)),
          entries.map((entry, i) => {
            const key = 'lex' + i + '-' + (entry.entry_id || entry.headword);
            const headline = entryHeadline(entry);
            const lines = senseLines(entry);
            const cref = crossRefLine(entry);
            // New sidecar: a sense list exists. Old sidecar / grammar: fall
            // back to the raw definition window and its "更多" paging.
            const legacy = !lines.length;
            const total = entry.definition_total || 0;
            const shown = (entry.definition || '').length;
            const moreKey = String(entry.entry_id) + ':' + entry.next_offset;
            const sensesKey = 'senses:' + String(entry.entry_id);
            const citation = entry.citation || null;
            return h('div', {
              key,
              style: { borderTop: '1px dashed rgba(127,127,127,.25)',
                padding: '6px 0', marginTop: i ? 4 : 6 },
            },
              h('div', { style: { fontWeight: 700, fontSize: 14, wordBreak: 'break-all' } },
                headline.headword,
                headline.pos ? h('span', { style: { fontWeight: 400, opacity: 0.7,
                  marginLeft: 6, fontSize: 11 } }, headline.pos) : null,
                headline.homonym ? h('span', { style: { opacity: 0.6, marginLeft: 4,
                  fontSize: 11 } }, '#' + headline.homonym) : null,
              ),
              entry.lemma && entry.lemma !== entry.headword
                ? h('div', { style: { fontSize: 11, opacity: 0.75 } }, 'lemma: ' + entry.lemma)
                : null,
              // One readable line first: the new `gloss`, else the definition
              // head. A heuristic gloss says so in its tooltip.
              headline.gloss
                ? h('div', {
                  style: { fontSize: 13, lineHeight: 1.5, margin: '4px 0', fontWeight: 500 },
                  title: headline.glossSource === 'chunk'
                    ? '启发式释义（数据未富化）' : undefined,
                }, headline.gloss)
                : (!legacy && headline.fallbackText
                  ? h('div', { style: { fontSize: 13, lineHeight: 1.5, margin: '4px 0' } },
                    headline.fallbackText)
                  : null),
              cref
                ? h('div', { style: { fontSize: 12, margin: '2px 0' } },
                  h('span', {
                    style: link,
                    title: '参见条目：点击查 ' + cref.headword,
                    onClick: () => { setQuery(cref.headword); run(cref.headword, 'dict'); },
                  }, cref.text))
                : null,
              legacy
                ? h('div', { style: { whiteSpace: 'pre-wrap', lineHeight: 1.45, margin: '4px 0' } },
                  shown ? entry.definition : '（无释义文本）')
                : h('div', { style: { margin: '2px 0' } },
                  lines.map((line, si) => {
                    const senseKey = String(entry.entry_id) + ':' + si;
                    const expanded = senseText[senseKey];
                    const busySense = expanding === 'sense:' + senseKey;
                    return h('div', { key: 'sense-' + si, style: { margin: '3px 0' } },
                      h('div', {
                        style: { display: 'flex', gap: 6, alignItems: 'baseline',
                          marginLeft: line.indent },
                      },
                        line.n ? h('span', { style: { opacity: 0.6, fontSize: 11,
                          minWidth: 18, fontFamily: 'ui-monospace, monospace' } }, line.n) : null,
                        h('span', { style: { flex: 1, lineHeight: 1.45 } }, line.line),
                        h('button', {
                          style: Object.assign({}, ghost, { fontSize: 10, padding: '1px 5px' }),
                          disabled: busySense,
                          title: line.chars ? '义项原文，共 ' + line.chars + ' 字' : '义项原文',
                          onClick: () => revealSense(entry, si),
                        }, busySense ? '…' : (expanded ? '收起' : '原文')),
                      ),
                      expanded
                        ? h('div', {
                          style: { whiteSpace: 'pre-wrap', lineHeight: 1.45,
                            margin: '2px 0 2px ' + (line.indent + 20) + 'px',
                            fontSize: 12, opacity: 0.9 },
                        },
                          expanded.text,
                          expanded.truncated
                            ? h('span', { style: { opacity: 0.6 } },
                              '（共 ' + expanded.chars + ' 字）')
                            : null,
                        )
                        : null,
                    );
                  }),
                  entry.next_sense_offset != null
                    ? h('button', {
                      style: ghost,
                      disabled: expanding === sensesKey,
                      onClick: () => moreSenses(entry),
                    }, expanding === sensesKey ? '加载中…' : '更多义项')
                    : null,
                  entry.senses_total > lines.length
                    ? h('span', { style: { opacity: 0.6, fontSize: 11, marginLeft: 8 } },
                      '共 ' + entry.senses_total + ' 个义项')
                    : null,
                ),
              h('div', { style: { display: 'flex', gap: 8, alignItems: 'center',
                flexWrap: 'wrap', fontSize: 11 } },
                citeBadge(entry),
                citation && citation.label
                  ? h('span', { style: { opacity: 0.8 } }, citation.label) : null,
                citation && citation.url
                  ? h('a', { style: link, href: citation.url, target: '_blank',
                    rel: 'noreferrer' }, '原文 ↗') : null,
                legacy && entry.definition_truncated
                  ? h('button', {
                    style: ghost,
                    disabled: expanding === moreKey,
                    onClick: () => more(entry),
                  }, expanding === moreKey
                    ? '加载中…'
                    : '更多 ' + shown + '/' + total)
                  : null,
                legacy && total > shown
                  ? h('span', { style: { opacity: 0.6 } }, '共 ' + total + ' 字符')
                  : null,
              ),
            );
          }),
          !error && !busy && !entries.length && !reason && h('div', { style: { opacity: 0.7 } },
            '输入词形或 §N 后按回车；查询只读 lexicon.db，不产生引用。'),
        ),
      );
    }


    return {
      inject: ['slots'],
      // Shapes asserted by test/client.test.mjs (the bundle has no import graph).
      __test: { lexiconQueryFor, openLexicon, entryHeadline, crossRefLine, senseLines },
      apply(ctx) {
        ctx.slots.inject('conversation.composer.dock', () => ctx.slots.register({
          name: 'conversation.composer.dock',
          id: 'socratic-panel',
          order: 200,
        }, Panel));
        ctx.slots.inject('conversation.composer.dock', () => ctx.slots.register({
          name: 'conversation.composer.dock',
          id: 'socratic-policy',
          order: 210,
        }, PolicyCard));
        ctx.slots.inject('conversation.composer.dock', () => ctx.slots.register({
          name: 'conversation.composer.dock',
          id: 'socratic-lexicon',
          order: 220,
        }, LexiconCard));
        ctx.slots.inject('conversation.chat.turnTail', () => ctx.slots.register({
          name: 'conversation.chat.turnTail',
          id: 'socratic-turn-citations',
          order: 300,
        }, TurnCitations));
      },
    };
  },
});
