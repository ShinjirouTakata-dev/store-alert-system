param([switch]$Startup)   # -Startup 指定でPC起動時の自動実行用ショートカットも作成

$root   = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $root 'start_relay.ps1'
if (-not (Test-Path $script)) {
    Write-Host "start_relay.ps1 が同じフォルダにありません。" -ForegroundColor Red
    exit 1
}

$psExe   = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$lnkArgs = "-NoProfile -ExecutionPolicy Bypass -File `"$script`""
$wsh     = New-Object -ComObject WScript.Shell

function New-Lnk([string]$dir, [string]$extraArgs = '') {
    $path = Join-Path $dir '報知サーバ起動.lnk'
    $s = $wsh.CreateShortcut($path)
    $s.TargetPath       = $psExe
    $s.Arguments        = "$lnkArgs $extraArgs".Trim()
    $s.WorkingDirectory = $root
    $s.IconLocation     = 'mmres.dll,0'
    $s.Description      = '店舗報知中継サーバを起動し、設定画面を開く'
    $s.Save()
    Write-Host "作成: $path"
}

New-Lnk ([Environment]::GetFolderPath('Desktop'))

if ($Startup) {
    # PC起動時はブラウザを開かず、監視のみ起動
    New-Lnk ([Environment]::GetFolderPath('Startup')) '-NoBrowser'
}
