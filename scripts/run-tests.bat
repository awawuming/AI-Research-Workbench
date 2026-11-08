@echo off
rem 运行测试套件 + 架构边界检查（需要 arw/arw_test/arw_migrate 三个库可达）
cd /d "%~dp0..\backend"
set PYTHONPATH=.
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\import-linter.exe lint
