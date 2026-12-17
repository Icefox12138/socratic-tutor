# 安装与使用说明

| 项 | 值 |
|---|---|
| 适用版本 | `classics-index` 0.1.4 · `socratic-mcp` 0.2.1 · `dsh-socratic` 0.5.6 · `dsh-socratic-persona` 0.1.4 · `dsh-socratic-curriculum` 0.1.5 · `dsh-socratic-preset` 0.1.1 · `calcbox` 0.4.0（2026-12-17 核对） |
| 日期 | 2026-12-17（版本号随发布更新；安装步骤不变） |
| 一句话 | 本项目**只负责读库教学**；数据（OCR/切块/向量）由你自己构建或取得 |

---

## 1. 它是怎么拼起来的

```
你的书库 ──(另一套管线)──► RAG 数据库 ──► sidecar ──► 插件 / MCP ──► 你
                            search.db      FastAPI      16 个工具
                            vectors/*.npy
```

这些组件里，已发布的部分只是"前端"和"接口"，**数据不随包分发**：

| 组件 | 形态 | 装法 |
|---|---|---|
| `dsh-socratic` | DSH 插件（16 个工具 + 卡片），**不含教学人格** | `dsh plugin add dsh-socratic` |
| `dsh-socratic-preset` | 教学 profile 专用：默认 `socratic` preset，去掉 `read/grep/pwsh` 等编码工具与 Computer Use（`cua_run_code`）（仅装在教学 profile） | `dsh plugin add dsh-socratic-preset` |
| `dsh-socratic-persona` | 教学层（章程 / 每步摘要 / 流改写），**作用于整个 profile** | `dsh plugin add dsh-socratic-persona` |
| `socratic-mcp` | MCP server（任意 host） | `pip install socratic-mcp` |
| `sidecar` | 本地 FastAPI 服务 | engine 已提供 PyPI 打包（`socratic-sidecar` 0.3.0，发布工作流就绪；PyPI 项目首发布后即可 `uvx` 安装）；当前可从源码跑 |
| `classics-index` | 章回索引器（可选） | `pip install classics-index` |

## 2. 前置条件

| 项 | 要求 | 说明 |
|---|---|---|
| Python | **≥ 3.12**（sidecar）/ ≥ 3.10（两个包） | sidecar 用 3.12 开发与验证 |
| 磁盘 | 书库约 30 GB + 数据约 1.2 GB（示例规模） | 视你自己的书库而定 |
| GPU | 可选 | 有则 BGE 向量检索快很多；无则 `SOCRATIC_BGE=0` 走纯 FTS |
| DSH | 若要装插件 | `dsh --version` 可查 |

## 3. 先确认数据

sidecar 需要**一个符合契约的数据库**，按语料类型分两种：

- 私有 PDF 库：格式见 [`RAG-DB-SCHEMA.md`](RAG-DB-SCHEMA.md)
  （chunks 表 + chunks_fts + 向量 + 可选 toc）；
- 公开语料（Wikisource / Perseus CTS 等）：格式见
  [`RAG-DB-SCHEMA-V2.md`](RAG-DB-SCHEMA-V2.md)，用
  `python scripts/ingest_public.py` 建库；可选
  `python scripts/embed_public.py --db <库>` 建 BGE-M3 向量（有向量走混合检索，
  没有则 FTS）。中文问题默认用离线词表扩成希腊/拉丁/英检索词
  （`SOCRATIC_TRANSLATE=auto`；只有词表外的专名才调 LLM，无 key 自动退化词表）。
  评估：`python scripts/eval_public.py --db <库>`。

`SOCRATIC_SCHEMA=auto` 会按文件自动识别；两种库不要放进同一个文件。

两条路：

**A. 已有库** → 记下它的根目录，例如 `D:\rag-data`，里面有 `indexes/search.db` 与 `vectors/*.npy`。

**B. 没有库** → 先跑合成语料，验证链路：

```powershell
git clone https://github.com/Icefox12138/socratic-tutor.git
cd socratic-tutor
python samples/generators/make_demo_corpus.py     # 生成 5 页合成书 + 索引
```

检查配置到底指向哪：

```powershell
python scripts/ragdb_check.py
# 输出 data root / database / vectors / toc 四个路径，以及行数是否对齐
```

## 4. 启动 sidecar

```powershell
cd sidecar
pip install fastapi uvicorn pypdfium2 pillow sympy
$env:SOCRATIC_DATA='D:\rag-data'      # 你的库
python -m uvicorn app.main:app --port 8765 --timeout-keep-alive 75
```

自检：

```powershell
curl http://127.0.0.1:8765/health
# 有库： {"ok": true, "chunks": 167192, "db": "...", "bge": "ready"}
# 没库： {"ok": false, "reason": "no_index", "hint": "按 docs/RAG-DB-SCHEMA.md 建库…"}
```

**没库不是故障**：服务照常启动，工具会返回 `no_index`。

浏览器界面：<http://127.0.0.1:8765/ui>（可加 `?q=关键词` 直接检索）。

### 4.1 纯文本模式（不保留 PDF）

如果你已经彻底向量化、不打算保留 PDF，可以关掉页图渲染：

```powershell
$env:SOCRATIC_RENDER='off'     # auto（默认）/ on / off
```

| 模式 | 行为 |
|---|---|
| `auto` | 有书库目录且装了 pypdfium2 → 开；否则关 |
| `on` | 强制开；缺依赖会尽早暴露 |
| `off` | `/v1/pages` 返回 501 `{"code": "page_rendering_disabled"}`，citation 的 `page_image` 为 `null` |

关掉渲染后，引用核验仍然可用——改用**页内文本比对**：

```bash
GET /v1/verify?book=<书名>&page=73&quote=随机过程
# {"verified": true, "method": "text", "page": 73, "chunks": 4}
```

它检查"这句话是否真的出现在该页的索引文本里"，能抓住编造与错页，但看不到原页影像。

## 5. 接入 Agent

### 5.1 DSH 插件

```powershell
dsh plugin add dsh-socratic
```

或在市场里加索引后安装：

```
https://raw.githubusercontent.com/Icefox12138/socratic-tutor/main/market/index.json
```

插件默认连 `http://127.0.0.1:8765`；要改就设 `SOCRATIC_SIDECAR_URL`，
需要鉴权再设 `SOCRATIC_TOKEN`。

### 5.2 MCP（任意 host）

```bash
pip install socratic-mcp
```

```json
{
  "mcpServers": {
    "socratic": {
      "command": "python",
      "args": ["-m", "socratic_mcp.server"],
      "env": { "SOCRATIC_SIDECAR_URL": "http://127.0.0.1:8765" }
    }
  }
}
```

### 5.3 16 个工具

| 工具 | 用途 |
|---|---|
| `kb_search` | 检索并返回 citation + 页图 URL；可带 `book` / `chapter`；`scope=all` 同时查 v1+v2 |
| `kb_read` | 按 chunk id 读原文 |
| `lexical_search` | grep 精确串 / lemma 词形归并；引文、人名、公式核验 |
| `lexicon_lookup` | 查词典/语法词条（词形→词元→词条；变格形、长音符、`-que/-ve/-ne`、J/I 拼写可查）；`gloss` 为参见条目时看 `cross_ref`；`area=grammar` 查 `§N`；查不到返回 `not_found`，不编造 |
| `cards_due` | 取到期复习卡（FSRS 队列）；REVIEW 阶段先取卡、逐张提问 |
| `card_review` | 给复习卡评分（`again`/`hard`/`good`/`easy`）并返回下次到期时间 |
| `chapter_lookup` | 「卷3」「第7回」或标题片段 → 页码范围；给 page 则反查章回 |
| `cite_verify` | 校验引用：给 `quote` 走页内文本比对（纯文本模式可用）；不给则取页图 |
| `compute_math` | SymPy 符号 / SciPy 数值 / pint 单位 / control / 可选 Wolfram/Lean；不可用后端返回 503 |
| `ptc_calc` | 沙箱里执行计算代码 |
| `review_session` | 冻结会话并复盘：结论判定、错误分类、练习 |
| `socratic_critic` | 输出前自检（多问句、越级提示等） |
| `socratic_health` | sidecar 是否可达、索引统计 |
| `socratic_init` / `socratic_state` / `socratic_step` | 教学状态机：初始化 / 读状态 / 推进一步 |

## 6. 典型用法

**查一件事并回页**

> 用 kb_search 搜「微分」，把第一条 citation 的 locator 报出来

**按章回限定**

> 在《史记》「卷2 夏本纪」里查「禹」是怎么被描述的

**核对一句引文**

> 用 cite_verify 看看「民为贵」是否真的出现在这本书第 12 页

**学完之后复盘**

> 用 review_session 复盘这次对话，指出我哪一步是猜的

## 7. 环境变量速查

| 变量 | 默认 | 作用 |
|---|---|---|
| `SOCRATIC_DATA` | `<checkout>/data` | 数据根 |
| `SOCRATIC_DB` | `$DATA/indexes/search.db` | RAG 库 |
| `SOCRATIC_BGE_VECTORS` / `_IDS` | `$DATA/vectors/*.npy` | 向量 |
| `SOCRATIC_LIBRARY` | `<checkout>/../library` | 书库根（页图用）；默认取仓库的上一级目录下的 `library` |
| `SOCRATIC_TOC_IN` | `state` | 章回索引来源：`state` 或 `search` |
| `SOCRATIC_BGE` | `1` | `0` 关掉向量检索，只走 FTS |
| `SOCRATIC_BGE_MODEL` / `_RERANK_MODEL` | `<root>/models/...` | 模型目录 |
| `SOCRATIC_CACHE` | `sidecar/cache/pages` | 页图缓存 |
| `SOCRATIC_TOKEN` / `_REQUIRE_AUTH` | 空 / `0` | 鉴权（两种头都收：`Authorization: Bearer` 与 `X-Sidecar-Token`） |
| `SOCRATIC_STATE_DB` | `sidecar/state.db` | 会话/复盘/章回状态 |
| `SOCRATIC_RENDER` | `auto` | `auto` / `on` / `off`：是否渲染页图，见 §4.1 |

## 8. 排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `{"ok": false, "reason": "no_index"}` | 库不存在或路径不对 | `python scripts/ragdb_check.py` 看它读的是哪个文件 |
| `bge: "missing: ..."` | 向量文件不在 | 指对 `SOCRATIC_BGE_VECTORS`，或 `SOCRATIC_BGE=0` |
| 检索 0 结果但库里明明有字 | 中文没做二元组分词 | 见 schema §2：`chunks_fts` 必须存分词后的文本 |
| 页图 404 | `book` 键不是书库相对路径，或 `source` 不在 `pages.ROOTS` | 键形如 `物理\朗道…pdf` |
| 401 | 服务端设了 `SOCRATIC_TOKEN` | 客户端带同样的 token |
| 引用指到别处 | 向量与 `chunks.id` 行序错位 | `ragdb_check` 会报 `aligned=False` |
| sidecar 起不来 | 端口占用 / 依赖缺失 | 换 `--port`；`pip install fastapi uvicorn pypdfium2 pillow sympy` |

## 9. 升级与卸载

```powershell
pip install --upgrade classics-index socratic-mcp
dsh plugin add dsh-socratic          # 重装即升级
pip uninstall classics-index socratic-mcp
dsh plugin remove dsh-socratic
```

数据不随包走，升级不影响你的库。

## 10. 许可

代码 MIT（见 [LICENSE](../LICENSE)）。**书库、OCR 文本、向量不随仓库分发**，
其版权状态由使用者自行负责。第三方模型权重（BGE-M3、bge-reranker）同样不重分发。
