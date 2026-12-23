$ErrorActionPreference = 'Stop'
try {
    foreach ($browser in @('Google\Chrome','Microsoft\Edge')) {
        $key = "HKCU:\Software\$browser\NativeMessagingHosts\com.link2video.downloader"
        if (Test-Path $key) { Remove-Item $key -Force }
    }
    $installDir = Join-Path $env:LOCALAPPDATA 'Link2Video'
    if (Test-Path $installDir) { Remove-Item $installDir -Recurse -Force }
    Write-Host 'Link2Video helper removed. Your downloaded files were kept.' -ForegroundColor Green
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host 'Close Edge and Chrome completely, then run UNINSTALL.cmd again.'
    exit 1
}
