@echo off
echo Stopping AI Research Workbench services ...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8601" ^| findstr "LISTENING"') do taskkill /F /PID %%p >nul 2>&1
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":5173" ^| findstr "LISTENING"') do taskkill /F /PID %%p >nul 2>&1
echo Stopped backend (8601) and frontend (5173).
echo PostgreSQL container keeps running (data untouched).
echo To also stop the database:  docker stop arw-postgres
pause
