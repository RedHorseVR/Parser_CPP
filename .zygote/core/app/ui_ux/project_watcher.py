"""Z 2.19.80: the project's own files, watched for changes (one QFileSystemWatcher per Chatbot panel, owned by it; a message from the system, no timer, no process).
It tells the owner ONE thing: something changed (`changed`), so Send ZIP can light up. Watched: the files a ZIP carries and their folders, never the core (.zygote) and never
the folders a ZIP leaves out. A path the system will not let it watch (locked) is named once in the Zygote log (`problem`), by its folder or its file, and nothing stops."""
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QMetaObject, QObject, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication

from functional import core


class ProjectWatcher(QObject):
    changed = Signal()                                   # something in the project changed, or the window came back (an edit made elsewhere is seen here)
    problem = Signal(str)                                # a folder or a file that cannot be watched (named once)

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = Path(project)
        self.reported = set()
        self.queued = False
        self.watcher = QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(self.heard)
        self.watcher.fileChanged.connect(self.heard)
        QGuiApplication.instance().applicationStateChanged.connect(self.state_changed)
        self.watch()

    def wanted(self):
        """(folders, files) to watch: the files a ZIP carries (outside .zygote) and the folders that hold them."""
        folders, files = {str(self.project)}, []
        for path, name in core.package_files(self.project, False, False):
            if core.under(name, '.zygote'):
                continue
            files.append(str(path))
            folders.add(str(path.parent))
        return sorted(folders), files

    def watch(self):
        """Watch what is not watched yet (a file replaced by an editor drops out of the list and is added again)."""
        folders, files = self.wanted()
        have = set(self.watcher.directories()) | set(self.watcher.files())
        for path in folders + files:
            if path in have:
                continue
            if not self.watcher.addPath(path) and path not in self.reported:
                self.reported.add(path)
                self.problem.emit(f'The system will not let Zygote watch {Path(path).name or path} (in use?): changes there are seen when the window comes back.')

    def heard(self, _path=''):
        """Many changes in one turn of the event loop (an install) are one message: the queued call runs once, after them."""
        if not self.queued:
            self.queued = True
            QMetaObject.invokeMethod(self, 'tell', Qt.QueuedConnection)

    @Slot()
    def tell(self):
        self.queued = False
        self.watch()
        self.changed.emit()

    def state_changed(self, state):
        if state == Qt.ApplicationActive:
            self.heard()
