"""The MCP tunnel (Z 2.19.126.62): ONE cloudflared process that gives the bridge an https address a chatbot can reach.

Approved by Luis (2026-12-08): one process, started only by the MCP button going in, ended only by the button going out, the red X or the window closing. No timer, no
watchdog, no restart: when the program ends by itself or cannot start, Zygote says so and waits. It is a QProcess (events, no thread, no polling). Nothing is started when the
program is not found; the address is read from the program's own words when it prints one."""
import re
import shutil

from PySide6.QtCore import QObject, QProcess, Signal

import tunnelfetch


class McpTunnel(QObject):
    address = Signal(str)          # the https address, once the program says it
    problem = Signal(str)          # a plain sentence: not found, could not start, ended

    def __init__(self, program, pattern, parent=None):
        super().__init__(parent)
        self.program = program
        self.pattern = re.compile(pattern)
        self.process = None
        self.url = ''
        self.stopping = False
        self.output = ''                                  # Z 2.19.126.84: the program's own words (the newest part), so an end says WHY in its own words

    def found(self):
        """The full path of the program: on the PATH, else the copy Setup fetched into the bin folder. None when neither."""
        return shutil.which(self.program) or tunnelfetch.installed(self.program)

    def arguments(self, port):
        """cloudflared in its quick-tunnel mode: no account, no file. The host header is made local so the bridge's own this-computer-only check stays as it is."""
        return ['tunnel', '--no-autoupdate', '--url', f'http://127.0.0.1:{port}', '--http-host-header', f'127.0.0.1:{port}']

    def start(self, port):
        """Starts the one process. Returns False (and says why through `problem`) when it cannot."""
        path = self.found()
        if path is None:
            self.problem.emit(f'The tunnel program "{self.program}" is not installed (it was not found on the PATH). The bridge works on this computer only until it is.')
            return False
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyRead.connect(self.read)
        self.process.errorOccurred.connect(self.failed)
        self.process.finished.connect(self.ended)
        self.process.start(path, self.arguments(port))
        return True

    def read(self):
        if self.process is None:
            return
        text = bytes(self.process.readAll()).decode('utf-8', errors='replace')
        self.output = (self.output + text)[-3000:]
        if self.url:
            return
        found = self.pattern.search(text)
        if found:
            self.url = found.group(0)
            self.address.emit(self.url)

    def failed(self, _error):
        if not self.stopping and self.process is not None:
            self.problem.emit(f'The tunnel program could not run: {self.process.errorString()}. The bridge works on this computer only.')

    def ended(self, code, _status):
        if not self.stopping:
            self.url = ''
            lines = [line.strip() for line in self.output.replace('\r', '').split('\n') if line.strip()][-6:]
            said = ('\nThe program said:\n' + '\n'.join(lines)) if lines else '\nThe program printed nothing.'
            self.problem.emit(f'The tunnel ended by itself (exit code {code}). Nothing is restarted: press MCP out and in again to try once more.{said}')

    def is_running(self):
        return self.process is not None and self.process.state() != QProcess.NotRunning

    def stop(self):
        """Ends the process (asks, then insists after three seconds). Safe to call when nothing runs."""
        self.stopping = True
        if self.process is None:
            return
        process, self.process = self.process, None
        if process.state() != QProcess.NotRunning:
            process.finished.connect(process.deleteLater)       # nothing waits: the UI thread never blocks on the program (Z 2.19.126.85)
            process.kill()
        else:
            process.deleteLater()
        self.url = ''
