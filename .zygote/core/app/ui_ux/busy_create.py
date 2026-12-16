"""Z 2.20.25.26 (Luis): Create project is slow for a big dropped folder (copies, zips, a read-back of the .git). The work runs on ONE thread (authorized by Luis, declared in the release notes: this is the only thread
this file starts) while the window shows a splash with a busy bar that moves by itself; the splash goes when the thread ends. A failure on the thread is raised again on the window's own thread: nothing is hidden."""
from PySide6.QtCore import QEventLoop, QThread, Qt
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

from ui_ux.cylon import Cylon

from functional import core


class BusyWorker(QThread):
    """Runs ONE callable on its own thread (the one authorized thread of the busy splash: Z 2.20.25.26 for Create, Z 2.20.25.27 for the first send) and keeps its answer, or the error for the window's thread.
    The callable touches no widget."""

    def __init__(self, work):
        super().__init__()
        self.work = work
        self.answer = None
        self.error = None

    def run(self):
        try:
            self.answer = self.work()
        except Exception as error:                      # kept and raised again on the window's thread: the caller says it
            self.error = error


class BusySplash(QDialog):
    """The splash: the words and the Cylon eye (a light that sweeps by itself) until the work is done. It takes no input."""

    def __init__(self, words):
        super().__init__(None, Qt.SplashScreen | Qt.WindowStaysOnTopHint)
        self.setObjectName('busysplash')
        layout = QVBoxLayout(self)
        label = QLabel(words)
        label.setAlignment(Qt.AlignCenter)
        self.eye = Cylon(self, height=14)                  # Z 2.20.25.40 (Luis): the ONE busy light of Zygote (the same Cylon eye as the AI agents window and the chat loading cover); it moves while the splash is up
        self.eye.set_running(True)
        layout.addWidget(label)
        layout.addWidget(self.eye)
        self.setMinimumWidth(380)

    def done(self, result):
        self.eye.set_running(False)                        # the eye stops with the splash: no timer is left running
        super().done(result)

    def closeEvent(self, event):
        self.eye.set_running(False)
        super().closeEvent(event)


def run_busy(words, work, parent_window=None):
    """The ONE way slow work runs under a splash: the splash is up first, the work runs on the one thread, the splash goes when it ends; returns the work's answer, or raises what it raised."""
    splash = BusySplash(words)
    splash.show()
    worker = BusyWorker(work)
    loop = QEventLoop()
    worker.finished.connect(loop.quit)
    worker.start()
    loop.exec()
    worker.wait()
    splash.close()
    if worker.error is not None:
        raise worker.error
    return worker.answer


def create_with_splash(parent_folder, name, record, code, keep_out):
    """The ONE way a project is made from the panel: the splash is up and the work runs on the one thread; returns the folder, or raises what the work raised."""
    return run_busy(core.ui_texts()['creating_busy'], lambda: core.create_project(parent_folder, name, record, code=code, keep_out=keep_out))
