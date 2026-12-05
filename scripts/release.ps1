<#
.SYNOPSIS
  KKQuant desktop: one-command build + publish to Gitee (Windows).

.DESCRIPTION
  1. bump version in package.json / tauri.conf.json / Cargo.toml / Cargo.lock
  2. quality gates: pytest, vitest, vue-tsc
  3. sync working tree to a build copy that already has compiled cargo deps
  4. npx vite build + npx tauri build (msi + nsis)
  5. copy bundles back into the repo, commit + annotated tag, push
  6. create / reuse the Gitee release, upload assets, verify download size

  Why a build copy: a release cargo build inside the normal repo runs out of
  memory on this machine (rustc-LLVM OOM). F:\kkbuild keeps the compiled
  dependencies, so only the changed crate is rebuilt.

.PARAMETER Version
  Release version without the leading v, e.g. 1.0.45.

.PARAMETER SkipTests
  Skip pytest / vitest / vue-tsc (not recommended for a real release).

.PARAMETER SkipBuild
  Reuse the bundles already under the build dir.

.PARAMETER NoPush
  Stop after the local commit + tag (no git push, no Gitee release).

.PARAMETER DryRun
  Print the plan and exit without touching anything.

.PARAMETER BuildDir
  Build copy with warm cargo target dir. Defaults to F:\kkbuild.

.EXAMPLE
  scripts\release.bat 1.0.45

.EXAMPLE
  pwsh scripts\release.ps1 -Version 1.0.45 -SkipTests -SkipBuild
#>
[CmdletBinding()]
param(
  [Parameter(Position = 0)][string]$Version = '',
  [switch]$SkipTests,
  [switch]$SkipBuild,
  [switch]$NoPush,
  [switch]$DryRun,
  [string]$BuildDir = 'F:\kkbuild',
  [string]$Owner = 'qink3636',
  [string]$Repo = 'kkquant-desktop',
  # Artifacts go to a separate PUBLIC repo: once the source repo is private,
  # release download links require login and the client cannot fetch anything.
  [string]$ReleaseOwner = 'qink3636',
  [string]$ReleaseRepo = 'kkquant-releases'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Step([string]$text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }
function Ok([string]$text) { Write-Host "   $text" -ForegroundColor Green }
function Fail([string]$text) { Write-Host "ERROR: $text" -ForegroundColor Red; exit 1 }

if (-not $Version) {
  Fail 'usage: release.ps1 -Version 1.0.45 [-SkipTests] [-SkipBuild] [-NoPush] [-DryRun]'
}
if ($Version -notmatch '^\d+\.\d+\.\d+$') { Fail "bad version '$Version' (expected like 1.0.45)" }
$tag = "v$Version"
# Files this script rewrites for a release. Only these are committed: other dirty
# files belong to parallel work and must never be swept into the release commit.
$releasePaths = @(
  'package.json',
  'src-tauri/tauri.conf.json',
  'src-tauri/Cargo.toml',
  'src-tauri/Cargo.lock',
  'README.md',
  'SECURITY.md',
  'updates/desktop-latest.json',
  'updates/core-package.json'
)

function Set-FirstMatch([string]$text, [System.Text.RegularExpressions.Regex]$re,
                        [string]$value, [int]$startAt = 0) {
  # Rewrite only the first match at/after startAt. [regex]::Replace(...) with
  # an evaluator has no count parameter (the 4th arg is RegexOptions), so using
  # it silently rewrites every match - once rewrote the whole Cargo.lock.
  $m = $re.Match($text, $startAt)
  if (-not $m.Success) { return $null }
  return $text.Substring(0, $m.Index) + $value + $text.Substring($m.Index + $m.Length)
}

function Update-Version([string]$ver) {
  $pkg = Join-Path $root 'package.json'
  $conf = Join-Path $root 'src-tauri\tauri.conf.json'
  $toml = Join-Path $root 'src-tauri\Cargo.toml'
  $lock = Join-Path $root 'src-tauri\Cargo.lock'
  $jsonRe = [regex]'("version"\s*:\s*")[^"]+(")'

  foreach ($path in @($pkg, $conf)) {
    $text = [IO.File]::ReadAllText($path, [Text.Encoding]::UTF8)
    $m = $jsonRe.Match($text)
    if (-not $m.Success) { Fail "no version field in $path" }
    $value = $m.Groups[1].Value + $ver + $m.Groups[2].Value
    $text = Set-FirstMatch $text $jsonRe $value
    [IO.File]::WriteAllText($path, $text, $utf8)
  }

  $text = [IO.File]::ReadAllText($toml, [Text.Encoding]::UTF8)
  $text2 = Set-FirstMatch $text ([regex]'(?m)^version\s*=\s*"[^"]+"') ('version = "' + $ver + '"')
  if ($null -eq $text2) { Fail 'no version line in Cargo.toml' }
  [IO.File]::WriteAllText($toml, $text2, $utf8)

  $text = [IO.File]::ReadAllText($lock, [Text.Encoding]::UTF8)
  $anchor = 'name = "k-desktop-unified"'
  $pos = $text.IndexOf($anchor)
  if ($pos -lt 0) { Fail 'Cargo.lock: package k-desktop-unified not found' }
  $text2 = Set-FirstMatch $text ([regex]'(?m)^version = "[^"]+"') ('version = "' + $ver + '"') $pos
  if ($null -eq $text2) { Fail 'Cargo.lock: no version line after the package anchor' }
  [IO.File]::WriteAllText($lock, $text2, $utf8)

  # Human-readable version surfaces that used to drift from the 4 machine sources.
  # 校验"结果等于目标版本"而不是"文本有变化"：版本已手动 bump 到位时替换是空操作，
  # 用 -eq $text 判断会误报 README badge / SECURITY 行找不到。
  $readme = Join-Path $root 'README.md'
  $text = [IO.File]::ReadAllText($readme, [Text.Encoding]::UTF8)
  $badgeRe = [regex]'(?<=img\.shields\.io/badge/version-)[0-9.]+(?=-blue)'
  if (-not $badgeRe.IsMatch($text)) { Fail 'README.md: version badge not found' }
  $text2 = $badgeRe.Replace($text, $ver, 1)
  if ($badgeRe.Match($text2).Value -ne $ver) { Fail 'README.md: version badge not rewritten' }
  [IO.File]::WriteAllText($readme, $text2, $utf8)

  $security = Join-Path $root 'SECURITY.md'
  $text = [IO.File]::ReadAllText($security, [Text.Encoding]::UTF8)
  $majorMinor = [regex]::Match($ver, '^(\d+\.\d+)').Groups[1].Value
  # 行尾用 lookahead 吃掉 \r：仓库检出是 CRLF，.NET 多行模式的 $ 匹配不到 \r 之前的位置；
  # 若把 \r 纳入匹配体，替换会顺手把 CRLF 改成 LF。
  $rowRe = [regex]'(?m)^\| \d+\.\d+\.x \| 支持 \|(?=[ \t]*\r?$)'
  if (-not $rowRe.IsMatch($text)) { Fail 'SECURITY.md: supported-version row not found' }
  $text2 = $rowRe.Replace($text, "| $majorMinor.x | 支持 |", 1)
  if ($rowRe.Match($text2).Value -ne ("| $majorMinor.x | 支持 |")) { Fail 'SECURITY.md: supported-version row not rewritten' }
  [IO.File]::WriteAllText($security, $text2, $utf8)
}

function Get-GiteeToken {
  if ($env:GITEE_TOKEN) { return $env:GITEE_TOKEN }
  $f = Join-Path $env:USERPROFILE '.git-credentials'
  if (-not (Test-Path $f)) { Fail 'no Gitee token: set $env:GITEE_TOKEN or save gitee.com credentials' }
  $line = Get-Content $f | Where-Object { $_ -match 'gitee\.com' } | Select-Object -First 1
  if (-not $line) { Fail '.git-credentials has no gitee.com entry' }
  return [regex]::Match($line, 'https://([^:]+):([^@]+)@').Groups[2].Value
}

function Get-ReleaseNotes([string]$ver) {
  $md = Join-Path $root "docs\release-notes\$tag.md"
  if (Test-Path $md) { return [IO.File]::ReadAllText($md, [Text.Encoding]::UTF8) }
  $commits = git log --pretty=format:'- %s' -n 15
  return @"
## KKQuant $ver

Windows x64 installer (msi / exe), built $(Get-Date -Format 'yyyy-MM-dd').

### Changes
$commits

> Auto-update service is not deployed; download the installer manually.
"@
}

function Invoke-TauriBuildWithRetry {
  # Windows 错误 1224（user-mapped section open）：rustc 写入 .o 时文件正被
  # 其他进程映射——常见于并发构建，或杀软/索引器扫描刚写出的产物。
  # 清掉冲突 crate 的 deps/.fingerprint 后重试一次，避免整轮发布中断。
  param([string]$Dir, [string]$LogPath)
  for ($attempt = 1; $attempt -le 2; $attempt++) {
    & cmd.exe /c ('npx tauri build > "' + $LogPath + '" 2>&1')
    $code = $LASTEXITCODE
    if ($code -eq 0) { return 0 }

    $text = ''
    if (Test-Path $LogPath) { $text = [IO.File]::ReadAllText($LogPath) }
    if ($attempt -eq 1 -and $text -match 'user-mapped section open') {
      Write-Host '   产物写入被占用（Windows 1224），清理冲突 crate 后重试一次...'
      $target = Join-Path $Dir 'src-tauri\target\release'
      $crates = @()
      foreach ($m in [regex]::Matches($text, 'deps\\([^\\]+)-[0-9a-f]{16}')) {
        $crate = $m.Groups[1].Value
        if ($crates -notcontains $crate) { $crates += $crate }
      }
      foreach ($crate in $crates) {
        Get-ChildItem (Join-Path $target 'deps') -Filter ($crate + '-*') -ErrorAction SilentlyContinue |
          Remove-Item -Force -ErrorAction SilentlyContinue
        Get-ChildItem (Join-Path $target '.fingerprint') -Filter ($crate + '-*') -ErrorAction SilentlyContinue |
          Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
      }
      Start-Sleep -Seconds 3
      continue
    }
    return $code
  }
  return 1
}

# ---------------------------------------------------------------- 0. preflight
Step "release $tag"
Write-Host "   repo      : $root"
Write-Host "   build dir : $BuildDir"
Write-Host "   skip tests: $($SkipTests.IsPresent)  skip build: $($SkipBuild.IsPresent)  push: $(-not $NoPush)"

Step '0/8 preflight'
Set-Location $root
$dirty = @(git status --porcelain)
# Only block on files this script will rewrite; parallel work-in-progress is fine
# because the commit step below stages an explicit whitelist.
$blocking = @($dirty | Where-Object { $_ -and ($_.Substring(3).Trim('"') -in $releasePaths) })
if ($blocking.Count -gt 0) {
  Fail ("uncommitted changes in release files, resolve them first:`n" + ($blocking -join "`n"))
}
Ok 'release files clean'
$current = (git describe --tags --abbrev=0 2>$null)
Ok "current tag: $(if ($current) { $current } else { '(none)' })"
if ($DryRun) {
  Ok "dry-run: would bump to $Version, build in $BuildDir, tag $tag and publish"
  Write-Host '   note: --dry-run stops here, nothing was changed'
  exit 0
}

# ---------------------------------------------------------------- 1. version
Step "1/8 bump version -> $Version"
Update-Version $Version
Ok 'package.json / tauri.conf.json / Cargo.toml / Cargo.lock / README badge / SECURITY.md updated'
Write-Host '   note: README download section still points to the last published artifact;'
Write-Host '         update it manually after the release asset is uploaded.' -ForegroundColor Yellow

# ---------------------------------------------------------------- 2. gates
Step '2/8 quality gates'
if ($SkipTests) {
  Ok 'skipped by -SkipTests'
} else {
  $py = Join-Path $root 'quant-desk\.venv\Scripts\python.exe'
  Push-Location (Join-Path $root 'quant-desk')
  try {
    & $py -m pytest -q
    if ($LASTEXITCODE -ne 0) { Fail 'pytest failed' }
    Ok 'pytest ok'
  } finally { Pop-Location }

  Push-Location $root
  try {
    $env:NODE_OPTIONS = '--max-old-space-size=3072'
    npx vue-tsc --noEmit
    if ($LASTEXITCODE -ne 0) { Fail 'vue-tsc failed' }
    Ok 'vue-tsc ok'
    npx vitest run
    if ($LASTEXITCODE -ne 0) { Fail 'vitest failed' }
    Ok 'vitest ok'
  } finally { Pop-Location }
}

# ------------------------------------- 2.5 client staging + private core + scan
Step '2.5/8 stage client src / build kernel package / scan artifacts'
Push-Location $root
try {
  $py = Join-Path $root 'quant-desk\.venv\Scripts\python.exe'
  if (-not (Test-Path $py)) { $py = 'python' }
  & $py (Join-Path $root 'quant-desk\scripts\stage_client_src.py')
  if ($LASTEXITCODE -ne 0) { Fail 'stage_client_src failed' }
  if (-not $SkipBuild) {
    & $py (Join-Path $root 'quant-desk\scripts\build_core.py')
    if ($LASTEXITCODE -ne 0) { Fail 'build_core failed' }
    # The installer only ships the descriptor: pin url/sha256/size into
    # updates/core-package.json, which tauri bundles as resources/core-package.json.
    # The engine downloads the archive on first launch from that descriptor.
    $srcPkg = Join-Path $root 'dist-kkcore\core-package.json'
    if (-not (Test-Path $srcPkg)) { Fail "kernel descriptor missing: $srcPkg" }
    $pkg = Get-Content $srcPkg -Raw -Encoding UTF8 | ConvertFrom-Json
    $pkg.url = "https://gitee.com/$ReleaseOwner/$ReleaseRepo/releases/download/$tag/kkcore-${Version}-win-x64.zip"
    $destPkg = Join-Path $root 'updates\core-package.json'
    [IO.File]::WriteAllText($destPkg, (($pkg | ConvertTo-Json -Depth 4) + "`n"), $utf8)
    Ok ("kernel package {0:N1} MB -> {1}" -f ($pkg.size / 1MB), $pkg.url)
  }
  & $py (Join-Path $root 'quant-desk\scripts\check_release_artifacts.py') `
    (Join-Path $root 'src-tauri\resources\client\quant-desk')
  if ($LASTEXITCODE -ne 0) { Fail 'release artifacts scan failed: client payload contains private modules' }
  Ok 'client payload is public-only; kkcore binary ready'
} finally { Pop-Location }

# ---------------------------------------------------------------- 3. sync
Step "3/8 sync source -> $BuildDir"
if ($SkipBuild) {
  Ok 'skipped by -SkipBuild'
} else {
  if (-not (Test-Path $BuildDir)) { Fail "build dir not found: $BuildDir" }
  $ex = @(
    (Join-Path $root '.git'),
    (Join-Path $root 'node_modules'),
    (Join-Path $root 'dist'),
    (Join-Path $root 'src-tauri\target'),
    (Join-Path $root 'quant-desk\.venv'),
    (Join-Path $root 'quant-desk\web\node_modules'),
    (Join-Path $root '.idea'),
    (Join-Path $root '.workbuddy')
  )
  $rc = @($root, $BuildDir, '/E', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/R:1', '/W:1', '/XD') + $ex
  & robocopy @rc | Out-Null
  if ($LASTEXITCODE -ge 8) { Fail "robocopy failed (exit $LASTEXITCODE)" }
  Ok 'source synced'
}

# ---------------------------------------------------------------- 4. build
$buildLog = Join-Path $BuildDir "build-$tag.log"
$confPath = Join-Path $BuildDir 'src-tauri\tauri.conf.json'
Step '4/8 frontend + tauri bundle'
if ($SkipBuild) {
  Ok "reusing existing bundles, log: $buildLog"
} else {
  Get-Process k-desktop-unified -ErrorAction SilentlyContinue | Stop-Process -Force

  # 同一个 target 目录上并发跑 cargo/rustc 会触发 Windows 1224，先确认没有别的构建
  $busy = @(Get-CimInstance Win32_Process -Filter "Name='cargo.exe' OR Name='rustc.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -like ('*' + $BuildDir + '*') })
  if ($busy.Count -gt 0) {
    $pids = ($busy | ForEach-Object { $_.ProcessId }) -join ', '
    Fail "仍有构建在占用 $BuildDir（PID $pids），请等待其结束或先终止后再发布"
  }

  # release.ps1 之间的互斥：锁文件记 PID，异常退出时下一次会给出明确提示
  $lockPath = Join-Path $BuildDir '.build.lock'
  if (Test-Path $lockPath) {
    $holder = Get-Content $lockPath -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($holder -and (Get-Process -Id $holder -ErrorAction SilentlyContinue)) {
      Fail "另一个 release 构建仍在运行（PID $holder），锁文件：$lockPath"
    }
  }
  Set-Content -Path $lockPath -Value $PID

  Push-Location $BuildDir
  try {
    $env:NODE_OPTIONS = '--max-old-space-size=3072'
    Write-Host '   vite build...'
    npx vite build
    if ($LASTEXITCODE -ne 0) { Fail 'vite build failed' }

    # tauri would rerun "npm run build" (vue-tsc + vite) which we just did;
    # blank it out in the build copy only, the repo keeps the real command.
    $text = [IO.File]::ReadAllText($confPath, [Text.Encoding]::UTF8)
    $text = [regex]::Replace($text, '("beforeBuildCommand"\s*:\s*")[^"]*(")', {
        param($m) $m.Groups[1].Value + $m.Groups[2].Value }, 1)
    [IO.File]::WriteAllText($confPath, $text, $utf8)

    $env:CARGO_BUILD_JOBS = '2'
    Write-Host "   tauri build (log: $buildLog), this takes a while..."
    # Windows PowerShell 5.1 wraps every native stderr line in an ErrorRecord,
    # and with $ErrorActionPreference='Stop' one cargo warning aborts the script
    # even though the build succeeds. Let cmd.exe do the redirection.
    $code = Invoke-TauriBuildWithRetry -Dir $BuildDir -LogPath $buildLog
    if ($code -ne 0) { Fail "tauri build failed (exit $code), see $buildLog" }
  } finally {
    Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    Pop-Location
  }
  Ok 'bundles built'
}

# Keep release artifacts on the shared installer naming rule:
#   KKQuant_<version>_x64_setup.exe
$normalizer = Join-Path $BuildDir 'scripts\normalize_bundle.ps1'
if (Test-Path -LiteralPath $normalizer) {
  & powershell -NoProfile -ExecutionPolicy Bypass -File $normalizer
  if ($LASTEXITCODE -ne 0) { Fail 'installer rename failed' }
  Ok 'installer renamed'
} else {
  Write-Host "   WARN: normalizer missing in build dir: $normalizer" -ForegroundColor Yellow
}

# ---------------------------------------------------------------- 5. collect
Step '5/8 collect bundles'
$bBundle = Join-Path $BuildDir 'src-tauri\target\release\bundle'
$msi = @(Get-ChildItem (Join-Path $bBundle 'msi') -Filter '*.msi' -ErrorAction SilentlyContinue |
         Sort-Object LastWriteTime -Descending)
$exe = @(Get-ChildItem (Join-Path $bBundle 'nsis') -Filter '*.exe' -ErrorAction SilentlyContinue |
         Sort-Object LastWriteTime -Descending)
if (-not $msi) { Fail "no msi under $bBundle\msi" }
if (-not $exe) { Fail "no exe under $bBundle\nsis" }
$msiPath = $msi[0].FullName
$exePath = $exe[0].FullName

foreach ($pair in @(@{ src = $msiPath; dst = 'msi' }, @{ src = $exePath; dst = 'nsis' })) {
  $dir = Join-Path $root "src-tauri\target\release\bundle\$($pair.dst)"
  New-Item -ItemType Directory -Force -Path $dir | Out-Null
  Copy-Item -LiteralPath $pair.src -Destination $dir -Force
}
Ok ("msi {0:N0} bytes" -f (Get-Item $msiPath).Length)
Ok ("exe {0:N0} bytes" -f (Get-Item $exePath).Length)

# 5.4 updater signature. When a signing key is configured (either the key
# itself or a path to it), the build must have produced <installer>.sig and we
# refresh the update manifest from it. Without a key there is nothing to sign
# with, so skip both the signature and the manifest refresh (never advertise a
# version whose signature we cannot produce) instead of failing the release.
$exeSigPath = "$exePath.sig"
# A shell opened before the key was configured still carries the old
# environment; fall back to the user-scope values so signing is never skipped
# just because the terminal is stale.
if (-not $env:TAURI_SIGNING_PRIVATE_KEY -and -not $env:TAURI_SIGNING_PRIVATE_KEY_PATH) {
  $userKeyPath = [Environment]::GetEnvironmentVariable('TAURI_SIGNING_PRIVATE_KEY_PATH', 'User')
  if ($userKeyPath) { $env:TAURI_SIGNING_PRIVATE_KEY_PATH = $userKeyPath }
  $userKeyPass = [Environment]::GetEnvironmentVariable('TAURI_SIGNING_PRIVATE_KEY_PASSWORD', 'User')
  if ($userKeyPass) { $env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD = $userKeyPass }
}
$hasSigningKey = [bool]($env:TAURI_SIGNING_PRIVATE_KEY -or $env:TAURI_SIGNING_PRIVATE_KEY_PATH)
if (-not $hasSigningKey) {
  Write-Host '   WARN: TAURI_SIGNING_PRIVATE_KEY not set, skipping updater signature + manifest refresh' -ForegroundColor Yellow
  Ok 'unsigned build (update channel not deployed)'
} else {
  if (-not (Test-Path -LiteralPath $exeSigPath)) {
    Fail "updater signature missing: $exeSigPath`nA signing key is configured, so the build must sign (see src-tauri/SIGNING.md)."
  }
  $exeSig = [IO.File]::ReadAllText($exeSigPath, [Text.Encoding]::UTF8).Trim()
  if (-not $exeSig) { Fail "updater signature file is empty: $exeSigPath" }
  Ok "updater signature OK ($($exeSig.Length) chars)"
}

# 5.4b refresh the update manifest from the signed artifact. Only write it
# after the signature check passes, so an unsigned build can never bump the
# manifest version.
$manifest = Join-Path $root 'updates\desktop-latest.json'
$updateUrl = "https://gitee.com/$ReleaseOwner/$ReleaseRepo/releases/download/$tag/KKQuant_${Version}_x64-setup.exe"
if ($hasSigningKey) {
  $manifestObj = [ordered]@{
    version  = $Version
    pub_date = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    platforms = [ordered]@{
      'windows-x86_64' = [ordered]@{
        signature = $exeSig
        url       = $updateUrl
      }
    }
  }
  $manifestJson = $manifestObj | ConvertTo-Json -Depth 6
  [IO.File]::WriteAllText($manifest, $manifestJson + "`n", $utf8)
  Ok "update manifest refreshed: $manifest -> $Version"
} else {
  Ok 'update manifest untouched (no signature)'
}

# 5.5 release manifest：固化版本 / commit / 指纹 / SHA256，供发布校验与取证
$py = Join-Path $root 'quant-desk\.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }
$manifestPath = Join-Path $root 'src-tauri\target\release\bundle\release-manifest.json'
& $py (Join-Path $root 'scripts\gen_release_manifest.py') `
  --version $Version `
  --artifacts (Join-Path $root 'src-tauri\target\release\bundle') `
  --out $manifestPath
if ($LASTEXITCODE -ne 0) { Fail 'release manifest failed' }
Ok "manifest: $manifestPath"

# ---------------------------------------------------------------- 6. git
Step '6/8 commit + tag'
# Stage only the files this script rewrites ($releasePaths defined at the top);
# git add -A used to sweep other sessions' work-in-progress into the release commit.
$unexpected = @(git status --porcelain | Where-Object {
  $_ -and ($_.Substring(3).Trim('"') -notin $releasePaths)
})
if ($unexpected.Count -gt 0) {
  # Not fatal: those belong to parallel work, they simply stay uncommitted.
  Write-Host '   WARN: dirty files outside the release set, left uncommitted:' -ForegroundColor Yellow
  $unexpected | ForEach-Object { Write-Host "         $_" -ForegroundColor Yellow }
}
foreach ($rel in $releasePaths) {
  if (Test-Path (Join-Path $root $rel)) { git add -- $rel }
}
$staged = git diff --cached --name-only
if ($staged) {
  git commit -m "chore(release): $tag" | Out-Null
  Ok "committed: chore(release): $tag"
} else {
  Ok 'nothing to commit'
}
$existingTag = git tag -l $tag
if ($existingTag) {
  Ok "tag $tag already exists, kept as is"
} else {
  git tag -a $tag -m "KKQuant $tag"
  Ok "tagged $tag"
}
if ($NoPush) {
  Ok 'git push skipped by -NoPush'
} else {
  git push origin master
  if ($LASTEXITCODE -ne 0) { Fail 'git push master failed' }
  # Always push the tag: a -NoPush run already created it locally, and skipping
  # the push there would leave the release page without a tag to point at.
  git push origin $tag
  if ($LASTEXITCODE -ne 0) { Fail 'git push tag failed' }
  Ok 'pushed master + tag'
}

if ($NoPush) {
  Step '7-8/8 skipped (-NoPush)'
  Write-Host "done: local only, tag $tag"
  exit 0
}

# ---------------------------------------------------------------- 7. release
Step '7/8 Gitee release'
$token = Get-GiteeToken
$headers = @{ Authorization = "token $token" }
# Artifacts go to the public ReleaseRepo; the source repo only carries code + tags
$api = "https://gitee.com/api/v5/repos/$ReleaseOwner/$ReleaseRepo"

$rels = Invoke-RestMethod "$api/releases?per_page=100" -Headers $headers -TimeoutSec 30
$rel = $rels | Where-Object { $_.tag_name -eq $tag } | Select-Object -First 1
if ($rel) {
  Ok "release exists (#$($rel.id)), assets will be appended"
} else {
  $body = Get-ReleaseNotes $Version
  $payload = @{
    tag_name         = $tag
    name             = "KKQuant $tag (Windows x64)"
    body             = $body
    target_commitish = 'master'
  } | ConvertTo-Json
  $rel = Invoke-RestMethod -Method Post -Uri "$api/releases" -Headers $headers `
    -ContentType 'application/json; charset=utf-8' `
    -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 60
  Ok "release created (#$($rel.id))"
}

Write-Host '   uploading assets...'
$coreZip = Join-Path $root "dist-kkcore\kkcore-${Version}-win-x64.zip"
if (-not (Test-Path $coreZip)) { Fail "kernel archive missing: $coreZip (run build_core.py first)" }
$corePkgFile = Join-Path $root 'updates\core-package.json'
$assets = @(
  @{ path = $msiPath; name = "KKQuant_${Version}_x64_zh-CN.msi" },
  @{ path = $exePath; name = "KKQuant_${Version}_x64-setup.exe" },
  @{ path = $coreZip; name = "kkcore-${Version}-win-x64.zip" },
  @{ path = $corePkgFile; name = 'core-package.json' },
  @{ path = $manifestPath; name = 'release-manifest.json' }
)
foreach ($p in $assets) {
  if ((Get-Item $p.path).Length -gt 100MB) {
    Fail "asset $($p.name) exceeds the 100MB per-attachment limit; trim the kernel or split the upload"
  }
  $u = "$api/releases/$($rel.id)/attach_files?access_token=$token"
  $out = curl.exe -sS -X POST $u -F "file=@$($p.path);filename=$($p.name)" -w 'HTTP=%{http_code}'
  if ($out -notmatch 'HTTP=201') { Fail "upload $($p.name) failed: $out" }
  Ok "uploaded $($p.name)"
}

# 7.5 publish the updater manifest into the public release repo. The updater
# endpoint is <ReleaseRepo>/raw/master/desktop-latest.json, which keeps working
# after the source repo goes private. Only a signed build may bump it.
if ($hasSigningKey) {
  $manifestName = 'desktop-latest.json'
  $contentB64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes($manifest))
  $sha = $null
  try {
    $existing = Invoke-RestMethod "$api/contents/${manifestName}?ref=master&access_token=$token" -TimeoutSec 30
    if ($existing -is [array]) { $existing = $existing[0] }
    if ($existing.sha) { $sha = $existing.sha }
  } catch { $sha = $null }

  $payload = @{
    access_token = $token
    content      = $contentB64
    message      = "chore(update): desktop-latest.json -> $Version"
    branch       = 'master'
  }
  $method = 'Post'
  if ($sha) { $payload.sha = $sha; $method = 'Put' }
  $json = $payload | ConvertTo-Json -Compress
  Invoke-RestMethod -Method $method -Uri "$api/contents/$manifestName" `
    -ContentType 'application/json; charset=utf-8' `
    -Body ([Text.Encoding]::UTF8.GetBytes($json)) -TimeoutSec 60 | Out-Null
  Ok "updater manifest published: $manifestName -> $Version"
}

# ---------------------------------------------------------------- 8. verify
Step '8/8 verify downloads'
$rel2 = Invoke-RestMethod "$api/releases/$($rel.id)" -Headers $headers -TimeoutSec 30
$expect = @{
  "KKQuant_${Version}_x64_zh-CN.msi" = (Get-Item $msiPath).Length
  "KKQuant_${Version}_x64-setup.exe" = (Get-Item $exePath).Length
  "kkcore-${Version}-win-x64.zip"    = (Get-Item $coreZip).Length
}
$checked = 0
foreach ($a in $rel2.assets) {
  if (-not $expect.ContainsKey($a.name)) { continue }
  $head = curl.exe -sS -I -L $a.browser_download_url
  $len = [regex]::Match($head, 'Content-Length:\s*(\d+)').Groups[1].Value
  $want = $expect[$a.name]
  if ([int64]$len -ne [int64]$want) {
    Fail "asset $($a.name) size mismatch: remote $len / local $want"
  }
  Ok "$($a.name) OK ($len bytes)"
  $checked++
}
if ($checked -lt 2) { Write-Warning 'only some assets could be verified' }

Write-Host ''
Write-Host "done: https://gitee.com/$ReleaseOwner/$ReleaseRepo/releases/tag/$tag" -ForegroundColor Green
