@echo off
echo -------------------------------------------
echo %~dp0..\..\..
echo %ZYGOTE_PYTHON%
echo %ZYGOTE_LOCATION%
echo -------------------------------------------

start %ZYGOTE_PYTHONW% %ZYGOTE_LOCATION%\app\main.py --project "%~dp0..\..\.." --open
