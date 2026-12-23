@echo off
cd /d "%~dp0"
"%ZYGOTE_PYTHON%" project_setup.py
if errorlevel 1 pause
