#requires -Version 5.1
<#
.SYNOPSIS
  Latin dogfood profile for DSH: create it, load the three socratic bundles,
  and boot DSH / the sidecar with file logs.

.DESCRIPTION
  Actions:
    up       setup (idempotent), then boot the profile
    setup    create (or refresh) the profile and install/update the bundles
             (tools, persona, curriculum, and the tutor-only preset bundle:
             default preset `socratic`, no read/grep/pwsh tools)
    start    boot the profile; follow its log (Ctrl+C detaches, host keeps running)
    stop     stop the host started by `start`
    sidecar  start the sidecar in the foreground (skips when :PORT is healthy)
    status   profile, composed bundle rows, sidecar health, newest logs
    logs     list the log files with sizes
    remove   delete the profile directory (asks first)

  Bundles are installed with `link:` by default, so edits in this working tree
  take effect after a restart and the plugin debug logs land in this repo.
  -Registry installs the published npm versions instead.

  Logs (created by this script, all gitignored):
    logs\dsh-<profile>-<stamp>.log        DSH host boot + request log
    logs\sidecar-<stamp>.log             uvicorn access/error log
    plugin-socratic\pre-step.log         JSONL: citation_probe / hard_rewrite / inject
    plugin-socratic-persona\persona.log  JSONL: stream rewrite / inject

.EXAMPLE
  powershell -File scripts\dogfood.ps1 -Action setup
  powershell -File scripts\dogfood.ps1 -Action sidecar
  powershell -File scripts\dogfood.ps1 -Action start
#>
[CmdletBinding()]
param(
  [ValidateSet('up', 'setup', 'start', 'stop', 'sidecar', 'status', 'logs', 'remove')]
  [string]$Action = 'up',
  [string]$Profile = 'latin-dogfood',
  [string]$AppDir = 'D:\Program Files\dsh',
  [string]$DataDir = 'D:\Guo-Code\classics\rag-build\data',
  [string]$Library = 'D:\Guo-Code\classics\library',
  [string]$BgeModel = 'D:\Guo-Code\classics\models\bge-m3',
  [switch]$Registry,
  [switch]$NoStart,
  [switch]$Open,
  [int]$Port = 8765
)

$ErrorActionPreference = 'Stop'

$Repo = Split-Path -Parent $PSScriptRoot
$Logs = Join-Path $Repo 'logs'
$ProfileDir = Join-Path $env:USERPROFILE ".dsh\profiles\$Profile"
$Exe = Join-Path $AppDir 'DeepSeek Harness.exe'
$CliBin = Join-Path $AppDir 'resources\app.asar\dsh\node_modules\@deepseek-ai\dsh\lib\bin.js'
$Python = Join-Path $Repo '.venv-bge\Scripts\python.exe'
$SidecarDir = Join-Path $Repo 'sidecar'
$Curriculum = Join-Path $SidecarDir 'curriculum'

function Write-Step([string]$Text) {
  Write-Host ""
  Write-Host "== $Text" -ForegroundColor Cyan
}

function Write-Info([string]$Text) { Write-Host "   $Text" }

function Get-ProfileDir([string]$Name) { Join-Path $env:USERPROFILE ".dsh\profiles\$Name" }

function Test-DshInstall {
  if (-not (Test-Path -LiteralPath $Exe)) { throw "DSH executable not found: $Exe (pass -AppDir)" }
  # The CLI lives inside app.asar, which only the Electron runtime can read;
  # probe it instead of testing the path.
  $probe = Invoke-DshCli @('--version')
  if ($probe.Code -ne 0) { throw "DSH CLI is not runnable (pass -AppDir):`n$($probe.Output)" }
  Write-Info ("DSH " + $probe.Output.Trim())
}

# The packaged CLI must run through the app's Electron runtime, and a .cmd shim
# keeps the spaces in the install path from splitting the arguments.
function Invoke-DshCli {
  param([string[]]$CliArgs)
  $shim = Join-Path $env:TEMP ('dsh-cli-' + [guid]::NewGuid().ToString('N') + '.cmd')
  $line = '"{0}" "{1}" {2}' -f $Exe, $CliBin, ($CliArgs -join ' ')
  Set-Content -LiteralPath $shim -Value @('@echo off', 'set ELECTRON_RUN_AS_NODE=1', $line) -Encoding ASCII
  # Windows PowerShell 5.1 turns a native command's stderr into a terminating
  # error while $ErrorActionPreference is Stop; keep the exit code instead.
  $previous = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    $output = & cmd /c "`"$shim`"" 2>&1
    return @{ Code = $LASTEXITCODE; Output = (@($output) -join "`n") }
  } finally {
    $ErrorActionPreference = $previous
    Remove-Item -LiteralPath $shim -Force -ErrorAction SilentlyContinue
  }
}

# `dsh plugin` forwards to pnpm, which the packaged app does not put on PATH.
function Add-ManagedPnpm {
  if (Get-Command pnpm -ErrorAction SilentlyContinue) { return $null }
  $runtime = Join-Path $env:USERPROFILE '.dsh\dsh-runtimes'
  if (-not (Test-Path -LiteralPath $runtime)) { throw "pnpm not on PATH and no managed runtime at $runtime" }
  $dep = Get-ChildItem -LiteralPath $runtime -Directory |
    ForEach-Object { Join-Path $_.FullName 'dependencies' } |
    Where-Object { Test-Path -LiteralPath (Join-Path $_ 'pnpm\bin\pnpm.cjs') } |
    Select-Object -First 1
  if (-not $dep) { throw "pnpm not on PATH, and no pnpm under $runtime\*\dependencies" }
  $node = Join-Path $dep 'node\bin\node.exe'
  $pnpm = Join-Path $dep 'pnpm\bin\pnpm.cjs'
  $bin = Join-Path $env:TEMP ('dsh-pnpm-' + [guid]::NewGuid().ToString('N'))
  New-Item -ItemType Directory -Force -Path $bin | Out-Null
  Set-Content -LiteralPath (Join-Path $bin 'pnpm.cmd') -Encoding ASCII `
    -Value @('@echo off', ('"{0}" "{1}" %*' -f $node, $pnpm))
  $env:PATH = "$bin;$env:PATH"
  Write-Info "pnpm: $pnpm (via the managed runtime)"
  return $bin
}

function Invoke-ProfileDump([string]$Name) {
  $r = Invoke-DshCli @('--profile', $Name, '--dump-config')
  if ($r.Code -ne 0) { throw "--dump-config failed for '$Name':`n$($r.Output)" }
  return $r.Output
}

# A row's own `disabled: true` is written at two-space indent after its config;
# nested plugin rows are indented deeper, so the exact line distinguishes them.
function Test-RowDisabled([string]$Dump, [string]$RowId) {
  $lines = $Dump -split "`r?`n"
  $start = -1
  for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match ('^- id: ' + [regex]::Escape($RowId) + '\s*$')) { $start = $i; break }
  }
  if ($start -lt 0) { return $false }
  for ($i = $start + 1; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match '^- id: ') { break }
    if ($lines[$i] -match '^  disabled: true\s*$') { return $true }
  }
  return $false
}

function Get-BundleSpecs {
  if ($Registry) {
  # Published releases (2026-12-15). dsh-socratic-preset 0.1.0 is the first
  # OIDC release after its one-time npm bootstrap; the 0.0.1/0.0.0-stage
  # placeholders are not used here.
  return @('dsh-socratic@0.5.6', 'dsh-socratic-persona@0.1.3',
           'dsh-socratic-curriculum@0.1.4', 'dsh-socratic-preset@0.1.0')
  }
  $root = $Repo.Replace('\', '/')
  return @(
    "link:$root/plugin-socratic",
    "link:$root/plugin-socratic-persona",
    "link:$root/plugin-socratic-curriculum",
    "link:$root/plugin-socratic-preset"
  )
}

function Invoke-Setup {
  Test-DshInstall
  $dir = Get-ProfileDir $Profile
  Write-Step "profile: $Profile"
  if (-not (Test-Path -LiteralPath $dir)) {
    Write-Info "creating from the shipped 'web' template (config only, no boot)"
    $r = Invoke-DshCli @('--profile', $Profile, '--from-default-profile', 'web', '--dump-config')
    if ($r.Code -ne 0) { throw "profile creation failed (exit $($r.Code)):`n$($r.Output)" }
  } else {
    Write-Info "already exists: $dir"
  }

  Write-Step 'installing bundles'
  $null = Add-ManagedPnpm
  $specs = Get-BundleSpecs
  $r = Invoke-DshCli (@('plugin', '--profile', $Profile, 'add') + $specs)
  Write-Info $r.Output.Trim()
  if ($r.Code -ne 0) { throw "dsh plugin add failed (exit $($r.Code))" }

  Write-Step 'composed rows'
  $dump = Invoke-ProfileDump $Profile
  $rows = @($dump -split "`n" | Where-Object { $_ -match '^\s*-\s*id:\s*(socratic|kb|curriculum)' })
  $names = @($dump -split "`n" | Select-String -Pattern 'name: (dsh-socratic[a-z-]*)' -AllMatches |
    ForEach-Object { $_.Matches } | ForEach-Object { $_.Groups[1].Value } | Sort-Object -Unique)
  Write-Info ("rows: " + (($rows | ForEach-Object { $_.Trim() }) -join ' | '))
  Write-Info ("bundles: " + ($names -join ', '))
  if ($names.Count -lt 3) {
    throw "expected 3 socratic runtime bundles in the composed tree, got $($names.Count)"
  }
  # The tutor-only preset bundle inserts preset-socratic, makes it the default
  # and disables the shipped coding presets. Verify the composed tree, not just
  # the package list: an override swallowed by a later layer would leave the
  # tutor with read/grep/pwsh again. This applies to both local-link and
  # -Registry installs now that dsh-socratic-preset is published.
  if ($dump -notmatch 'id:\s*preset-socratic') {
    throw "tutor preset row missing from the composed tree (is dsh-socratic-preset in dsh.profile.bundles?)"
  }
  if ($dump -notmatch 'default:\s*socratic') {
    throw "agent-preset-registry default is not 'socratic' in the composed tree"
  }
  foreach ($preset in @('standard', 'chat', 'ptc', 'minimal', 'cordis')) {
    if (-not (Test-RowDisabled $dump ('preset-' + $preset))) {
      throw "shipped preset '$preset' is still enabled; the tutor could get coding tools back"
    }
  }
  foreach ($row in @('tool-agent-team', 'workspace-dependencies')) {
    if (-not (Test-RowDisabled $dump $row)) {
      throw "host tool row '$row' is still enabled; it is not part of the teaching surface"
    }
  }
  # D10: host-level Computer Use registers cua_run_code for non-ptc presets.
  # The local preset 0.1.1 disables ui-cua/cua-runtime; the published 0.1.0
  # pin in -Registry mode gets these checks when the next release is pinned.
  if (-not $Registry) {
    foreach ($row in @('ui-cua', 'cua-runtime')) {
      if (-not (Test-RowDisabled $dump $row)) {
        throw "Computer Use row '$row' is still enabled; cua_run_code would be offered to the tutor"
      }
    }
    Write-Host "   OK: tutor preset 'socratic' is the default; coding presets, non-teaching host tools and Computer Use disabled (no read/grep/pwsh/cua_run_code)." -ForegroundColor Green
  } else {
    Write-Host "   OK: tutor preset 'socratic' is the default; coding presets and non-teaching host tools disabled (no read/grep/pwsh)." -ForegroundColor Green
  }
  Write-Host "   OK: profile '$Profile' composes with the full teaching stack." -ForegroundColor Green
  Write-Info "next: scripts\dogfood.ps1 -Action sidecar   (in one terminal)"
  Write-Info "      scripts\dogfood.ps1 -Action start     (in another terminal)"
}

function Invoke-Sidecar {
  if (-not (Test-Path -LiteralPath $Python)) { throw "sidecar venv not found: $Python" }
  New-Item -ItemType Directory -Force -Path $Logs | Out-Null
  Write-Step "sidecar :$Port (BGE=1)"
  try {
    $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 3
    Write-Host "   already healthy: v$($h.version), $($h.chunks) chunks, bge=$($h.bge) - not starting a second one" -ForegroundColor Yellow
    return
  } catch { }
  $log = Join-Path $Logs ('sidecar-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')
  $env:SOCRATIC_DATA = $DataDir
  $env:SOCRATIC_LIBRARY = $Library
  $env:SOCRATIC_BGE = '1'
  $env:SOCRATIC_BGE_MODEL = $BgeModel
  $env:SOCRATIC_CURRICULUM = $Curriculum
  # The sidecar writes the file itself (`--log-file` / SOCRATIC_LOG_FILE), so the
  # console stays readable and the file gets uvicorn's access lines too.
  $env:SOCRATIC_LOG_FILE = $log
  Write-Info "file log: $log"
  Write-Info 'Ctrl+C stops it.'
  Push-Location $SidecarDir
  try {
    & $Python -m uvicorn app.main:app --port $Port --timeout-keep-alive 75
  } finally {
    Pop-Location
  }
}

function Invoke-Start {
  Test-DshInstall
  New-Item -ItemType Directory -Force -Path $Logs | Out-Null
  $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
  $log = Join-Path $Logs ("dsh-$Profile-$stamp.log")
  $shim = Join-Path $Logs '.run-dsh.cmd'
  $appArgs = ''
  if (-not $Open) { $appArgs = ' --no-open' }
  $line = '"{0}" "{1}" --profile {2}{3} >> "{4}" 2>&1' -f $Exe, $CliBin, $Profile, $appArgs, $log
  Set-Content -LiteralPath $shim -Value @(
    '@echo off',
    'set ELECTRON_RUN_AS_NODE=1',
    'set SOCRATIC_DEBUG=1',
    "set SOCRATIC_SIDECAR_URL=http://127.0.0.1:$Port",
    $line
  ) -Encoding ASCII
  Write-Step "booting profile '$Profile'"
  Write-Info "log: $log"
  # The host is a GUI-subsystem executable: let cmd write straight to the log
  # file (PowerShell pipelines lose its output), follow the file, and give the
  # user `-Action stop` to end it.
  $null = Start-Process -FilePath $env:ComSpec -ArgumentList '/c', "`"$shim`"" -WindowStyle Hidden -PassThru
  $url = $null
  for ($i = 0; $i -lt 60 -and -not $url; $i++) {
    Start-Sleep -Milliseconds 500
    if (Test-Path -LiteralPath $log) {
      $url = (Select-String -LiteralPath $log -Pattern 'dsh web: (http://\S+)' -ErrorAction SilentlyContinue |
        ForEach-Object { $_.Matches[0].Groups[1].Value } | Select-Object -First 1)
    }
  }
  if ($url) {
    Write-Host ""
    Write-Host "   DOGFOOD GUI: $url" -ForegroundColor Green
    Write-Host "   (follow the host log below; Ctrl+C stops following, the host keeps running)"
    Write-Host "   stop it later with: scripts\dogfood.ps1 -Action stop" -ForegroundColor Yellow
  } else {
    Write-Host "   no URL yet - check the log: $log" -ForegroundColor Yellow
  }
  Get-Content -LiteralPath $log -Wait -Tail 0
}

function Invoke-Stop {
  $log = Get-ChildItem -LiteralPath $Logs -Filter "dsh-$Profile-*.log" -File -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
  if (-not $log) { Write-Host "no log for '$Profile' in $Logs" -ForegroundColor Yellow; return }
  $url = (Select-String -LiteralPath $log.FullName -Pattern 'dsh web: (http://[^/]+)' -ErrorAction SilentlyContinue |
    ForEach-Object { $_.Matches[0].Groups[1].Value } | Select-Object -First 1)
  if (-not $url) { Write-Host "no URL recorded in $($log.Name)" -ForegroundColor Yellow; return }
  $port = ([uri]$url).Port
  $owners = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique
  if (-not $owners) { Write-Host "nothing is listening on :$port" -ForegroundColor Yellow; return }
  foreach ($ownerPid in $owners) {
    $proc = Get-Process -Id $ownerPid -ErrorAction SilentlyContinue
    if ($proc) { Stop-Process -Id $ownerPid -Force; Write-Info ("stopped {0} (pid {1}) on :{2}" -f $proc.ProcessName, $ownerPid, $port) }
  }
}

function Invoke-Status {
  Test-DshInstall
  Write-Step "profile '$Profile'"
  $dir = Get-ProfileDir $Profile
  if (-not (Test-Path -LiteralPath $dir)) { Write-Host "   missing: run -Action setup" -ForegroundColor Yellow; return }
  $manifest = Get-Content -LiteralPath (Join-Path $dir 'package.json') -Raw | ConvertFrom-Json
  Write-Info ("bundles: " + ($manifest.dsh.profile.bundles -join ', '))
  if ($manifest.dependencies) {
    foreach ($p in $manifest.dependencies.PSObject.Properties) { Write-Info ("dep: {0} = {1}" -f $p.Name, $p.Value) }
  }

  Write-Step 'sidecar'
  try {
    $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 3
    Write-Info ("healthy: v{0}, {1} chunks, bge={2}" -f $h.version, $h.chunks, $h.bge)
  } catch { Write-Host '   not reachable: scripts\dogfood.ps1 -Action sidecar' -ForegroundColor Yellow }

  Write-Step 'log files'
  Show-Logs 6
}

function Show-Logs([int]$Count) {
  $files = @()
  if (Test-Path -LiteralPath $Logs) {
    $files += Get-ChildItem -LiteralPath $Logs -Filter '*.log' -File -ErrorAction SilentlyContinue
  }
  foreach ($p in @('plugin-socratic\pre-step.log', 'plugin-socratic-persona\persona.log')) {
    $f = Join-Path $Repo $p
    if (Test-Path -LiteralPath $f) { $files += Get-Item -LiteralPath $f }
  }
  if (-not $files.Count) { Write-Host '   (none yet)' -ForegroundColor Yellow; return }
  $files | Sort-Object LastWriteTime -Descending | Select-Object -First $Count |
    ForEach-Object { Write-Info ("{0,10:N0} B  {1}  {2}" -f $_.Length, $_.LastWriteTime.ToString('MM-dd HH:mm:ss'), $_.FullName) }
}

function Invoke-Remove {
  $dir = Get-ProfileDir $Profile
  if (-not (Test-Path -LiteralPath $dir)) { Write-Host "nothing to remove: $dir" -ForegroundColor Yellow; return }
  $answer = Read-Host "delete the profile directory '$dir'? type yes"
  if ($answer -ne 'yes') { Write-Host 'cancelled'; return }
  Remove-Item -LiteralPath $dir -Recurse -Force
  Write-Host "removed $dir" -ForegroundColor Green
}

switch ($Action) {
  'setup' { Invoke-Setup }
  'sidecar' { Invoke-Sidecar }
  'start' { Invoke-Start }
  'stop' { Invoke-Stop }
  'status' { Invoke-Status }
  'logs' { New-Item -ItemType Directory -Force -Path $Logs | Out-Null; Show-Logs 20 }
  'remove' { Invoke-Remove }
  'up' {
    Invoke-Setup
    if (-not $NoStart) { Invoke-Start }
  }
}
