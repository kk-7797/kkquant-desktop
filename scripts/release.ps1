# 一键发版：前端构建 → Tauri 打包 → 替换 Gitee 发行版附件 → 校验字节数
#
# 用法：
#   powershell -ExecutionPolicy Bypass -File scripts\release.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\release.ps1 -Tag v1.0.2 -NotesFile notes.md -SkipBuild
#
# Token 解析顺序：$env:GITEE_TOKEN → %USERPROFILE%\.git-credentials 里 gitee.com 那条的密码段。
# 需要 Gitee 的 releases / 附件读写权限。

param(
  [string]$Owner = 'qink3636',
  [string]$Repo = 'kkquant-desktop',
  [string]$Tag = 'v1.0.2',
  [string]$Name = 'KK 量化 v1.0.2（Windows 安装包）',
  [string]$NotesFile = '',
  [switch]$SkipBuild,
  [switch]$KeepOldAssets
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$target = 'C:\kk-build-target'
$nsis = Join-Path $target 'release\bundle\nsis\KK量化_1.0.2_x64-setup.exe'
$msi = Join-Path $target 'release\bundle\msi\KK量化_1.0.2_x64_zh-CN.msi'
$override = Join-Path $target 'tauri-override-skip-frontend.json'

function Get-GiteeToken {
  if ($env:GITEE_TOKEN) { return $env:GITEE_TOKEN }
  $f = Join-Path $env:USERPROFILE '.git-credentials'
  if (-not (Test-Path $f)) { throw '找不到 Gitee token：设置 $env:GITEE_TOKEN，或在 .git-credentials 里存 gitee.com 凭据' }
  $line = Get-Content $f | Where-Object { $_ -match 'gitee\.com' } | Select-Object -First 1
  if (-not $line) { throw '.git-credentials 里没有 gitee.com 条目' }
  return [regex]::Match($line, 'https://([^:]+):([^@]+)@').Groups[2].Value
}

$token = Get-GiteeToken
$auth = @{ Authorization = "token $token" }
$api = "https://gitee.com/api/v5/repos/$Owner/$Repo"

# 1) 构建
if (-not $SkipBuild) {
  Write-Host '[1/5] 前端构建…'
  Push-Location $root
  try {
    npx vite build
    if ($LASTEXITCODE -ne 0) { throw "vite build 失败（exit $LASTEXITCODE）" }
    Write-Host '[2/5] Tauri 打包…'
    $env:CARGO_TARGET_DIR = $target
    npx tauri build --ignore-version-mismatches --config $override
    if ($LASTEXITCODE -ne 0) { throw "tauri build 失败（exit $LASTEXITCODE）" }
  } finally { Pop-Location }
} else { Write-Host '[1-2/5] 跳过构建，直接用现有产物' }

foreach ($f in $nsis, $msi) {
  if (-not (Test-Path $f)) { throw "产物缺失：$f" }
}

# 2) 找/建发行版
Write-Host '[3/5] 定位发行版…'
$releases = Invoke-RestMethod "$api/releases?per_page=100&access_token=$token" -TimeoutSec 30
$rel = $releases | Where-Object { $_.tag_name -eq $Tag } | Select-Object -First 1
$body = if ($NotesFile -and (Test-Path $NotesFile)) { Get-Content $NotesFile -Raw } else { $null }
if (-not $rel) {
  Write-Host "发行版 $Tag 不存在，创建中…"
  if (-not $body) { throw "新建发行版需要 -NotesFile 提供说明正文" }
  $payload = @{ tag_name = $Tag; name = $Name; body = $body; target_commitish = 'master' } | ConvertTo-Json
  $rel = Invoke-RestMethod -Method Post -Uri "$api/releases" -Headers $auth `
    -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($payload)) -TimeoutSec 60
}
$releaseId = $rel.id

# 3) 删旧附件（保留源码压缩包，那两条不在 attach_files 里）
if (-not $KeepOldAssets) {
  Write-Host '[4/5] 清理旧附件…'
  $files = Invoke-RestMethod "$api/releases/$releaseId/attach_files?access_token=$token" -TimeoutSec 30
  foreach ($f in $files) {
    try {
      Invoke-RestMethod -Method Delete -Uri "$api/releases/$releaseId/attach_files/$($f.id)" -Headers $auth -TimeoutSec 60 | Out-Null
      Write-Host "  删除旧附件 $($f.name) (#$($f.id))"
    } catch { Write-Warning "  删除 $($f.name) 失败：$($_.Exception.Message)" }
  }
}

# 4) 上传（用 curl 显式传 Unicode 文件名；Invoke-RestMethod -Form 会把中文名编坏）
Write-Host '[5/5] 上传新包…'
foreach ($pair in @(@{ path = $nsis; name = 'KK量化_1.0.2_x64-setup.exe' }, @{ path = $msi; name = 'KK量化_1.0.2_x64_zh-CN.msi' })) {
  $u = "$api/releases/$releaseId/attach_files?access_token=$token"
  $out = curl.exe -sS -X POST $u -F "file=@$($pair.path);filename=$($pair.name)" -w "HTTP=%{http_code}"
  if ($out -notmatch 'HTTP=201') { throw "上传 $($pair.name) 失败：$out" }
  Write-Host "  上传 $($pair.name) 完成"
}

# 5) 校验：下载链接的 Content-Length 必须和本地一致
Write-Host '校验下载链接…'
$rel2 = Invoke-RestMethod "$api/releases/$releaseId?access_token=$token" -TimeoutSec 30
foreach ($a in $rel2.assets) {
  $local = @{ 'KK量化_1.0.2_x64-setup.exe' = $nsis; 'KK量化_1.0.2_x64_zh-CN.msi' = $msi }[$a.name]
  if (-not $local) { continue }
  $len = [int64](curl.exe -sS -I -L $a.browser_download_url | Select-String -Pattern 'Content-Length:\s*(\d+)' | ForEach-Object { $_.Matches[0].Groups[1].Value } | Select-Object -Last 1)
  $want = (Get-Item $local).Length
  if ($len -ne $want) { throw "附件 $($a.name) 大小不一致：远端 $len / 本地 $want" }
  Write-Host "  $($a.name) OK ($len bytes)"
}

# 6) 同步一份到会话目录，方便本地留档
$chatDir = 'C:\Users\Administrator\DoubaoWork\chats\2026-11-21\new-chat'
if (Test-Path $chatDir) {
  Copy-Item -LiteralPath $nsis -Destination (Join-Path $chatDir 'KK量化_1.0.2_x64-setup.exe') -Force
  Copy-Item -LiteralPath $msi -Destination (Join-Path $chatDir 'KK量化_1.0.2_x64_zh-CN.msi') -Force
  Write-Host '  已同步到会话目录'
}

Write-Host "完成：https://gitee.com/$Owner/$Repo/releases/tag/$Tag"
