@echo off
echo Starting KAI headless verifier (port 8000) and Live Workbench UI (port 8080)...
echo Open http://127.0.0.1:8080 in your browser once ready.
start "" "http://127.0.0.1:8080"
wsl -d Ubuntu --exec bash /mnt/e/KAI/scripts/start_workbench.sh
