#!/bin/sh
python3 "$(dirname "$0")/../app_tree/OS_setup/Launch_Project.py" MacOS || echo "Setup did not finish. If no message above says why: install Python 3.11 or newer (https://www.python.org/downloads/) and run this again."
