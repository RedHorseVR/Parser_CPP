"""The runner of the parked Chatbot window: it runs the cases of this folder (and only these) and stops with an error code when one fails.
    RUN_TESTS.bat (next to this folder's code) or: python tests\\run_tests.py"""
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover(str(HERE), pattern='test_*.py'))
sys.exit(0 if result.wasSuccessful() else 1)
