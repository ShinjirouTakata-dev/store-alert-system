param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$py      = Join-Path $root 'venv\Scripts\python.exe'
$cfgPath = Join-Path $root 'config.json'

if (-not (Test-Path $py)) {
    Write-Host "venv の python が見つかりません: $py" -ForegroundColor Red
    Write-Host "README のセットアップ（python -m venv venv → pip install -r requirements.txt）を実施してください。"
    Read-Host "Enter で終了"
    exit 1
}
if (-not (Test-Path $cfgPath)) {
    Write-Host "config.json が見つかりません: $cfgPath" -ForegroundColor Red
    Read-Host "Enter で終了"
    exit 1
}

# --- config.json から Web UI の host/port を取得（失敗時は既定値）---
$port = 8080
$hostName = '127.0.0.1'
try {
    $cfg = Get-Content $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($cfg.system.web_port) { $port = [int]$cfg.system.web_port }
    if ($cfg.system.web_host -and ($cfg.system.web_host -notin @('0.0.0.0', '::'))) {
        $hostName = $cfg.system.web_host
    }
} catch {
    Write-Host "config.json の読込に失敗。既定値(127.0.0.1:8080)を使用: $($_.Exception.Message)" -ForegroundColor Yellow
}
$url = "http://${hostName}:${port}/"

# --- 二重起動チェック ---
$running = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like '*main.py*' -and $_.CommandLine -like "*$root*" }

if ($running) {
    Write-Host "既に起動中です。起動処理はスキップします。" -ForegroundColor Yellow
} else {
    Write-Host "報知中継サーバを起動します..."
    Start-Process -FilePath $py `
        -ArgumentList 'main.py', '-c', 'config.json' `
        -WorkingDirectory $root
}

# --- Web UI の待ち受け開始を最大60秒待つ ---
$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $client.Connect($hostName, $port)
        $client.Close()
        $ready = $true
        break
    } catch {
        Start-Sleep -Seconds 1
    }
}

if ($ready) {
    if (-not $NoBrowser) { Start-Process $url }
    Write-Host "Web UI: $url"
} else {
    Write-Host "60秒待ってもWeb UIに接続できません。起動ウィンドウのエラーを確認してください。" -ForegroundColor Red
    Read-Host "Enter で終了"
}
