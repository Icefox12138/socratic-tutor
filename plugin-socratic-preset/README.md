# dsh-socratic-preset

The **tool-scope layer** of the Socratic tutor. A configuration-only DSH bundle
that changes what a *new session* in a teaching profile is allowed to use.

## What it does

`cordis.patch.yml` makes three changes to the composed profile:

1. **Inserts a `socratic` agent preset** — DSH persona shell + context
   compaction, and nothing else. The socratic tools themselves
   (`dsh-socratic`, `dsh-socratic-persona`, `dsh-socratic-curriculum`) are
   Host-level rows, so their tools and hooks remain available; the preset only
   removes the default coding tools:
   - no file tools (`read`, `glob`, `grep`, `apply_patch`, `write`, `edit`,
     `read_image`, `load_workspace_dependencies`);
   - no shell (`pwsh`, `bash`, `job_*`);
   - no web, calendar, goal/plan/todo, skill, subagent/workflow, document,
     plugin-manager, `ask_user_question`, `present` or Cordis tools.
2. **Makes `socratic` the default preset** (`agent-preset-registry.default`).
3. **Disables the shipped coding presets** (`standard`, `chat`, `ptc`,
   `minimal`, `cordis`) so a new session cannot get the coding tools back by
   picking one of them. It also disables the two host-level rows the web
   template leaves enabled: `tool-agent-team` (`list_agents`/`send_message`/
   `team_task_*`) and `workspace-dependencies` (`load_workspace_dependencies`).
   The comment-command surface (`skill`, `office`, `present`, `document`,
   `ask_user_question`, `todo`, `web`, `cordis`, plugin-manager) is not mounted
   by the preset at all.

The reason is dogfood feedback: in round 3 the tutor read sidecar source files,
edited `state.db`, and called HTTP with `pwsh` when it got stuck; the default
`standard` preset had handed it the full coding toolset and the repository was
its working directory. With this bundle the only way to look something up or
advance the lesson is the socratic tool surface (and its `warnings`/hints).

## Install

Only install it in a **teaching profile** — it disables the coding presets for
that profile.

```powershell
# from a checkout, after the three socratic bundles are installed:
dsh plugin --profile tutor add "link:/path/to/socratic-tutor/plugin-socratic-preset"
```

With `scripts/dogfood.ps1 -Action setup`, the bundle is installed automatically
(local-link mode; `-Registry` keeps the three published bundles until this one
is published).

## Verify

```powershell
dsh --profile tutor --dump-config | Select-String 'preset-socratic|default: socratic|preset-standard'
```

Expect `preset-socratic` inserted, `agent-preset-registry` with
`default: socratic`, and the `preset-standard`/`-chat`/`-ptc`/`-minimal`/
`-cordis` rows disabled. Then start a **new** session (existing sessions keep
the preset they started with) and confirm the tool list contains only the
socratic tools plus `cards_due`/`card_review` and no `read`/`grep`/`pwsh`.

## Requirements

- DSH 0.3.x with agent presets (`@deepseek-ai/dsh-agent-preset`); the shipped
  preset row ids come from `@deepseek-ai/dsh-web-app` (`presets/*.patch.yml`).
- The three socratic bundles (`dsh-socratic`, `dsh-socratic-persona`,
  `dsh-socratic-curriculum`) installed in the same profile.
- `@deepseek-ai/dsh-persona`, `@deepseek-ai/dsh-compaction-basic`,
  `@deepseek-ai/dsh-command-compact`,
  `@deepseek-ai/dsh-compaction-tool-result-pruner` are shipped with DSH; the
  bundle declares no dependency on them.

## Limitations

- Profile-scoped: it applies to every new session in the profile; use a
  dedicated teaching profile.
- Existing sessions keep the preset they started with; open a new session (or
  delete/recreate the old one) to pick up the tutor preset.
- It removes the coding tools rather than sandboxing them: a reviewer profile
  that needs `read`/`grep` should not install this bundle.
- It does not add tools; install `dsh-socratic`, `dsh-socratic-persona` and
  `dsh-socratic-curriculum` for the teaching surface.

## 中文摘要

工具范围层：一个纯配置 bundle。插入只含人格壳与上下文压缩的 `socratic` agent
preset，把它设为默认，并禁用自带的编码 preset（standard/chat/ptc/minimal/cordis）。
三个 socratic 教学 bundle 是 Host 级插件，工具照常可用；去掉的是默认编码 preset 给的
文件/终端/网页/子代理等工具，防止导师再读 sidecar 源码、改 `state.db` 或用 pwsh 调
HTTP。**只装在专门的教学 profile**；已有会话保留旧 preset，需开新会话。
