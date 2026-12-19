@echo off
setlocal
cd /d "%~dp0"

set "CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" (
    echo [ERROR] .NET Framework C# compiler not found at:
    echo         %CSC%
    echo Install .NET Framework 4.x Developer Tools or use "KursorAI.bat".
    pause
    exit /b 1
)

if not exist "assets\kursor_app.ico" (
    echo [INFO] assets\kursor_app.ico missing - generating assets first...
    if exist ".venv\Scripts\python.exe" (
        ".venv\Scripts\python.exe" -c "from cursor_skin import ensure_kursor_assets; ensure_kursor_assets()"
    ) else (
        python -c "from cursor_skin import ensure_kursor_assets; ensure_kursor_assets()"
    )
)

echo [INFO] Compiling "KursorAI.exe"...
"%CSC%" /nologo /target:winexe /optimize+ /win32icon:assets\kursor_app.ico /out:"KursorAI.exe" assets\KursorAILauncher.cs
if errorlevel 1 (
    echo [ERROR] Build failed.
    pause
    exit /b 1
)

echo [OK] Built "KursorAI.exe" successfully. You can pin it to your Windows taskbar!
exit /b 0
