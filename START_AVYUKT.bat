@echo off
rem Starts AVYUKT on this computer and opens the admin page. Close this window to stop it.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Please install AVYUKT first, see README.md.
  pause
  exit /b 1
)
if exist clips\dashboard\dashboard-token.txt (
  clip < clips\dashboard\dashboard-token.txt
  echo The admin token was copied. Paste it into the page with Ctrl+V.
) else (
  echo The admin token will be in clips\dashboard\dashboard-token.txt
)
.venv\Scripts\python scripts\run_dashboard.py --port 8011 --network --open
pause
