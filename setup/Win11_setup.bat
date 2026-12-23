@echo off
"%ZYGOTE_PYTHON%" "%~dp0..\app_tree\OS_setup\Launch_Project.py" Win11 --stay || (echo Setup did not finish. If no message above says why: run Zygote's own Win11_setup.bat once on this computer ^(it writes ZYGOTE_PYTHON^) and run this again. & pause)
