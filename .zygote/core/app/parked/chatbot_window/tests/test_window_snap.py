"""PARKED tests of window_snap.py (the Chatbot window and Zygote sticking together). Two plain windows stand for the two real ones.
They reach the code by its place next to this folder only (no path of Zygote's tree), and they are run only by RUN_TESTS.bat of the parked folder: Zygote's own suite never runs them."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))                         # the folder with window_snap.py

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication


class SnapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def pair(self):
        from PySide6.QtWidgets import QWidget
        from window_snap import WindowSnap

        class Main(QWidget):
            def moveEvent(self, event):
                if hasattr(self, 'snap'):
                    self.snap.main_moved()

            resizeEvent = moveEvent

        class Chat(QWidget):
            def moveEvent(self, event):
                if hasattr(self, 'snap'):
                    self.snap.chat_moved()

            def resizeEvent(self, event):
                if hasattr(self, 'snap'):
                    self.snap.chat_resized()

        main, chat = Main(), Chat()
        main.setGeometry(100, 100, 900, 600)
        chat.setGeometry(1500, 900, 400, 300)
        main.show()
        chat.show()
        chat.snap = WindowSnap(chat, main)
        main.snap = chat.snap
        self.addCleanup(chat.snap.close)                                                          # the outline window of the snap goes with the test
        self.app.processEvents()
        return main, chat

    def hold_button(self):
        from PySide6.QtCore import Qt
        patch = mock.patch('window_snap.QGuiApplication.mouseButtons', return_value=Qt.LeftButton)
        patch.start()
        self.addCleanup(patch.stop)
        return patch

    def release_event(self, widget, non_client=False):
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        kind = QEvent.NonClientAreaMouseButtonRelease if non_client else QEvent.MouseButtonRelease
        event = QMouseEvent(kind, QPointF(5, 5), QPointF(5, 5), Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
        QApplication.sendEvent(widget, event)

    def test_the_ghost_is_a_thin_outline_and_the_window_is_not_touched_until_the_mouse_goes_up(self):
        from window_snap import Ghost
        self.hold_button()
        main, chat = self.pair()
        frame = main.frameGeometry()
        chat.move(frame.right() + 1 + 15, frame.top() + 40)
        self.assertIsInstance(chat.snap.ghost, Ghost)
        self.assertTrue(chat.snap.ghost.isVisible())
        self.assertEqual(chat.snap.ghost.geometry().height(), frame.height())
        self.assertTrue(chat.snap.ghost.testAttribute(Qt.WA_TranslucentBackground))               # never a filled box
        self.assertEqual(chat.height(), 300)
        self.assertIsNone(chat.snap.side)
        self.assertTrue(chat.snap.pending)
        self.release_event(chat)                                                                  # the mouse goes up: this is the only thing that decides
        self.assertFalse(chat.snap.ghost.isVisible())
        self.assertEqual(chat.snap.side, 'right')
        self.assertEqual(chat.frameGeometry().height(), frame.height())
        self.assertFalse(chat.snap.pending)
        chat.close()
        main.close()

    def test_the_title_bar_release_event_decides_too_and_out_of_range_stays_free(self):
        self.hold_button()
        main, chat = self.pair()
        frame = main.frameGeometry()
        chat.move(frame.right() + 1 + 60, frame.top() + 40)
        self.assertFalse(chat.snap.ghost.isVisible())
        self.release_event(chat, non_client=True)
        self.assertIsNone(chat.snap.side)
        self.assertEqual((chat.x(), chat.height()), (frame.right() + 1 + 60, 300))
        chat.move(frame.right() + 1 + 10, frame.top())
        self.release_event(chat, non_client=True)
        self.assertEqual(chat.snap.side, 'right')
        chat.close()
        main.close()

    def test_there_is_no_timer_in_the_snap(self):
        import window_snap as module
        self.assertNotIn('QTimer', open(module.__file__, encoding='utf-8').read())
        main, chat = self.pair()
        self.assertFalse(hasattr(chat.snap, 'release_timer'))
        chat.close()
        main.close()

    def test_a_move_with_no_button_held_is_a_place_that_was_set_and_decides_at_once(self):
        main, chat = self.pair()
        frame = main.frameGeometry()
        chat.move(frame.right() + 1 + 8, frame.top())
        self.assertEqual(chat.snap.side, 'right')
        chat.close()
        main.close()

    def test_docked_dragging_the_chat_moves_zygote_too_and_dragging_zygote_moves_the_chat(self):
        main, chat = self.pair()
        frame = main.frameGeometry()
        chat.move(frame.right() + 1 + 5, frame.top())
        self.assertEqual(chat.snap.side, 'right')
        main_before = main.pos()
        chat.move(chat.x() + 100, chat.y() + 30)
        self.assertEqual(main.pos().x(), main_before.x() + 100)
        self.assertEqual(main.pos().y(), main_before.y() + 30)
        self.assertEqual(chat.frameGeometry().left(), main.frameGeometry().right() + 1)
        chat_before = chat.pos()
        main.move(main.x() - 40, main.y() + 10)
        self.assertEqual(chat.pos().x(), chat_before.x() - 40)
        self.assertEqual(chat.snap.side, 'right')                                                 # still docked: nothing but Separate frees it
        chat.close()
        main.close()

    def test_resizing_the_chat_by_an_outer_edge_resizes_zygote_in_the_matching_dimension(self):
        main, chat = self.pair()
        frame = main.frameGeometry()
        chat.move(frame.right() + 1 + 5, frame.top())
        width = main.width()
        chat.resize(chat.width() + 50, chat.height() + 80)
        self.assertEqual(main.frameGeometry().height(), chat.frameGeometry().height())            # the height follows
        self.assertEqual(main.width(), width)                                                     # the width does not
        self.assertEqual(chat.snap.side, 'right')
        self.assertEqual(chat.frameGeometry().left(), main.frameGeometry().right() + 1)
        main.resize(main.width(), main.height() - 60)
        self.assertEqual(chat.frameGeometry().height(), main.frameGeometry().height())
        chat.close()
        main.close()

    def test_separate_frees_them_and_dragging_near_docks_them_again(self):
        main, chat = self.pair()
        frame = main.frameGeometry()
        chat.move(frame.right() + 1 + 5, frame.top())
        chat.snap.separate()
        self.assertIsNone(chat.snap.side)
        before = main.pos()
        chat.move(chat.x() + 400, chat.y())
        self.assertEqual(main.pos(), before)                                                      # free: independent
        frame = main.frameGeometry()
        chat.move(frame.right() + 1 + 12, frame.top())
        self.assertEqual(chat.snap.side, 'right')
        chat.close()
        main.close()

    def test_separate_pops_the_chat_out_of_the_snap_range_on_the_side_it_was_docked(self):
        main, chat = self.pair()
        frame = main.frameGeometry()
        chat.move(frame.right() + 1 + 5, frame.top())
        self.assertEqual(chat.snap.side, 'right')
        before = chat.frameGeometry()
        chat.snap.separate(pop=True)
        self.assertIsNone(chat.snap.side)
        self.assertEqual(chat.frameGeometry().left(), before.left() + chat.snap.POP)
        self.assertIsNone(chat.snap.nearest())                                                    # out of the range: it does not snap back
        chat.close()
        main.close()

    def test_the_shared_edge_resizes_the_chat_and_pulling_it_out_of_range_separates_at_the_release(self):
        self.hold_button()
        main, chat = self.pair()
        frame = main.frameGeometry()
        chat.move(frame.right() + 1 + 5, frame.top())
        self.release_event(chat)
        self.assertEqual(chat.snap.side, 'right')
        main_before = main.frameGeometry()
        left = chat.frameGeometry().left()
        chat.setGeometry(chat.x() + 12, chat.y(), chat.width() - 12, chat.height())               # shared edge in 12 px: still in range
        self.assertEqual(main.frameGeometry(), main_before)                                       # Zygote is not touched
        self.assertTrue(chat.snap.pending)
        self.release_event(chat, non_client=True)
        self.assertEqual(chat.snap.side, 'right')
        self.assertEqual(chat.frameGeometry().left(), main.frameGeometry().right() + 1)           # the edge is against Zygote again
        chat.setGeometry(chat.x() + 100, chat.y(), chat.width() - 100, chat.height())             # pulled 100 px out
        self.assertEqual(main.frameGeometry(), main_before)
        self.release_event(chat, non_client=True)
        self.assertIsNone(chat.snap.side)                                                         # separated, and it stays where it was put
        chat.close()
        main.close()

    def test_a_docked_pair_is_raised_as_one_and_a_free_pair_is_not(self):
        main, chat = self.pair()
        frame = main.frameGeometry()
        chat.move(frame.right() + 1 + 5, frame.top())
        calls = []
        main.raise_ = lambda: calls.append('main')
        chat.raise_ = lambda: calls.append('chat')
        main.isActiveWindow = lambda: False
        chat.isActiveWindow = lambda: True
        chat.snap.activated(chat, main)
        self.assertEqual(calls, ['main', 'chat'])                                                 # the partner first, the touched one on top
        calls.clear()
        chat.snap.separate()
        chat.snap.activated(chat, main)
        self.assertEqual(calls, [])
        chat.close()
        main.close()

    def test_minimize_and_restore_go_to_both_while_snapped_and_maximize_raises_the_other_once(self):
        from PySide6.QtCore import Qt
        main, chat = self.pair()
        frame = main.frameGeometry()
        chat.move(frame.right() + 1 + 5, frame.top())
        chat.snap.release()
        calls = []
        chat.showMinimized = lambda: calls.append('chat minimized')
        chat.raise_ = lambda: calls.append('chat raised')
        main.setWindowState(Qt.WindowMinimized)
        chat.snap.state_changed(main, chat)
        main.setWindowState(Qt.WindowMaximized)
        chat.snap.state_changed(main, chat)
        self.assertEqual(calls, ['chat minimized', 'chat raised'])
        chat.snap.separate()                                                                      # free: independent
        calls.clear()
        main.setWindowState(Qt.WindowMinimized)
        chat.snap.state_changed(main, chat)
        self.assertEqual(calls, [])
        chat.close()
        main.close()


if __name__ == '__main__':
    unittest.main()
