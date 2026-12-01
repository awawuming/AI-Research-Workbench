@echo off
setlocal
cd /d "%~dp0.."

rem ---- [PRE] Ensure Node.js is on PATH for THIS window ----
rem C:\Program Files\nodejs is NOT in the system/user PATH on this machine
rem (verified via the registry on 2026-11-08), so "npm run dev" inside the
rem frontend window died with "'npm' is not recognized" and Vite never bound
rem 5174 while the backend on 8601 kept the status lamp green.
rem We only extend PATH for these child windows; we do NOT edit global PATH.
set "NODE_DIR=C:\Program Files\nodejs"
if exist "%NODE_DIR%\node.exe" (
  echo %PATH% | findstr /i /c:"%NODE_DIR%" >nul
  if errorlevel 1 set "PATH=%NODE_DIR%;%PATH%"
)
if exist "%APPDATA%\npm\npm.cmd" (
  echo %PATH% | findstr /i /c:"%APPDATA%\npm" >nul
  if errorlevel 1 set "PATH=%APPDATA%\npm;%PATH%"
)
where node >nul 2>&1
if errorlevel 1 echo   [!] WARNING: node.exe not found on PATH; frontend 5174 will fail.
echo ============================================
echo  AI Research Workbench - One-click Start
echo ============================================

rem ---- [0/6] Kill OUR stale services only (python/node on 8601/5174).
rem MUST run before Docker starts: com.docker.backend.exe sometimes binds
rem ephemeral internal ports like 5174/8601, and a blind port-kill would
rem murder the Docker engine (root cause of the 2026-11-07 "crash loop").
echo [0/6] Cleaning stale ports (only python/node processes) ...
call :kill_my_port 8601
call :kill_my_port 5174

rem ---- [1/6] Docker engine ----
docker info >nul 2>&1
if %errorlevel%==0 goto :docker_ok
tasklist 2>nul | findstr /i "Docker Desktop.exe" >nul
if not errorlevel 1 (
  echo [1/6] Docker Desktop already starting, waiting for engine ...
  goto :wait_docker
)
echo [1/6] Docker engine not running, starting Docker Desktop ...
if exist "C:\Program Files\Docker\Docker\Docker Desktop.exe" (
  start "" "C:\Program Files\Docker\Docker\Docker Desktop.exe"
) else (
  echo   [!] Docker Desktop not found, please start it manually.
  pause
  exit /b 1
)
set /a tries=0
:wait_docker
set /a tries+=1
if %tries% gtr 100 (
  echo   [!] Docker engine not ready in ~5 min, check Docker Desktop window.
  pause
  exit /b 1
)
ping -n 4 127.0.0.1 >nul
docker info >nul 2>&1
if not %errorlevel%==0 goto :wait_docker
:docker_ok
echo [1/6] Docker engine ready, settling ...
ping -n 6 127.0.0.1 >nul

rem ---- [2/6] PostgreSQL ----
echo [2/6] Starting PostgreSQL container ...
docker compose up -d >nul 2>&1
set /a tries=0
:wait_pg
set /a tries+=1
if %tries% gtr 20 (
  echo   [!] PostgreSQL not ready in 40s, check: docker logs arw-postgres
  pause
  exit /b 1
)
docker exec arw-postgres pg_isready -U arw -d arw >nul 2>&1
if not %errorlevel%==0 (
  ping -n 3 127.0.0.1 >nul
  goto :wait_pg
)
echo [2/6] PostgreSQL ready.

rem ---- [3/6] Backend deps (first run auto-install) ----
if exist "backend\.venv\Scripts\python.exe" goto :venv_ok
echo [3/6] First run: creating venv and installing backend deps ...
cd backend
where uv >nul 2>&1
if %errorlevel%==0 (
  uv venv --python 3.13 .venv
  uv pip install --python .venv -r requirements-dev.txt --default-index https://pypi.tuna.tsinghua.edu.cn/simple
) else (
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements-dev.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
)
cd ..
:venv_ok
echo [3/6] Backend deps ready.

rem ---- [4/6] Frontend deps (first run auto-install) ----
if exist "frontend\node_modules" goto :npm_ok
echo [4/6] First run: installing frontend deps ...
cd frontend
set npm_config_registry=https://registry.npmmirror.com
call npm install --no-fund --no-audit
cd ..
:npm_ok
echo [4/6] Frontend deps ready.

rem ---- [5/6] DB migration ----
echo [5/6] Running DB migration ...
cd backend
set PYTHONPATH=.
.venv\Scripts\python.exe -m alembic upgrade head
if errorlevel 1 (
  echo   [!] Database migration failed. Services were not started.
  echo   [!] Review the error above and keep your existing data for recovery.
  cd ..
  pause
  exit /b 1
)
cd ..

rem ---- [6/6] Start backend + frontend in own windows ----
echo [6/6] Starting backend and frontend ...
start "ARW-Backend" cmd /k "cd /d %~dp0..\backend && set PYTHONPATH=. && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8601"
ping -n 3 127.0.0.1 >nul
start "ARW-Frontend" cmd /k "cd /d %~dp0..\frontend && npm run dev"

rem ---- Health checks ----
set /a tries=0
:wait_api
set /a tries+=1
if %tries% gtr 30 (
  echo   [!] Backend not ready in 60s, see the ARW-Backend window.
  pause
  exit /b 1
)
ping -n 3 127.0.0.1 >nul
curl -s -o NUL --max-time 3 http://127.0.0.1:8601/api/v1/health
if not %errorlevel%==0 goto :wait_api
echo Backend ready.

set /a tries=0
:wait_fe
set /a tries+=1
if %tries% gtr 30 (
  echo   [!] Frontend not ready in 60s, see the ARW-Frontend window.
  pause
  exit /b 1
)
ping -n 3 127.0.0.1 >nul
curl -s -o NUL --max-time 3 -f http://127.0.0.1:5174/
if not %errorlevel%==0 goto :wait_fe

start http://127.0.0.1:5174
echo.
echo ============================================
echo  ALL READY - browser opened http://127.0.0.1:5174
echo  Services run in their own windows (close = stop)
echo  One-click stop: scripts\stop.bat
echo ============================================
ping -n 9 127.0.0.1 >nul
exit /b 0

rem ---- Subroutine: kill only python.exe/node.exe listening on port %1 ----
:kill_my_port
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /C:":%1 " ^| findstr "LISTENING"') do call :kill_if_mine %%p
goto :eof

:kill_if_mine
tasklist /FI "PID eq %1" 2>nul | findstr /i "python.exe node.exe" >nul
if not errorlevel 1 taskkill /F /PID %1 >nul 2>&1
goto :eof
