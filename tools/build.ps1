<#
.SYNOPSIS
  Construit Gardien RGPD Local pour Windows x64 : interface, moteur local, exécutables, licences, test de fumée, zip.
  Builds GDPR Guardian Local for Windows x64: UI, local engine, executables, licences, smoke test, zip.

.DESCRIPTION
  Étapes / steps:
    1. Interface : npm ci + npm run build dans frontend\ -> src\gardien\web (sauf -SkipUI)
    2. Moteur local : runtime\llama (tools\build_llama.ps1 s'il manque / if missing)
    3. PyInstaller : packaging\GardienRGPD.spec, construction propre / clean build -> dist\GardienRGPD
    4. Licences (échec si un composant livré n'a pas son texte), THIRD_PARTY.md, LISEZMOI.txt ; aucun chemin du
       poste de construction dans le paquet ; avec -WithModel : modèle dans models\ et portable.txt
       Licences (fails when a shipped component lacks its text), no build-machine path in the bundle
    5. Test de fumée / smoke test : llama-server --version, serveur MCP (initialize, tools/list, anonymize_text),
       GardienRGPD.exe selftest (toléré s'il n'existe pas / tolerated when missing)
    6. Archive dist\GardienRGPD-<version>-windows-x64.zip (+ -offline avec le modèle) et son .sha256

  Rien n'est installé sur le poste ; tout reste dans le dépôt (.venv, .build, build, dist).
  Nothing is installed system-wide; everything stays in the repository.

.PARAMETER SkipUI
  Ne reconstruit pas l'interface (src\gardien\web doit exister). Do not rebuild the UI.

.PARAMETER WithModel
  Chemin d'un fichier .gguf du catalogue (vérifié par SHA-256) : édition hors ligne pour clé USB, zip « -offline ».
  Path to a catalogue .gguf file (SHA-256 checked): offline USB edition, "-offline" zip.

.PARAMETER SkipSmoke
  Saute le test de fumée (déconseillé). Skip the smoke test (not recommended).

.EXAMPLE
  pwsh -File tools\build.ps1
.EXAMPLE
  pwsh -File tools\build.ps1 -SkipUI -WithModel D:\modeles\Olala-v1.0-mini-7A1B-q5_k_m.gguf
#>
[CmdletBinding()]
param(
  [switch]$SkipUI,
  [string]$WithModel,
  [switch]$SkipSmoke
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Py = Join-Path $Root '.venv\Scripts\python.exe'
$Helpers = Join-Path $Root 'tools\build_helpers.py'
$Smoke = Join-Path $Root 'tools\smoke_mcp.py'
$Dist = Join-Path $Root 'dist'
$App = Join-Path $Dist 'GardienRGPD'
$env:PYTHONUTF8 = '1'
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch { }

$script:Total = 6
$script:Summary = New-Object System.Collections.Generic.List[string]
$script:Clock = [Diagnostics.Stopwatch]::StartNew()
$script:StepClock = $null

function Step([int]$n, [string]$title) {
  if ($script:StepClock) { Write-Host ("      ({0:n0} s)" -f $script:StepClock.Elapsed.TotalSeconds) -ForegroundColor DarkGray }
  $script:StepClock = [Diagnostics.Stopwatch]::StartNew()
  Write-Host ''
  Write-Host ("[{0}/{1}] {2}" -f $n, $script:Total, $title) -ForegroundColor Cyan
}
function Ok([string]$msg) { Write-Host "  OK    $msg" -ForegroundColor Green; $script:Summary.Add("OK    $msg") }
function Note([string]$msg) { Write-Host "  NOTE  $msg" -ForegroundColor Yellow; $script:Summary.Add("NOTE  $msg") }
function Fail([string]$msg) {
  Write-Host "  ERREUR / ERROR : $msg" -ForegroundColor Red
  throw "build.ps1 : $msg"
}
function Invoke-Checked([string]$what, [scriptblock]$block) {
  & $block
  if ($LASTEXITCODE -ne 0) { Fail "$what (code $LASTEXITCODE)" }
}

# --- 0. Prérequis / prerequisites --------------------------------------------------------------------------------
Write-Host "Gardien RGPD Local : construction / build ($Root)" -ForegroundColor Cyan
if (-not (Test-Path $Py)) { Fail "environnement Python absent / Python environment missing: lancez / run 'uv sync' dans / in $Root" }
& $Py -c "import PyInstaller, webview, mcp, gdprguardian"
if ($LASTEXITCODE -ne 0) { Fail "dépendances incomplètes / incomplete dependencies: lancez / run 'uv sync'" }
$Version = (& $Py $Helpers version | Select-Object -Last 1).Trim()
if (-not $Version) { Fail 'version introuvable / version not found (src\gardien\__init__.py)' }
Write-Host "  version $Version"
$ModelName = $null
if ($WithModel) {
  if (-not (Test-Path $WithModel -PathType Leaf)) { Fail "modèle introuvable / model not found: $WithModel" }
  Write-Host '  vérification du modèle / checking the model (SHA-256, environ 20 s / about 20 s)'
  $ModelName = (& $Py $Helpers verify-model $WithModel | Select-Object -Last 1)
  if ($LASTEXITCODE -ne 0 -or -not $ModelName) { Fail "modèle refusé / model rejected: $WithModel (taille ou SHA-256 hors catalogue / size or SHA-256 not in the catalogue)" }
  $ModelName = $ModelName.Trim()
  Ok "modèle vérifié / model verified: $ModelName"
}

Push-Location $Root
try {
  # --- 1. Interface / UI ------------------------------------------------------------------------------------------
  Step 1 'Interface (frontend)'
  $WebIndex = Join-Path $Root 'src\gardien\web\index.html'
  if ($SkipUI) {
    if (-not (Test-Path $WebIndex)) { Fail "interface absente / UI missing: $WebIndex ; relancez sans -SkipUI / rerun without -SkipUI" }
    Note 'interface non reconstruite (-SkipUI) / UI not rebuilt'
  } else {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Fail 'npm introuvable : installez Node.js 22 ou plus / npm not found: install Node.js 22+' }
    Push-Location (Join-Path $Root 'frontend')
    try {
      Invoke-Checked 'npm ci' { npm ci --no-audit --no-fund }
      Invoke-Checked 'npm run build' { npm run build }
    } finally { Pop-Location }
    if (-not (Test-Path $WebIndex)) { Fail "npm run build n'a pas produit / did not produce $WebIndex" }
    Ok 'interface construite / UI built (src\gardien\web)'
  }

  # --- 2. Moteur local / local engine -----------------------------------------------------------------------------
  Step 2 'Moteur local / local engine (runtime\llama)'
  $Llama = Join-Path $Root 'runtime\llama\llama-server.exe'
  if (-not (Test-Path $Llama)) {
    Write-Host '  runtime\llama absent : construction / building (tools\build_llama.ps1, 10 à 30 min / 10 to 30 min)'
    & (Join-Path $Root 'tools\build_llama.ps1')
    if (-not (Test-Path $Llama)) { Fail "tools\build_llama.ps1 n'a pas produit / did not produce $Llama" }
  }
  $BuildInfo = Get-Content (Join-Path $Root 'runtime\llama\BUILD.json') -Raw -Encoding UTF8 | ConvertFrom-Json
  $ConfigText = Get-Content (Join-Path $Root 'src\gardien\config.py') -Raw -Encoding UTF8
  $Pinned = [regex]::Match($ConfigText, 'LLAMA_FORK_COMMIT\s*=\s*"([0-9a-f]+)"')
  if ($Pinned.Success -and $BuildInfo.commit -ne $Pinned.Groups[1].Value) {
    Note ("runtime\llama vient du commit {0}, config.py attend {1} / built from another commit: relancez / rerun tools\build_llama.ps1" -f $BuildInfo.commit, $Pinned.Groups[1].Value)
  } else {
    Ok ("moteur local / local engine: fork {0} ({1})" -f $BuildInfo.commit.Substring(0, 8), $BuildInfo.toolchain)
  }

  # --- 3. PyInstaller -----------------------------------------------------------------------------------------------
  Step 3 'PyInstaller (packaging\GardienRGPD.spec)'
  & $Py (Join-Path $Root 'tools\gen_third_party.py') --check
  if ($LASTEXITCODE -ne 0) { Note "THIRD_PARTY.md périmé / stale: lancez / run tools\gen_third_party.py --write" }
  & $Py (Join-Path $Root 'tools\gen_taxonomy_table.py') --check
  if ($LASTEXITCODE -ne 0) { Note "docs\GOUVERNANCE.md périmé / stale: lancez / run tools\gen_taxonomy_table.py --write" }
  Invoke-Checked 'PyInstaller' {
    & $Py -m PyInstaller --noconfirm --clean --log-level WARN `
      --distpath $Dist --workpath (Join-Path $Root 'build\pyinstaller') (Join-Path $Root 'packaging\GardienRGPD.spec')
  }
  foreach ($exe in 'GardienRGPD.exe', 'GardienRGPD-mcp.exe') {
    if (-not (Test-Path (Join-Path $App $exe))) { Fail "$exe absent de / missing from $App" }
  }
  $Size = (Get-ChildItem $App -Recurse -File | Measure-Object -Property Length -Sum).Sum
  Ok ("dist\GardienRGPD : 2 exécutables / executables, {0:n0} Mo / MB" -f ($Size / 1MB))

  # --- 4. Licences, LISEZMOI, modèle / licences, readme, model ------------------------------------------------------
  Step 4 'Licences, LISEZMOI.txt'
  Copy-Item (Join-Path $Root 'LICENSE') (Join-Path $App 'LICENSE.txt')
  Copy-Item (Join-Path $Root 'THIRD_PARTY.md') (Join-Path $App 'THIRD_PARTY.md')
  $Lic = Join-Path $App 'licenses'
  Copy-Item (Join-Path $Root 'licenses') $Lic -Recurse
  # Moteur local : fork, composants compilés avec lui, avis par fichier, llvm-mingw, winpthreads, amorçage mingw-w64
  # (produits par tools\build_llama.ps1). Local engine: fork, bundled components, per-file notices, toolchain runtime.
  $LlamaLicenses = Join-Path $Root 'runtime\llama\licenses'
  $Expected = 'llama.cpp-LICENSE.txt', 'cpp-httplib-LICENSE.txt', 'nlohmann-json-LICENSE.txt', 'rotate-bits-LICENSE.txt',
              'sha256-LICENSE.txt', 'xxhash-LICENSE.txt', 'ggml-cpu-file-notices.txt', 'llvm-mingw-LICENSE.txt',
              'winpthreads-COPYING.txt', 'mingw-w64-runtime-COPYING.txt'
  $Absent = @($Expected | Where-Object { -not (Test-Path (Join-Path $LlamaLicenses $_)) })
  if ($Absent.Count -gt 0) {
    Fail ("licences du moteur local absentes / local engine licences missing: {0} ; relancez / rerun tools\build_llama.ps1" -f ($Absent -join ', '))
  }
  New-Item -ItemType Directory -Force (Join-Path $Lic 'llama.cpp') | Out-Null
  Copy-Item (Join-Path $LlamaLicenses '*') (Join-Path $Lic 'llama.cpp')
  Invoke-Checked 'licences des dépendances / dependency licences' {
    & $Py (Join-Path $Root 'tools\gen_third_party.py') --collect-licenses $Lic
  }
  Invoke-Checked 'LISEZMOI.txt' {
    & $Py $Helpers text (Join-Path $Root 'packaging\LISEZMOI.txt') (Join-Path $App 'LISEZMOI.txt') --version $Version
  }
  if ($ModelName) {
    $Models = Join-Path $App 'models'
    New-Item -ItemType Directory -Force $Models | Out-Null
    Write-Host "  copie du modèle / copying the model -> models\$ModelName"
    Copy-Item $WithModel (Join-Path $Models $ModelName)
    Invoke-Checked 'portable.txt' {
      & $Py $Helpers text (Join-Path $Root 'packaging\portable.txt') (Join-Path $App 'portable.txt') --version $Version
    }
    Ok "édition hors ligne / offline edition: models\$ModelName + portable.txt"
  }
  Ok 'licences et LISEZMOI.txt / licences and readme'
  # Aucun fichier livré ne cite le dépôt ni le profil Windows de qui construit (les DLL du moteur, l'archive Python
  # des exécutables et les ZIP compris). Sur un exécuteur hébergé par GitHub, le profil est le compte partagé
  # C:\Users\runneradmin, sans nom de personne, que des roues de l'amont construites sur GitHub Actions citent déjà
  # (ahocorasick_rs, cryptography, pydantic_core, python_calamine, rpds) : seul le dépôt y est cherché. Un exécuteur
  # auto-hébergé (RUNNER_ENVIRONMENT = self-hosted) garde le contrôle du profil, comme un poste de développement.
  # No shipped file quotes the repository or the builder's Windows profile. On a GitHub-hosted runner the profile is
  # the shared runneradmin account, with no person's name, already quoted by upstream wheels built on GitHub Actions:
  # only the repository is searched there. A self-hosted runner keeps the profile check, like a developer machine.
  $Needles = @($Root)
  $GitHubHosted = $env:GITHUB_ACTIONS -eq 'true' -and $env:RUNNER_ENVIRONMENT -ne 'self-hosted'
  if ($env:USERPROFILE -and -not $GitHubHosted) { $Needles += $env:USERPROFILE }
  Invoke-Checked 'chemins du poste de construction / build-machine paths' { & $Py $Helpers scan-paths $App @Needles }
  Ok 'aucun chemin du poste de construction / no build-machine path'

  # --- 5. Test de fumée / smoke test --------------------------------------------------------------------------------
  Step 5 'Test de fumée / smoke test'
  if ($SkipSmoke) {
    Note 'test de fumée sauté (-SkipSmoke) / smoke test skipped'
  } else {
    Invoke-Checked 'llama-server --version' { & $Py $Smoke llama $App }
    Ok 'llama-server démarre depuis le paquet / starts from the bundle'
    Invoke-Checked 'serveur MCP / MCP server' { & $Py $Smoke mcp (Join-Path $App 'GardienRGPD-mcp.exe') }
    Ok 'serveur MCP : poignée de main, 7 outils, anonymize_text, arrêt en fin de stdin / MCP server checks'
    $SelfOut = & $Py $Smoke selftest (Join-Path $App 'GardienRGPD.exe')
    $SelfCode = $LASTEXITCODE
    $SelfOut | ForEach-Object { Write-Host "  $_" }
    if ($SelfCode -ne 0) { Fail 'GardienRGPD.exe selftest' }
    if (($SelfOut -join "`n") -match 'absente') {
      Note "GardienRGPD.exe selftest : sous-commande absente, non testée / sub-command missing, not tested"
    } else {
      Ok 'GardienRGPD.exe selftest'
    }
  }

  # --- 6. Archive ----------------------------------------------------------------------------------------------------
  Step 6 'Archive zip'
  $Suffix = ''
  if ($ModelName) { $Suffix = '-offline' }
  $Zip = Join-Path $Dist ("GardienRGPD-{0}-windows-x64{1}.zip" -f $Version, $Suffix)
  Invoke-Checked 'zip' { & $Py $Helpers zip $App $Zip }
  Ok ("archive : {0} (+ .sha256)" -f (Split-Path $Zip -Leaf))
} finally {
  Pop-Location
}

if ($script:StepClock) { Write-Host ("      ({0:n0} s)" -f $script:StepClock.Elapsed.TotalSeconds) -ForegroundColor DarkGray }
Write-Host ''
Write-Host ("Bilan / summary ({0:n0} s)" -f $script:Clock.Elapsed.TotalSeconds) -ForegroundColor Cyan
$script:Summary | ForEach-Object { Write-Host "  $_" }
Write-Host "  -> $App"
