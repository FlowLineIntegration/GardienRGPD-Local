<#
.SYNOPSIS
  Compile le moteur local d'Olala (fork llama.cpp d'OVHai) pour Windows x64, sans rien installer sur le poste.
  Builds Olala's local engine (OVHai's llama.cpp fork) for Windows x64, installing nothing system-wide.

.DESCRIPTION
  Chaîne portable dans .build\ : llvm-mingw (clang, lld, en-têtes mingw-w64 UCRT), CMake et Ninja (roues Python
  dans un venv uv). Le binaire choisit à l'exécution les instructions du processeur (GGML_CPU_ALL_VARIANTS) : il
  tourne sur tout PC x64 depuis 2013 (SSE4.2, AVX, AVX2, AVX-512). Sortie : runtime\llama\ (llama-server.exe et
  ses DLL, licences dans runtime\llama\licenses\), prête à être embarquée dans l'application.
  Portable toolchain in .build\: llvm-mingw, CMake and Ninja (Python wheels in a uv venv). Runtime CPU dispatch:
  runs on any x64 PC since 2013. Output: runtime\llama\ (licences in runtime\llama\licenses\), ready to be bundled.

  Sources et outils épinglés : commit du fork (FORK_SHA), version de llvm-mingw, versions exactes de CMake et Ninja.
  Le binaire n'est pas pour autant reproductible au bit près : ce n'est ni recherché ni vérifié.
  Pinned sources and tools: fork commit, llvm-mingw version, exact CMake and Ninja versions. The binary is not
  claimed to be bit-for-bit reproducible: this is neither a goal nor checked.

  Code de téléchargement : ce fork ne permet plus de l'exclure (LLAMA_CURL est ignoré ; common/download.cpp et
  cpp-httplib sont toujours compilés). La construction coupe HTTPS (LLAMA_OPENSSL=OFF, aucune bibliothèque TLS) et
  l'application lance llama-server hors ligne (--offline, modèle local par -m, jamais -hf ni --model-url).
  Download code: this fork no longer lets it be left out (LLAMA_CURL is ignored; common/download.cpp and cpp-httplib
  are always compiled). The build turns HTTPS off (LLAMA_OPENSSL=OFF, no TLS library) and the application starts
  llama-server offline (--offline, local model through -m, never -hf nor --model-url).

  Chemins : -ffile-prefix-map remplace les chemins absolus de la source, du dossier de construction et de la chaîne
  (cités par __FILE__ dans les messages d'assertion) par des noms neutres ; une vérification finale refuse tout
  binaire qui contiendrait encore le chemin du dépôt.
  Paths: -ffile-prefix-map replaces the absolute paths of the source, build folder and toolchain (quoted through
  __FILE__ in assertion messages) with neutral names; a final check rejects any binary still holding the repo path.
#>
param(
  [string]$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path,
  [string]$ForkSha = '55c22dca0c987f247c21b427c3b3a09e1a28187f',
  [string]$LlvmMingwTag = '20261117',
  [string]$CMakeVersion = '4.4.5',
  [string]$NinjaVersion = '1.13.2',
  [int]$Jobs = 20
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$Build = Join-Path $Root '.build'
$Out = Join-Path $Root 'runtime\llama'
New-Item -ItemType Directory -Force $Build, $Out | Out-Null

function Step($msg) { Write-Host "==> $msg" }
function Slash([string]$path) { return $path.Replace('\', '/') }

# 1. llvm-mingw ------------------------------------------------------------------------------------------------
$llvmName = "llvm-mingw-$LlvmMingwTag-ucrt-x86_64"
$llvm = Join-Path $Build $llvmName
if (-not (Test-Path (Join-Path $llvm 'bin\clang.exe'))) {
  Step "llvm-mingw $LlvmMingwTag"
  $zip = Join-Path $Build "$llvmName.zip"
  if (-not (Test-Path $zip)) {
    curl.exe -L --retry 10 --retry-all-errors -s -S -o $zip "https://github.com/mstorsjo/llvm-mingw/releases/download/$LlvmMingwTag/$llvmName.zip"
    if ($LASTEXITCODE -ne 0) { throw "téléchargement llvm-mingw : $LASTEXITCODE" }
  }
  tar.exe -xf $zip -C $Build
  if ($LASTEXITCODE -ne 0) { throw "extraction llvm-mingw : $LASTEXITCODE" }
}

# 2. CMake + Ninja (venv uv), versions exactes / exact versions -------------------------------------------------
# Le Python du venv ne sert qu'à porter les roues de CMake et Ninja (programmes natifs) : il n'entre pas dans le
# binaire. The venv's Python only carries the CMake and Ninja wheels (native programs): it does not reach the binary.
$venv = Join-Path $Build 'venv'
$venvPy = Join-Path $venv 'Scripts\python.exe'
$haveTools = (Test-Path (Join-Path $venv 'Scripts\cmake.exe')) -and (Test-Path (Join-Path $venv 'Scripts\ninja.exe'))
if ($haveTools) {
  $cmakeNow = ((& (Join-Path $venv 'Scripts\cmake.exe') --version) | Select-Object -First 1) -replace '^cmake version\s+', ''
  $ninjaNow = ((& (Join-Path $venv 'Scripts\ninja.exe') --version) | Select-Object -First 1)
  $haveTools = ($cmakeNow.Trim() -eq $CMakeVersion) -and ($ninjaNow.Trim().StartsWith($NinjaVersion))
}
if (-not $haveTools) {
  Step "CMake $CMakeVersion + Ninja $NinjaVersion"
  if (-not (Test-Path $venvPy)) { uv venv --python 3.12 $venv | Out-Host }
  uv pip install --python $venvPy "cmake==$CMakeVersion" "ninja==$NinjaVersion" | Out-Host
  if ($LASTEXITCODE -ne 0) { throw "installation de CMake et Ninja : $LASTEXITCODE" }
}

# 3. Source du fork, épinglée ---------------------------------------------------------------------------------
$src = Join-Path $Build 'llama.cpp-olala'
if (-not (Test-Path (Join-Path $src '.git'))) {
  Step "fork OVHai-LLM/llama.cpp @ $ForkSha"
  git clone --filter=blob:none https://github.com/OVHai-LLM/llama.cpp.git $src | Out-Host
}
# Le commit déjà présent : aucun accès réseau / commit already there: no network access.
git -C $src cat-file -e "$ForkSha^{commit}" 2>$null
if ($LASTEXITCODE -ne 0) { git -C $src fetch --quiet origin $ForkSha 2>$null }
git -C $src -c advice.detachedHead=false checkout --quiet $ForkSha
if ($LASTEXITCODE -ne 0) { throw "checkout $ForkSha" }

# 4. Configuration et compilation ------------------------------------------------------------------------------
$env:PATH = "$llvm\bin;$venv\Scripts;$env:PATH"
$bld = Join-Path $Build 'llama-cpu'
# Chemins absolus remplacés par des noms neutres (barres obliques : CMake et clang les acceptent sans échappement).
# Absolute paths replaced with neutral names (forward slashes: no escaping issue in CMake or clang).
$prefixMap = @(
  "-ffile-prefix-map=$(Slash $src)=llama.cpp",
  "-ffile-prefix-map=$(Slash $bld)=build",
  "-ffile-prefix-map=$(Slash $llvm)=llvm-mingw",
  "-ffile-prefix-map=$(Slash $Build)=.build"
) -join ' '
$cflags = "-D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00 $prefixMap"
Step 'configure (CPU, toutes variantes / all variants)'
cmake -S $src -B $bld -G Ninja `
  -DCMAKE_BUILD_TYPE=Release `
  -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ `
  "-DCMAKE_C_FLAGS=$cflags" `
  "-DCMAKE_CXX_FLAGS=$cflags" `
  -DBUILD_SHARED_LIBS=ON `
  -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON `
  -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_BORINGSSL=OFF -DLLAMA_BUILD_LIBRESSL=OFF `
  -DLLAMA_USE_PREBUILT_UI=OFF `
  -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=ON -DLLAMA_BUILD_SERVER=ON | Out-Host
if ($LASTEXITCODE -ne 0) { throw "cmake configure : $LASTEXITCODE" }

Step 'build llama-server, llama-bench'
cmake --build $bld --target llama-server llama-bench -j $Jobs | Out-Host
if ($LASTEXITCODE -ne 0) { throw "cmake build : $LASTEXITCODE" }

# 5. Recopie : exécutables, DLL du moteur, DLL d'exécution de llvm-mingw ---------------------------------------
Step "copie vers $Out"
Get-ChildItem $Out -File -Recurse -ErrorAction SilentlyContinue | Remove-Item -Force
$bin = Join-Path $bld 'bin'
Copy-Item (Join-Path $bin '*.exe'), (Join-Path $bin '*.dll') $Out
foreach ($dll in 'libc++.dll', 'libunwind.dll', 'libwinpthread-1.dll', 'libomp.dll') {
  $p = Join-Path $llvm "x86_64-w64-mingw32\bin\$dll"
  if (Test-Path $p) { Copy-Item $p $Out }
}

# 6. Licences de tout ce qui est compilé ou livré / licences of everything compiled or shipped --------------------
# Fork (MIT) ; composants tiers compilés dans libllama-common, libllama-server-impl et libmtmd : cpp-httplib (MIT),
# nlohmann/json (MIT), rotate-bits (MIT), sha256 (domaine public), xxHash (BSD-2-Clause, compilé dans la bibliothèque
# statique vendor-hash, lié seulement si utilisé) ; avis propres à deux fichiers de ggml-cpu (MIT) ; llvm-mingw
# (libc++, libunwind, libomp : Apache-2.0 WITH LLVM-exception) ; winpthreads (MIT et BSD-3-Clause, Lockless Inc.) ;
# code d'amorçage mingw-w64 lié dans chaque binaire (ZPL-2.1 et autres, voir le texte).
# Fork (MIT); third-party code compiled into the DLLs; per-file notices of two ggml-cpu files (MIT); llvm-mingw
# runtime DLLs; winpthreads (MIT and BSD-3-Clause); mingw-w64 start-up code linked into every binary.
$Lic = Join-Path $Out 'licenses'
New-Item -ItemType Directory -Force $Lic | Out-Null
$mingwShare = Join-Path $llvm 'x86_64-w64-mingw32\share\mingw32'
$licenceFiles = [ordered]@{
  'llama.cpp-LICENSE.txt'              = Join-Path $src 'LICENSE'
  'cpp-httplib-LICENSE.txt'            = Join-Path $src 'vendor\cpp-httplib\LICENSE'
  'nlohmann-json-LICENSE.txt'          = Join-Path $src 'licenses\LICENSE-jsonhpp'
  'rotate-bits-LICENSE.txt'            = Join-Path $src 'vendor\hash\rotate-bits\LICENSE.md'
  'sha256-LICENSE.txt'                 = Join-Path $src 'vendor\hash\sha256\LICENSE'
  'xxhash-LICENSE.txt'                 = Join-Path $src 'vendor\hash\xxhash\LICENSE'
  'llvm-mingw-LICENSE.txt'             = Join-Path $llvm 'LICENSE.TXT'
  'winpthreads-COPYING.txt'            = Join-Path $mingwShare 'COPYING.winpthreads.txt'
  'mingw-w64-runtime-COPYING.txt'      = Join-Path $mingwShare 'COPYING.MinGW-w64-runtime.txt'
}
foreach ($name in $licenceFiles.Keys) {
  $from = $licenceFiles[$name]
  if (-not (Test-Path $from)) { throw "licence introuvable / licence not found: $from" }
  Copy-Item $from (Join-Path $Lic $name)
}
# Avis portés par deux fichiers du fork, recopiés depuis la source épinglée (échec si elle a changé).
# Notices carried by two files of the fork, copied from the pinned source (fails if it changed).
$sgemmPath = Join-Path $src 'ggml\src\ggml-cpu\llamafile\sgemm.cpp'
$sgemm = @(Get-Content $sgemmPath -TotalCount 21 -Encoding UTF8)
if ($sgemm.Count -ne 21 -or $sgemm[0] -notmatch 'Copyright 2024 Mozilla Foundation' -or $sgemm[20] -notmatch 'SOFTWARE\.') {
  throw "avis de sgemm.cpp introuvable / sgemm.cpp notice not found"
}
$yarnLine = Select-String -Path (Join-Path $src 'ggml\src\ggml-cpu\ops.cpp') -SimpleMatch -Pattern 'MIT licensed. Copyright (c) 2023 Jeffrey Quesnelle and Bowen Peng.' | Select-Object -First 1
if (-not $yarnLine) { throw "avis YaRN de ops.cpp introuvable / ops.cpp YaRN notice not found" }
$lines = New-Object System.Collections.Generic.List[string]
$lines.Add('Avis propres à des fichiers du fork llama.cpp d''OVHai, compilés dans ggml-cpu-*.dll')
$lines.Add('Per-file notices of OVHai''s llama.cpp fork, compiled into ggml-cpu-*.dll')
$lines.Add("Commit $ForkSha")
$lines.Add('')
$lines.Add('1. ggml/src/ggml-cpu/llamafile/sgemm.cpp (en-tête recopié / header copied verbatim)')
$lines.Add('')
foreach ($line in $sgemm) { $lines.Add(($line -replace '^// ?', '')) }
$lines.Add('')
$lines.Add('2. ggml/src/ggml-cpu/ops.cpp, fonction rope_yarn / function rope_yarn')
$lines.Add('')
$lines.Add(($yarnLine.Line.Trim() -replace '^// ?', ''))
$lines.Add('')
$lines.Add('Texte de la licence MIT / MIT licence text:')
$lines.Add('')
foreach ($line in (Get-Content (Join-Path $src 'LICENSE') -Encoding UTF8 | Select-Object -Skip 4)) { $lines.Add($line) }
Set-Content -Encoding utf8 -Value $lines (Join-Path $Lic 'ggml-cpu-file-notices.txt')

# 7. Vérifications / checks -------------------------------------------------------------------------------------
# a. Aucun binaire ne cite le chemin du dépôt (ni en / ni en \) / no binary quotes the repository path.
$needles = @((Slash $Root), $Root.Replace('/', '\')) | Select-Object -Unique
$latin1 = [Text.Encoding]::GetEncoding(28591)
$leaks = @()
foreach ($file in Get-ChildItem $Out -File | Where-Object { $_.Extension -in '.dll', '.exe' }) {
  $text = $latin1.GetString([IO.File]::ReadAllBytes($file.FullName))
  foreach ($needle in $needles) {
    if ($text.IndexOf($needle, [StringComparison]::OrdinalIgnoreCase) -ge 0) { $leaks += "$($file.Name) : $needle" }
  }
}
if ($leaks.Count -gt 0) { throw ("chemin du dépôt dans les binaires / repository path in binaries:`n" + ($leaks -join "`n")) }
# b. Le lancement hors ligne dont dépend l'application existe / the offline switch the application relies on exists.
$help = (& (Join-Path $Out 'llama-server.exe') --help 2>&1) -join "`n"
if ($help -notmatch '--offline') { throw "llama-server --help ne propose pas --offline / does not offer --offline" }

@{ fork = 'https://github.com/OVHai-LLM/llama.cpp'; commit = $ForkSha; toolchain = $llvmName;
   cmake = $CMakeVersion; ninja = $NinjaVersion;
   flags = 'GGML_BACKEND_DL=ON GGML_CPU_ALL_VARIANTS=ON GGML_NATIVE=OFF LLAMA_OPENSSL=OFF LLAMA_USE_PREBUILT_UI=OFF BUILD_SHARED_LIBS=ON';
   file_prefix_map = 'source=llama.cpp build=build toolchain=llvm-mingw .build=.build';
   download_code = 'present (common/download.cpp, cpp-httplib, HTTP only); the app starts llama-server with --offline' } |
  ConvertTo-Json | Set-Content -Encoding utf8 (Join-Path $Out 'BUILD.json')

Get-ChildItem $Out | Select-Object Name, Length | Format-Table -AutoSize | Out-Host
& (Join-Path $Out 'llama-server.exe') --version
Step 'terminé / done'
