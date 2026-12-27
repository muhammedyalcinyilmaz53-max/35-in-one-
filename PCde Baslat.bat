@echo off
setlocal
cd /d "%~dp0"

py --version >nul 2>nul
if errorlevel 1 (
    set "PYTHON=python"
) else (
    set "PYTHON=py"
)

%PYTHON% --version >nul 2>nul
if errorlevel 1 (
    echo Python is required to serve the installable app on localhost.
    echo Install Python, then run this file again.
    pause
    exit /b 1
)

%PYTHON% -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/35%20in%201.html', timeout=1)" >nul 2>nul
if errorlevel 1 (
    start "35 in 1 local server" /min cmd /k "%PYTHON% server.py"

    for /l %%i in (1,1,20) do (
        %PYTHON% -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/35%20in%201.html', timeout=1)" >nul 2>nul
        if not errorlevel 1 goto server_ready
        timeout /t 1 /nobreak >nul
    )
)

:server_ready

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
"$desktop=[Environment]::GetFolderPath('Desktop'); $linkPath=Join-Path $desktop '35 in 1.lnk'; $shell=New-Object -ComObject WScript.Shell; $link=$shell.CreateShortcut($linkPath); $link.TargetPath='%~dp0PCde Baslat.bat'; $link.WorkingDirectory='%~dp0'; $link.IconLocation='%~dp0icon-192.png,0'; $link.Description='35 in 1 uygulamasini ac'; $link.Save()"

start "" "http://127.0.0.1:8765/35%20in%201.html"
echo.
echo Keep the minimized server window open while installing or updating the app.
echo After installation, launch 35 in 1 from the browser or Windows app list.
