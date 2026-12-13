@echo off
setlocal
set "WIN_ROOT=%~dp0"
if "%WIN_ROOT:~-1%"=="\" set "WIN_ROOT=%WIN_ROOT:~0,-1%"
echo Starting KAI headless verifier (port 8000) and Live Workbench UI (port 8080)...
echo Open http://127.0.0.1:8080 in your browser once ready.
start "" "http://127.0.0.1:8080"
wsl -d Ubuntu --exec bash -c "cd \"$(wslpath -u '%WIN_ROOT%')\" && exec bash scripts/start_workbench.sh"
