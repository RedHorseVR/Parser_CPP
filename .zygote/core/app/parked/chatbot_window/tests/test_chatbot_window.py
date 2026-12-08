"""PARKED tests of chatbot_window.py (the window around the Chatbot panel): its title, its place, docked the first time, and the move of the panel into a tab and back.
A stub stands for Zygote's main window. The code is reached by its place next to this folder, the panel by the app folder three levels up."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QTWEBENGINE_CHROMIUM_FLAGS', '--no-sandbox --disable-gpu')
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))                                                   # chatbot_window.py, window_snap.py
sys.path.insert(0, str(HERE.parents[2]))                                               # the app folder: functional, ui_ux

from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from functional import core


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.project = Path(self.tmp.name) / 'Hello'
        self.project.mkdir()
        core.adopt_project(self.project, 'Hello')
        self.settings = mock.patch.object(core, 'settings_path', return_value=Path(self.tmp.name) / 'settings.json')
        self.settings.start()
        self.main = QWidget()                                                          # stands for Zygote's main window
        self.main.setGeometry(100, 100, 900, 600)
        self.main.show()

    def tearDown(self):
        self.main.close()
        self.settings.stop()
        self.tmp.cleanup()

    def window(self):
        from chatbot_window import ChatbotWindow
        return ChatbotWindow(self.main, self.project, 'http://127.0.0.1:9/chat/abc')

    def test_the_title_is_just_chatbot_and_the_project(self):
        chat = self.window()
        self.assertEqual(chat.windowTitle(), 'Chatbot Hello')
        chat.close()

    def test_the_window_remembers_its_place_and_size(self):
        chat = self.window()
        chat.snap.side = None
        chat.move(10, 10)
        chat.resize(640, 480)
        saved = chat.geometry()
        chat.close()
        self.assertEqual(core.chatbot_geometry(self.project), (saved.x(), saved.y(), saved.width(), saved.height()))
        again = self.window()
        self.assertEqual((again.width(), again.height()), (saved.width(), saved.height()))
        again.close()

    def test_the_chat_opens_docked_beside_zygote_the_first_time_and_separate_is_only_enabled_while_docked(self):
        chat = self.window()
        chat.show()
        chat.start()
        self.assertEqual(chat.snap.side, 'right')
        self.assertTrue(chat.separate_button.isEnabled())
        chat.separate_button.click()
        self.assertIsNone(chat.snap.side)
        self.assertFalse(chat.separate_button.isEnabled())
        chat.close()

    def test_the_panel_moves_into_a_tab_page_and_back_and_the_page_is_the_same(self):
        chat = self.window()
        chat.show()
        view = chat.panel.view
        page = QWidget()
        QVBoxLayout(page)
        chat.enter_tab(page)
        self.assertIs(chat.panel.view, view)                                           # the same page, not a new one
        self.assertTrue(page.isAncestorOf(view))
        self.assertFalse(chat.isVisible())
        self.assertTrue(chat.in_tab)
        self.assertFalse(chat.separate_button.isVisibleTo(chat))                       # nothing to separate in the tab
        self.assertTrue(chat.undock_button.isVisibleTo(chat))
        chat.leave_tab()
        self.assertTrue(chat.isVisible())
        self.assertTrue(chat.isAncestorOf(view))
        self.assertTrue(chat.separate_button.isVisibleTo(chat))
        chat.close()

    def test_closing_by_zygote_keeps_the_project_open_and_closing_by_the_person_clears_it(self):
        chat = self.window()
        core.set_chatbot_open(self.project, True)
        chat.close_for_zygote()
        self.assertTrue(core.chatbot_open(self.project))
        other = self.window()
        other.close()
        self.assertFalse(core.chatbot_open(self.project))


if __name__ == '__main__':
    unittest.main()
