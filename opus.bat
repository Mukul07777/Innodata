@echo off
rem Tugboat on Claude Opus 5.5: everything that waits for a Claude key, in one go.
rem First put ANTHROPIC_API_KEY=sk-ant-... in the file .env next to this one. Then double-click this file.
rem It checks the key for free, makes new tasks (stopping for your decisions), runs G6 on every task and the
rem official nop/oracle checks, then prints a summary. Run it again to resume. Options: tugboat opus --help
setlocal
title Tugboat on Claude Opus 5.5
cd /d "%~dp0" || goto end
uv run python -m tugboat opus %*
:end
echo.
echo Press any key to close this window.
pause >nul
