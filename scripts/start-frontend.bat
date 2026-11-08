@echo off
rem 启动前端（Vite :5173，/api 代理到 :8601）
cd /d "%~dp0..\frontend"
npm run dev
