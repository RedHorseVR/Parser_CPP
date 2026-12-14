@echo off
python "%~dp0..\app_tree\OS_setup\Launch_Project.py" || (echo Setup did not finish. If no message above says why: install Python 3.11 or newer from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^) and run Win11_setup.bat again. & pause)
