@echo off
title GitHub Auth - AI Research Workbench
echo ============================================
echo  GitHub 授权（gh CLI）
echo ============================================
echo.
"%ProgramFiles%\GitHub CLI\gh.exe" auth login --hostname github.com --git-protocol https --web
echo.
echo ---- 当前授权状态 ----
"%ProgramFiles%\GitHub CLI\gh.exe" auth status
echo.
echo 完成后即可关闭本窗口（回到 ZCode 对话说"好了"即可）。
pause
