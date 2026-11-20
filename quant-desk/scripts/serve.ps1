<#
.SYNOPSIS
  一键启动 quant-desk 本机引擎（含 FQGate 行情 + guling-trader 中继）。

.DESCRIPTION
  个人客户端的界面只认 quant-desk 这一个进程：FQGate(17281) 与 guling-trader
  都是它的上游，光把这两个打开，界面依然是"引擎未连接 / 行情不可用 / 执行通道未知"。

  这个脚本把踩过的三个坑一次性封住：
  1) 包在 src/ 下，必须带 PYTHONPATH，否则报 ModuleNotFoundError: No module named 'quant_desk'
  2) 端口口径是 18788（README 旧文写 8788，前端 local.ts 常量也是 18788）
  3) 端口已被占用时不要重复起第二个实例——第二个实例的 relay 收不到 guling 的连接

.EXAMPLE
  pwsh -File scripts/serve.ps1
  pwsh -File scripts/serve.ps1 -Port 18788 -DataDir "$env:TEMP\qd-run"

.NOTES
  BindHost 默认 127.0.0.1（只本机可访问）。跨机接入时（例如 Java 后端在另一台机器上
  直连本机引擎）传 -BindHost 0.0.0.0，并**必须**同时配置 QD_CHANNEL_TOKEN 与
  入站防火墙白名单（只放行可信网段/接口），否则等于把交易 API 暴露给整个局域网。
#>
param(
  [int]$Port = 18788,
  [string]$DataDir = "",
  [string]$Python = "",
  [string]$BindHost = ""
)

# 绑定地址：显式 -BindHost > QD_BIND_HOST > 127.0.0.1（只本机）
if (-not $BindHost) {
  if ($env:QD_BIND_HOST) { $BindHost = $env:QD_BIND_HOST } else { $BindHost = "127.0.0.1" }
}

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot      # apps/python-services/quant-desk
$src = Join-Path $root "src"
if (-not $DataDir) { $DataDir = Join-Path $env:TEMP "qd-run" }

function Test-Engine {
  param([int]$P)
  try {
    $r = Invoke-RestMethod "http://127.0.0.1:$P/api/health" -TimeoutSec 4
    return $r
  } catch {
    return $null
  }
}

# 1) 端口上已经有实例：直接报状态，不再起第二个
$existing = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($existing) {
  $h = Test-Engine -P $Port
  "端口 $Port 已有实例在监听（PID " + ($existing.OwningProcess -join ",") + "），不重复启动。"
  if ($h) {
    "market.online = " + $h.market.online + "  base_url = " + $h.market.base_url
    "trader.online = " + $h.trader.online + "  sessions = " + @($h.trader.sessions).Count
  } else {
    "但 /api/health 不可用，可能正在启动或已半死：先看日志。"
  }
  exit 0
}

# 2) 选解释器：显式参数 > 桌面运行时 venv > 当前 PATH 的 python
if (-not $Python) {
  $candidates = @(
    (Join-Path $env:APPDATA "KK\runtime\venv\Scripts\python.exe"),
    (Join-Path $root ".venv\Scripts\python.exe")
  )
  foreach ($c in $candidates) { if (Test-Path -LiteralPath $c) { $Python = $c; break } }
}
if (-not $Python) {
  $cmd = Get-Command python -ErrorAction SilentlyContinue
  if ($cmd) { $Python = $cmd.Source }
}
if (-not $Python -or -not (Test-Path -LiteralPath $Python)) {
  throw "找不到 python：请先 pip install -e . 或传 -Python <path>"
}
"解释器 = $Python"

# 3) 起进程（后台隐藏窗口，日志落在 %TEMP%）
$outLog = Join-Path $env:TEMP "qd-$Port.out.log"
$errLog = Join-Path $env:TEMP "qd-$Port.err.log"
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null

$env:PYTHONPATH = $src
$env:QD_DATA_DIR = $DataDir
$env:QD_API_PORT = "$Port"
$env:QD_BIND_HOST = $BindHost

Start-Process -FilePath $Python `
  -ArgumentList "-m","uvicorn","quant_desk.api.app:app","--host","$BindHost","--port","$Port" `
  -WorkingDirectory $root `
  -WindowStyle Hidden `
  -RedirectStandardOutput $outLog `
  -RedirectStandardError $errLog

# 4) 等到健康检查通过（最多 30s），失败就把 stderr 尾巴贴出来
$deadline = (Get-Date).AddSeconds(30)
while ((Get-Date) -lt $deadline) {
  Start-Sleep -Seconds 2
  $h = Test-Engine -P $Port
  if ($h) { break }
}

$h = Test-Engine -P $Port
if (-not $h) {
  "启动失败，最近日志（$errLog）："
  Get-Content -LiteralPath $errLog -Tail 15 -ErrorAction SilentlyContinue
  exit 1
}

"quant-desk 已就绪：http://${BindHost}:$Port"
"数据目录 = $DataDir"
"market.online  = " + $h.market.online + "   base_url = " + $h.market.base_url
"trader.online  = " + $h.trader.online + "   sessions = " + @($h.trader.sessions).Count
"日志 = $outLog / $errLog"
