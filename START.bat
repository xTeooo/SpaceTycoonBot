@echo off
title Space Tycoon Bot
cd /d "%~dp0"

if not exist "code\bot.py" (
  echo Run START.bat from the ST Bot folder.
  pause
  exit /b 1
)

set "PY_CMD="
where py >nul 2>&1
if not errorlevel 1 (
  for %%V in (3.12 3.11 3.10) do (
    if not defined PY_CMD (
      py -%%V -c "import sys; raise SystemExit(0 if sys.maxsize > 2**32 else 1)" >nul 2>&1
      if not errorlevel 1 set "PY_CMD=py -%%V"
    )
  )
  if not defined PY_CMD (
    py -3 -c "import sys" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=py -3"
  )
)
if not defined PY_CMD (
  where python >nul 2>&1
  if not errorlevel 1 set "PY_CMD=python"
)

if not defined PY_CMD (
  echo Python was not found. Install Python 3.12 ^(64-bit^) and try again.
  pause
  exit /b 1
)

%PY_CMD% -c "import sys; v=sys.version_info[:2]; arch=64 if sys.maxsize>2**32 else 32; print(f'[INFO] Using Python {v[0]}.{v[1]} ({arch}-bit)'); sys.exit(1 if (v >= (3, 13) or arch != 64) else 0)"
if errorlevel 1 (
  echo [WARN] Python 3.12 64-bit is recommended. Newer ^(3.13+^) or 32-bit versions may fail to compile dependencies.
)

if exist "requirements.txt" (
  echo Checking and installing dependencies from requirements.txt...
  %PY_CMD% -m pip install -r requirements.txt --upgrade-strategy only-if-needed
  if errorlevel 1 (
    echo Pip failed. Fix the dependency error above before starting the bot.
    pause
    exit /b 1
  )
) else (
  echo No requirements.txt found, skipping pip install.
)

echo Starting bot...
%PY_CMD% code\bot.py

:done
pause