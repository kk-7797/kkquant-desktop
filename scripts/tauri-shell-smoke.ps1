param(
  [string]$ExePath = "$PSScriptRoot\..\src-tauri\target\release\k-desktop-unified.exe",
  [string]$OutDir = "$PSScriptRoot\..\test-results"
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

if (-not (Test-Path -LiteralPath $ExePath)) {
  throw "Tauri 可执行文件不存在：$ExePath。请先执行 npm run tauri build 或 cargo build --release。"
}
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$shot = Join-Path $OutDir 'tauri-shell.png'

Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class KkWin32 {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdcBlt, uint flags);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
}
'@

$proc = Start-Process -FilePath $ExePath -PassThru
try {
  $deadline = (Get-Date).AddSeconds(40)
  while ((Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 500
    $proc.Refresh()
    if ($proc.HasExited) { throw "Tauri 进程启动后退出了，ExitCode=$($proc.ExitCode)" }
    if ($proc.MainWindowHandle -ne 0) { break }
  }
  if ($proc.MainWindowHandle -eq 0) { throw '40 秒内没有拿到 Tauri 主窗口句柄' }
  if ([string]::IsNullOrWhiteSpace($proc.MainWindowTitle)) { throw 'Tauri 主窗口标题为空' }
  if ($proc.MainWindowTitle -notmatch 'KK') { throw "Tauri 主窗口标题异常：$($proc.MainWindowTitle)" }

  Start-Sleep -Seconds 2
  $rect = New-Object KkWin32+RECT
  if (-not [KkWin32]::GetWindowRect($proc.MainWindowHandle, [ref]$rect)) { throw '读取窗口尺寸失败' }
  $width = $rect.Right - $rect.Left
  $height = $rect.Bottom - $rect.Top
  if ($width -lt 400 -or $height -lt 300) { throw "Tauri 窗口尺寸异常：${width}x${height}" }

  $bmp = New-Object System.Drawing.Bitmap($width, $height)
  $graphics = [System.Drawing.Graphics]::FromImage($bmp)
  $hdc = $graphics.GetHdc()
  try {
    $printed = [KkWin32]::PrintWindow($proc.MainWindowHandle, $hdc, 2)
  } finally {
    $graphics.ReleaseHdc($hdc)
    $graphics.Dispose()
  }
  if (-not $printed) {
    [KkWin32]::SetForegroundWindow($proc.MainWindowHandle) | Out-Null
    Start-Sleep -Milliseconds 500
    $graphics = [System.Drawing.Graphics]::FromImage($bmp)
    $graphics.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $bmp.Size)
    $graphics.Dispose()
  }
  $bmp.Save($shot, [System.Drawing.Imaging.ImageFormat]::Png)

  $colors = @{}
  $samples = 0
  for ($x = 0; $x -lt $width; $x += 8) {
    for ($y = 0; $y -lt $height; $y += 8) {
      $colors[$bmp.GetPixel($x, $y).ToArgb()] = $true
      $samples++
    }
  }
  $bmp.Dispose()

  # 纯白/纯黑/单色通常意味着 WebView2 没渲染出来，而不是"窗口已经起来了"。
  if ($colors.Count -lt 8) { throw "Tauri 窗口疑似空白：采样 $samples 个点只有 $($colors.Count) 种颜色" }

  $children = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($proc.Id)" -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match 'msedgewebview2' })

  [pscustomobject]@{
    ok = $true
    pid = $proc.Id
    title = $proc.MainWindowTitle
    window = "${width}x${height}"
    sampledColors = $colors.Count
    webview2Children = $children.Count
    screenshot = (Resolve-Path -LiteralPath $shot).Path
  } | ConvertTo-Json -Depth 3
} finally {
  if (-not $proc.HasExited) {
    $proc.CloseMainWindow() | Out-Null
    Start-Sleep -Seconds 2
    if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
  }
}
