@echo off
cd /d "%~dp0"
docker compose up -d --build
if errorlevel 1 (
    echo Update failed. Check Docker Desktop and the message above.
) else (
    echo Updated local demo: http://localhost:8502
    echo Existing database volume was preserved.
)
pause
