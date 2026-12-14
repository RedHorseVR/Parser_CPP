"""The MCP router (Z 2.19.126.72; Z 2.19.126.77: ROUTE BY NAME). Luis (2026-12-09): a call carries the project name and its token, and the NAME decides which Zygote window answers, from its own workbench and its own
commands folder. The focus decides nothing: two chats can work at once, one in each project, without crossing.

One Zygote window owns the server and the tunnel (its project is the owner's). Another Zygote window is a separate program: it attaches to the owner over the local bridge port (one held connection, served by
one worker thread of that window: the thread Luis authorised for the MCP work) and runs the calls the owner sends it, answering each one back. Nothing polls and nothing is on a timer: a call waits on an
event until its answer arrives (or the window goes). A project name is held by ONE window at a time: a second window of the same project is refused loudly.
Plain Python, no Qt, no files: the state lives in memory and goes with the bridge."""
import itertools
import time
import queue
import threading

class RouterError(RuntimeError):
    """A call cannot reach the window of its project: its words are what the chatbot is told."""


class Remote:
    """One attached window: the calls waiting to be sent to it, and the answers they wait for."""

    def __init__(self, window_id, project):
        self.window_id, self.project = window_id, project
        self.since = time.strftime('%H:%M:%S')
        self.outbox = queue.Queue()                            # JSON-able dicts for the window; None ends the attachment
        self.pending = {}                                      # call id -> [event, text, failed]


class McpRouter:
    def __init__(self, owner_project):
        self.lock = threading.Lock()
        self.owner_project = owner_project                     # the project of the window that owns the bridge
        self.remotes = {}                                      # window id -> Remote
        self.numbers = itertools.count(1)
        self.left = {}                                         # project -> (why it left, when): what the chat is told when no window answers (Z 2.19.126.78)
        self.refused = {}                                      # project -> (window id that was refused, when)

    def attach(self, window_id, project):
        """A window attaches (or attaches again: the older attachment of the same window is ended). Returns its Remote. A project name that another window (or the owner) already holds is refused."""
        remote = Remote(window_id, project)
        with self.lock:
            if project == self.owner_project:
                raise RouterError(f'The project {project} is the one this bridge was started for: a second window of it cannot attach.')
            for other in self.remotes.values():
                if other.project == project and other.window_id != window_id:
                    self.refused[project] = (window_id, time.strftime('%H:%M:%S'))
                    raise RouterError(f'The project {project} is already attached by another window (window {other.window_id}, attached since {other.since}). This window ({window_id}) was refused. Close one of the two windows of {project}.')
            older = self.remotes.get(window_id)
            self.remotes[window_id] = remote
            self.left.pop(project, None)
            self.refused.pop(project, None)
        if older is not None:
            self.drop(older, 'The window attached again.')
        return remote

    def detach(self, remote):
        """The window's connection ended: calls still waiting for it fail loudly."""
        with self.lock:
            if self.remotes.get(remote.window_id) is remote:
                del self.remotes[remote.window_id]
                self.left[remote.project] = ('its window closed or lost its link', time.strftime('%H:%M:%S'))
        self.drop(remote, 'The window of this project is gone.')

    def drop(self, remote, words):
        remote.outbox.put(None)
        for entry in list(remote.pending.values()):
            entry[1], entry[2] = words, True
            entry[0].set()

    def known(self, project):
        """True when the owner's project or an attached window holds this name."""
        with self.lock:
            return project == self.owner_project or any(one.project == project for one in self.remotes.values())

    def target(self, project):
        """The window of this project: None for the owner's own, else its Remote. A name nobody holds: RouterError."""
        with self.lock:
            if project == self.owner_project:
                return None
            for one in self.remotes.values():
                if one.project == project:
                    return one
            why = self.left.get(project)
            refused = self.refused.get(project)
        words = f'No Zygote window of the project "{project}" is attached to this bridge.'
        if why:
            words += f' The window that was attached left at {why[1]}: {why[0]}.'
        if refused:
            words += f' A second window of this project was refused at {refused[1]} because the project name was held (window {refused[0]}).'
        raise RouterError(words + ' Ask the person to open the project window and press its MCP button.')

    def send(self, remote, name, arguments, seconds):
        """The call goes to the window; this waits for its answer. Returns (text, failed). Raises RouterError when the window gives no answer in time (the call is dropped)."""
        call_id = next(self.numbers)
        entry = [threading.Event(), '', False]
        remote.pending[call_id] = entry
        remote.outbox.put({'id': call_id, 'name': name, 'arguments': arguments})
        try:
            if not entry[0].wait(seconds):
                raise RouterError(f'The window {remote.project} did not answer in {seconds} seconds (a question or a program may be waiting in it). The request was dropped.')
            return entry[1], entry[2]
        finally:
            remote.pending.pop(call_id, None)

    def answer(self, window_id, call_id, text, failed):
        """The window's answer to a call. False when nothing waits for it (the call was dropped)."""
        with self.lock:
            remote = self.remotes.get(window_id)
        entry = remote.pending.get(call_id) if remote is not None else None
        if entry is None:
            return False
        entry[1], entry[2] = text, bool(failed)
        entry[0].set()
        return True

    def close(self):
        """The bridge goes: every attachment ends and every waiting call is told."""
        with self.lock:
            remotes, self.remotes = list(self.remotes.values()), {}
        for remote in remotes:
            self.drop(remote, 'The Zygote bridge was turned off.')
