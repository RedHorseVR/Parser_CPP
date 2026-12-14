"""A Zygote window that does not own the bridge but is attached to another window's (Z 2.19.126.72, route by name).

Luis (2026-12-09): the window whose project name the call carries answers the chatbot's calls, from its own workbench and its own commands folder. This window attaches to the owner over the local bridge port: ONE held
connection, served by ONE worker thread (the thread Luis authorised for the MCP work: a thread only, no process). The owner sends each call down that connection as a line; this window runs it on its own
window thread (the same WindowSide code as the owner's, so the same tools do the same things) and the worker posts the answer back.
Nothing polls and nothing is on a timer: the worker waits for the next line; a call waits for its job. The attachment ends when the owner ends it, or when this window closes it."""
import http.client
import json
import socket
import threading
import uuid

from urllib.parse import quote

from functional import core
from functional.mcp_server import McpToolError
from ui_ux.mcp_bridge import Job, WindowSide

WAIT_SECONDS = 15                                              # a little under the owner's wait, so this window's words arrive before the owner gives up


class AttachedBridge(WindowSide):
    def __init__(self, window, project_name):
        super().__init__(window, project_name)
        self.window_id = uuid.uuid4().hex
        self.connection = None
        self.thread = None
        self.attached = False                                  # the owner has answered the attach (the worker sets it)

    def start(self):
        if self.thread is not None:
            return
        self.thread = threading.Thread(target=self.serve, name='zygote-mcp-attached', daemon=True)
        self.thread.start()

    def is_attached(self):
        return self.thread is not None and self.thread.is_alive()

    def serve(self):
        """The worker thread: attach, then run each call the owner sends and answer it."""
        settings = core.mcp_settings()
        connection = http.client.HTTPConnection(settings['host'], settings['port'], timeout=None)
        self.connection = connection
        cause = 'the bridge closed the link (MCP went off there, or this window attached again)'
        try:
            connection.request('POST', f'/zygote/attach?window={self.window_id}&project={quote(self.started_by["project"])}', body=b'')
            answer = connection.getresponse()
            if answer.status != 200:
                cause = f'the bridge refused the attachment (status {answer.status}): {answer.read().decode("utf-8", "replace")}'
                self.note(f'MCP: {cause}')
                return
            self.attached = True
            self.note('MCP: this window is attached to the bridge; the calls that name its project come here.')
            while True:
                line = answer.readline()
                if not line:
                    break
                self.run_call(json.loads(line.decode('utf-8')))
        except (OSError, ValueError, http.client.HTTPException) as error:
            cause = f'the connection broke ({error})'
            self.note(f'MCP: the attachment to the bridge ended ({error}).')
        finally:
            self.attached = False
            connection.close()
            self.note(f'MCP: this window is no longer attached to the bridge: {cause}.')

    def run_call(self, data):
        """One call from the owner: run it on the window thread, wait for its words, post them back."""
        job = Job(data['name'], data.get('arguments') or {})
        self.job_ready.emit(job)
        if job.done.wait(WAIT_SECONDS):
            text, failed = job.text, job.failed
        else:
            job.abandoned = True
            text, failed = f'This window did not answer in {WAIT_SECONDS} seconds (a question or a program may be waiting in it). The request was dropped.', True
        core.mcp_bridge_post('/zygote/result', {'window': self.window_id, 'id': data['id'], 'text': text, 'failed': failed})

    def detach(self):
        """This window lets go (it closes, or the bridge answers no more): the held connection is shut, which ends the worker."""
        connection = self.connection
        if connection is not None and connection.sock is not None:
            try:
                connection.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        try:
            self.shut_down()
        except (core.ZygoteError, McpToolError):
            pass
