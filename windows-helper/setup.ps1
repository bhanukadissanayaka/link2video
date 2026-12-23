param([string]$ExtensionId = "dmdkaclllaccjjakmoekdfmagjllcpad")
$ErrorActionPreference = 'Stop'
try {
    Write-Host 'Link2Video - Windows helper setup' -ForegroundColor Cyan
    Write-Host 'Connecting the Microsoft Edge Store edition. No extension ID is required.'
    $extensionId = $ExtensionId.Trim()
    if ($extensionId -notmatch '^[a-p]{32}$') { throw 'Invalid extension ID. Copy it from chrome://extensions or edge://extensions.' }
    function Refresh-Path {
        $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
    }
    function Install-Dependency([string]$package) {
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw 'Windows App Installer (winget) is missing. Install/update App Installer from Microsoft Store, then rerun setup.' }
        Write-Host "Installing dependency: $package"
        & winget install --id $package --exact --source winget --accept-package-agreements --accept-source-agreements
        if ($LASTEXITCODE -ne 0) { throw "Installation of $package failed. Read the message above, then rerun setup." }
        Refresh-Path
    }
    Refresh-Path
    $pythonPath = $null
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $candidate = & py -3 -c 'import sys; assert sys.version_info >= (3,10); print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0 -and $candidate) { $pythonPath = [string]$candidate }
    }
    if (-not $pythonPath) {
        Install-Dependency 'Python.Python.3.12'
        $candidate = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
        if (Test-Path $candidate) { $pythonPath = $candidate }
        elseif (Get-Command py -ErrorAction SilentlyContinue) { $pythonPath = [string](& py -3.12 -c 'import sys; print(sys.executable)') }
        else { throw 'Python was installed. Close this window and rerun SETUP.cmd.' }
    }
    if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { Install-Dependency 'Gyan.FFmpeg' }
    if (-not (Get-Command deno -ErrorAction SilentlyContinue)) { Install-Dependency 'DenoLand.Deno' }
    $ffmpegPath = (Get-Command ffmpeg -ErrorAction Stop).Source
    $denoPath = (Get-Command deno -ErrorAction Stop).Source
    $installDir = Join-Path $env:LOCALAPPDATA 'Link2Video'
    New-Item -ItemType Directory -Force $installDir | Out-Null
    $venvDir = Join-Path $installDir 'venv'
    if (-not (Test-Path (Join-Path $venvDir 'Scripts\python.exe'))) {
        & $pythonPath -m venv $venvDir
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python environment.' }
    }
    $helperPython = Join-Path $venvDir 'Scripts\python.exe'
    & $helperPython -m pip install --upgrade 'yt-dlp[default,curl-cffi]'
    if ($LASTEXITCODE -ne 0) { throw 'Downloader dependency installation failed.' }
    # The environment is now up to date, so drop copies made by automatic updates.
    foreach ($item in @('engine.json','last-check.txt','engines')) {
        Remove-Item (Join-Path $installDir $item) -Recurse -Force -ErrorAction SilentlyContinue
    }
    Copy-Item (Join-Path $PSScriptRoot 'helper\host.py') (Join-Path $installDir 'host.py') -Force
    # Read the actual Windows Downloads known-folder path, including redirected folders.
    $folders = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders'
    $downloadsBase = $folders.'{374DE290-123F-4565-9164-39C4925E467B}'
    if (-not $downloadsBase) { $downloadsBase = Join-Path $env:USERPROFILE 'Downloads' }
    $downloadsDir = Join-Path ([Environment]::ExpandEnvironmentVariables($downloadsBase)) 'Link2Video'
    New-Item -ItemType Directory -Force $downloadsDir | Out-Null
    $origin = "chrome-extension://$extensionId/"
    $origins = @($origin)
    $cfgPath = Join-Path $installDir 'config.json'
    if (Test-Path $cfgPath) {
        $oldConfig = Get-Content $cfgPath -Raw | ConvertFrom-Json
        $origins = @(@($oldConfig.origins) + @($origin) | Select-Object -Unique)
    }
    @{ffmpeg=$ffmpegPath; deno=$denoPath; downloads=$downloadsDir; origins=$origins} | ConvertTo-Json | Set-Content $cfgPath -Encoding UTF8
    # Relative invocation avoids shell interpolation of user directory names.
    $launcher = Join-Path $installDir 'launch.cmd'
    '@echo off', '"%~dp0venv\Scripts\python.exe" -u "%~dp0host.py" %*' | Set-Content $launcher -Encoding ASCII
    $manifestPath = Join-Path $installDir 'com.link2video.downloader.json'
    $manifestJson = @{name='com.link2video.downloader'; description='Link2Video local downloader'; path=$launcher; type='stdio'; allowed_origins=$origins} | ConvertTo-Json
    [System.IO.File]::WriteAllText($manifestPath, $manifestJson, (New-Object System.Text.UTF8Encoding($false)))
    foreach ($browser in @('Google\Chrome','Microsoft\Edge')) {
        $key = "HKCU:\Software\$browser\NativeMessagingHosts\com.link2video.downloader"
        New-Item $key -Force | Out-Null
        Set-Item $key -Value $manifestPath
    }
    & $helperPython -m yt_dlp --version
    Write-Host "Setup complete. Downloads: $downloadsDir" -ForegroundColor Green
    Write-Host 'Restart Chrome/Edge completely. Open a video and click the Link2Video extension.'
    Write-Host 'Return to Link2Video in Edge and click Check connection.'
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
