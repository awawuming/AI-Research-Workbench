@echo off
rem 恢复演练：最新备份 → 临时库 arw_drill → 逐表对比 → 清理（R15 验收）
cd /d "%~dp0..\backend"
.venv\Scripts\python.exe ..\scripts\restore_drill.py
