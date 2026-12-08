@echo off
setlocal EnableExtensions

rem Scope this commit to EXACTLY the project folder (two folders above app_tree\bat).
rem Do not climb to the repository root and do not broaden the TortoiseGit path.
for %%I in ("%~dp0..\..") do set "PROJECT_DIR=%%~fI"
pushd "%PROJECT_DIR%" >nul 2>&1 || (
  echo Could not open project folder:
  echo "%PROJECT_DIR%"
  pause
  exit /b 2
)

rem THE VERSION IS READ, NEVER TYPED.
rem VERSION.txt is the one place a release number lives; this reads it.
set "PROJECT_VERSION="
for /f "usebackq delims=" %%V in ("%PROJECT_DIR%\.zygote\VERSION.txt") do if not defined PROJECT_VERSION set "PROJECT_VERSION=%%V"
if not defined PROJECT_VERSION (
  echo.
  echo Could not read .zygote\VERSION.txt in:
  echo "%PROJECT_DIR%"
  echo.
  pause
  popd
  exit /b 4
)

rem Validate only that this exact folder is somewhere inside a Git working tree.
git -C "%PROJECT_DIR%" rev-parse --is-inside-work-tree >nul 2>&1
if errorlevel 1 (
  echo.
  echo This project folder is not inside a Git working tree:
  echo "%PROJECT_DIR%"
  echo.
  echo A new project has no repo until its first build is done: that is normal. Create the repo from the first build,
  echo then adapt this file to it - see START_HERE.md, "After the first build" - then run it again.
  echo COMMIT.bat will not search upward for another project and will not use C:\.
  echo.
  pause
  popd
  exit /b 3
)

set "TG="
for %%P in (TortoiseGitProc.exe) do if not "%%~$PATH:P"=="" set "TG=%%~$PATH:P"
if not defined TG if exist "%ProgramFiles%\TortoiseGit\bin\TortoiseGitProc.exe" set "TG=%ProgramFiles%\TortoiseGit\bin\TortoiseGitProc.exe"
if not defined TG if defined ProgramFiles(x86) if exist "%ProgramFiles(x86)%\TortoiseGit\bin\TortoiseGitProc.exe" set "TG=%ProgramFiles(x86)%\TortoiseGit\bin\TortoiseGitProc.exe"
if not defined TG (
  echo.
  echo TortoiseGitProc.exe was not found.
  echo Install TortoiseGit or add its bin folder to PATH, then run COMMIT.bat again.
  echo.
  pause
  popd
  exit /b 2
)

set "MSG=%TEMP%\PROJECT_COMMIT_%RANDOM%_%RANDOM%.txt"
>"%MSG%" echo %PROJECT_VERSION%
>>"%MSG%" echo.
rem ---------------------------------------------------------------------------
rem RELEASE NOTES - rewritten with every version bump, describing THAT build.
rem One line per change, newest first, in the order someone reviewing the diff would want it.
rem ---------------------------------------------------------------------------
rem THE RELEASE LINES ARE DATA: app_tree\bat\COMMIT.txt (one line per build, newest first). This file never changes with a release.
if not exist "%PROJECT_DIR%\app_tree\bat\COMMIT.txt" (
  echo.
  echo Could not find app_tree\bat\COMMIT.txt in:
  echo "%PROJECT_DIR%"
  echo.
  pause
  popd
  exit /b 5
)
type "%PROJECT_DIR%\app_tree\bat\COMMIT.txt" >>"%MSG%"
rem IMPORTANT: /path is PROJECT_DIR, not the parent Git root.
"%TG%" /command:commit /path:"%PROJECT_DIR%" /logmsgfile:"%MSG%" /closeonend:2
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo TortoiseGit returned error code %RC%.
  pause
)
del /q "%MSG%" >nul 2>&1
popd
exit /b %RC%
