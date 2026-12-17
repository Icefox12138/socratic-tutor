// Contract tests for the tutor-only preset bundle (configuration only).
//
// The bundle has no runtime JS behaviour; what matters is the patch: it must
// declare the socratic preset, make it the default, disable the shipped coding
// presets, and never mount a coding tool (read/grep/pwsh/web/...).
import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const pkg = JSON.parse(readFileSync(root + "package.json", "utf8"));
const patch = readFileSync(root + "cordis.patch.yml", "utf8");

// Everything from "- insert:" up to the registry override is the preset
// declaration; the plugin names in it are the preset's tools.
const presetBlock = patch.slice(0, patch.indexOf("- id: agent-preset-registry"));

test("the manifest declares a bundle patch and ships it", () => {
  assert.equal(pkg.dsh.bundle.patch, "./cordis.patch.yml");
  assert.ok(pkg.files.includes("cordis.patch.yml"));
  assert.ok(pkg.files.includes("index.js"));
  assert.equal(pkg.license, "MIT");
  assert.ok(pkg.engines.dsh.includes(">=0.3.0-rc.1 <0.4.0-0"));
});

test("the preset is declared, defaulted, and the coding presets are disabled", () => {
  assert.match(presetBlock, /id: preset-socratic/);
  assert.match(presetBlock, /name: '@deepseek-ai\/dsh-agent-preset'/);
  assert.match(presetBlock, /^ {8}id: socratic$/m);
  assert.match(patch, /^- id: agent-preset-registry$/m);
  assert.match(patch, /^ {4}default: socratic$/m);
  for (const id of ["standard", "chat", "ptc", "minimal", "cordis"]) {
    assert.match(patch, new RegExp("- id: preset-" + id + "\\n {2}disabled: true"));
  }
});

test("host-level non-teaching tool rows are disabled too", () => {
  for (const id of ["tool-agent-team", "workspace-dependencies", "ui-cua", "cua-runtime"]) {
    assert.match(patch, new RegExp("- id: " + id + "\\n {2}disabled: true"),
      "host tool row not disabled: " + id);
  }
});

test("Computer Use is disabled so cua_run_code is not registered for the socratic preset", () => {
  // DSH CUA registers cua_run_code for every agent whose preset is not `ptc`
  // (dsh-cua README). Round 4's socratic session still had it in the tool list.
  assert.match(patch, /^- id: ui-cua\n {2}disabled: true$/m);
  assert.match(patch, /^- id: cua-runtime\n {2}disabled: true$/m);
  const inserted = patch.slice(patch.indexOf("- insert:"), patch.indexOf("- id: agent-preset-registry"));
  for (const name of ["dsh-cua", "cua_run_code", "dsh-computer-use"]) {
    assert.ok(!inserted.includes(name), "Computer Use leaked into the preset: " + name);
  }
});

test("the socratic preset mounts only persona + compaction", () => {
  for (const name of ["@deepseek-ai/dsh-persona", "@deepseek-ai/dsh-compaction-basic",
    "@deepseek-ai/dsh-command-compact",
    "@deepseek-ai/dsh-compaction-tool-result-pruner"]) {
    assert.ok(presetBlock.includes("name: '" + name + "'"), "missing " + name);
  }
  // Keep the persona shell composable: complete: true would suppress the
  // socratic-persona charter systemPrompt section.
  assert.ok(!/complete: true/.test(presetBlock), "complete: true hides the charter");
});

test("the socratic preset mounts no coding, shell, web, or delegation tools", () => {
  const forbidden = [
    "dsh-tool-fs", "dsh-tool-fs-search", "dsh-tool-bash", "dsh-tool-pwsh",
    "dsh-tool-web", "dsh-tool-cordis", "dsh-tool-subagent",
    "dsh-tool-workflow", "dsh-workflow", "dsh-tool-jobs", "dsh-tool-schedule",
    "dsh-tool-goal", "dsh-tool-todo", "dsh-plan-mode", "dsh-tool-skill",
    "skill-filesystem", "dsh-tool-present", "dsh-tool-document",
    "dsh-plugin-manager", "dsh-plugin-market", "dsh-tool-ask-user",
  ];
  for (const name of forbidden) {
    assert.ok(!presetBlock.includes(name), "coding tool leaked into the preset: " + name);
  }
});
