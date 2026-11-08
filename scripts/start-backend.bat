@echo off
rem 启动后端（FastAPI :8601）。前提：backend\.venv 已创建、docker compose up -d 已跑
cd /d "%~dp0..\backend"
set PYTHONPATH=.
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8601 --reload
