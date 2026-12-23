@echo off
"%LOCALAPPDATA%\Link2Video\venv\Scripts\python.exe" -m pip install --upgrade "yt-dlp[default,curl-cffi]"
if errorlevel 1 (
  echo.
  echo Update failed. Run SETUP.cmd again.
) else (
  del /q "%LOCALAPPDATA%\Link2Video\engine.json" 2>nul
)
echo.
pause
