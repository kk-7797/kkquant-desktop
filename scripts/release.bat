@echo off
rem ===========================================================================
rem  KK Quant - one command build + publish to Gitee (Windows)
rem
rem  Usage:
rem    scripts\release.bat 1.0.45
rem    scripts\release.bat 1.0.45 --skip-tests
rem    scripts\release.bat 1.0.45 --skip-build
rem    scripts\release.bat 1.0.45 --no-push
rem    scripts\release.bat 1.0.45 --dry-run
rem
rem  All real work happens in release.ps1 (kept ASCII so it also runs on
rem  Windows PowerShell 5.1). This file only forwards arguments.
rem ===========================================================================
setlocal EnableExtensions
set "HERE=%~dp0"

if "%~1"=="" goto :usage
if /i "%~1"=="-h" goto :usage
if /i "%~1"=="--help" goto :usage

set "VER=%~1"
shift
set "EXTRA="

:parse
if "%~1"=="" goto :run
if /i "%~1"=="--skip-tests" set "EXTRA=%EXTRA% -SkipTests"
if /i "%~1"=="--skip-build" set "EXTRA=%EXTRA% -SkipBuild"
if /i "%~1"=="--no-push"   set "EXTRA=%EXTRA% -NoPush"
if /i "%~1"=="--dry-run"   set "EXTRA=%EXTRA% -DryRun"
shift
goto :parse

:run
where pwsh >nul 2>nul
if errorlevel 1 goto :ps51
pwsh -NoProfile -ExecutionPolicy Bypass -File "%HERE%release.ps1" -Version %VER% %EXTRA%
goto :end

:ps51
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%HERE%release.ps1" -Version %VER% %EXTRA%
goto :end

:usage
echo Usage: scripts\release.bat ^<version^> [--skip-tests] [--skip-build] [--no-push] [--dry-run]
echo   version      release number without v, e.g. 1.0.45
echo   --skip-tests skip pytest / vitest / vue-tsc
echo   --skip-build reuse bundles already built in the build dir
echo   --no-push    commit and tag locally only
echo   --dry-run    print the plan, change nothing
exit /b 2

:end
exit /b %errorlevel%
