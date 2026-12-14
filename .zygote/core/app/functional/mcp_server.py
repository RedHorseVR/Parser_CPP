"""The MCP bridge's server (Z 2.19.126.61): a small MCP server (JSON-RPC 2.0 over HTTP, POST /mcp) that listens on THIS COMPUTER only (127.0.0.1). Standard library only; no Qt in here.

What it does: answers initialize, ping, tools/list and tools/call. The tools and what they do belong to the `owner` (ui_ux/mcp_bridge.py): owner.tools() is the list, owner.call(name, arguments) runs one and
returns its words (or raises McpToolError with the words of the refusal), owner.note(text) is where the server says what happened (the Zygote log).

Rules it keeps (the doctrine): it starts only when start() is called (a button press) and ends only when stop() is called (the same button, or the window closing); nothing polls and nothing is
left running (the serving thread is the server itself, waiting for a request, and it ends with stop()). The port is exclusive: a second server on the same port is refused loudly
(McpInUse), never shared. A request from a web page (it carries an Origin that is not this computer) or addressed to another name is refused: only a program on this computer may call it."""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROTOCOL = '2025-03-26'
PATH = '/mcp'
MAX_BODY = 1024 * 1024
LOCAL_NAMES = ('127.0.0.1', 'localhost')
LOOK_PATH = '/zygote'                                                          # Z 2.19.126.69: who started this bridge (a Zygote window asks it when it is entered)
TOKEN_PATH = '/zygote/token'                                                   # the token of a project (the same one every time it is asked)
ATTACH_PATH = '/zygote/attach'                                                 # Z 2.19.126.72: another Zygote window attaches: one held connection the owner sends its calls through
RESULT_PATH = '/zygote/result'                                                 # that window's answer to one call
TUNNEL_HEADERS = ('cf-', 'x-forwarded', 'cdn-loop', 'x-real-ip', 'forwarded')  # what the tunnel adds to every request it carries: the two local paths refuse them


class McpError(RuntimeError):
    """The server cannot be started or used: its words are what the person reads."""


class McpInUse(McpError):
    """The port is held by another server (another Zygote window, or another program)."""


class McpToolError(RuntimeError):
    """A tool refused or failed: its words go back to the chatbot as the tool's answer (isError)."""


class McpDispatcher:
    """One JSON-RPC message in, the answer out (None for a notification). No HTTP in here, so it is tested on its own."""

    def __init__(self, owner):
        self.owner = owner

    def handle(self, message):
        if not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or 'method' not in message:
            return self.failure(message.get('id') if isinstance(message, dict) else None, -32600, 'Not a JSON-RPC 2.0 request.')
        method, ident = message['method'], message.get('id')
        if 'id' not in message:
            return None                                                        # a notification (notifications/initialized ...): nothing to answer
        if method == 'initialize':
            return self.success(ident, {'protocolVersion': PROTOCOL, 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'Zygote', 'version': self.owner.version()}})
        if method == 'ping':
            return self.success(ident, {})
        if method == 'tools/list':
            return self.success(ident, {'tools': self.owner.tools()})
        if method == 'tools/call':
            return self.call(ident, message.get('params') or {})
        return self.failure(ident, -32601, f'Zygote does not know the method {method}.')

    def call(self, ident, params):
        name, arguments = params.get('name'), params.get('arguments') or {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return self.failure(ident, -32602, 'tools/call needs a tool name and an arguments object.')
        try:
            text, failed = self.owner.call(name, arguments), False
        except McpToolError as error:
            text, failed = str(error), True
        return self.success(ident, {'content': [{'type': 'text', 'text': text}], 'isError': failed})

    @staticmethod
    def success(ident, result):
        return {'jsonrpc': '2.0', 'id': ident, 'result': result}

    @staticmethod
    def failure(ident, code, text):
        return {'jsonrpc': '2.0', 'id': ident, 'error': {'code': code, 'message': text}}


class McpHandler(BaseHTTPRequestHandler):
    """One HTTP request: POST /mcp with one JSON-RPC message. Everything else is refused."""
    server_version = 'ZygoteBridge'
    protocol_version = 'HTTP/1.1'

    def log_message(self, *arguments):
        pass                                                                   # the owner says what happened (the Zygote log), not the console

    def reply(self, status, body=None):
        data = b'' if body is None else json.dumps(body).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def from_this_computer(self):
        """The Host names this computer, and no web page sent it (a page's request carries an Origin)."""
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0].strip('[]')
        return host in LOCAL_NAMES and not self.headers.get('Origin')

    def came_through_tunnel(self):
        """The tunnel (cloudflared) adds its own headers to every request it carries; an outside caller cannot take them off."""
        return any(name.lower().startswith(TUNNEL_HEADERS) for name in self.headers.keys())

    def local_only(self):
        """The two local paths: a program on this computer only, never a request that came through the tunnel."""
        if self.from_this_computer() and not self.came_through_tunnel():
            return True
        self.server.owner.note('MCP: a request for a local path of the bridge came from outside and was refused.')
        self.reply(403, {'error': 'This path answers a program on this computer only.'})
        return False

    def query(self, name):
        from urllib.parse import parse_qs, urlsplit
        return (parse_qs(urlsplit(self.path).query).get(name) or [''])[0]

    def attach(self):
        """The held connection of another window: one JSON line per call, sent as it comes (no polling: the thread waits on the window's outbox). It ends when the owner ends it or the window closes it."""
        router = self.server.owner.router
        try:
            remote = router.attach(self.query('window'), self.query('project'))
        except RuntimeError as error:                                          # the project name is already held: said loudly, to the window and in the log
            self.server.owner.note(f'MCP: an attach was refused: {error}')
            self.reply(409, {'error': str(error)})
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/x-ndjson')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                job = remote.outbox.get()
                if job is None:
                    break
                self.wfile.write(json.dumps(job).encode('utf-8') + b'\n')
                self.wfile.flush()
        except OSError:
            pass                                                               # the window closed its end (found at the next write)
        finally:
            router.detach(remote)
            self.server.owner.note(f'MCP: the window {remote.project} is no longer attached.')

    def routed(self, path):
        """The two local paths of a window that is not the owner. True when handled."""
        owner = self.server.owner
        if path == ATTACH_PATH:
            if self.local_only():
                self.attach()
            return True
        if path == RESULT_PATH:
            if not self.local_only():
                return True
            try:
                size = int(self.headers.get('Content-Length') or 0)
                data = json.loads(self.rfile.read(size).decode('utf-8') or '{}') if 0 < size <= MAX_BODY else {}     # the body is always read: left unread it would be taken for the next request
                handled = owner.window_answered(str(data.get('window', '')), data.get('id'), str(data.get('text', '')), bool(data.get('failed')))
                self.reply(200, {'answered': handled})
            except (ValueError, UnicodeDecodeError, RuntimeError) as error:
                self.reply(400, {'error': str(error)})
            return True
        return False

    def do_POST(self):
        if self.routed(self.path.split('?')[0]):
            return
        if self.path.split('?')[0] == TOKEN_PATH:
            if self.local_only():
                self.reply(200, {'token': self.server.owner.token_for(self.query('project'))})
            return
        if not self.from_this_computer():
            self.server.owner.note('MCP: a request that did not come from a program on this computer was refused.')
            return self.reply(403, {'error': 'Only a program on this computer may call the Zygote bridge.'})
        if self.path.split('?')[0] != PATH:
            return self.reply(404, {'error': f'The bridge answers at {PATH}.'})
        try:
            size = int(self.headers.get('Content-Length') or 0)
            if not 0 < size <= MAX_BODY:
                return self.reply(400, {'error': 'The request has no body, or it is too big.'})
            message = json.loads(self.rfile.read(size).decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return self.reply(400, McpDispatcher.failure(None, -32700, 'The body is not JSON.'))
        answers = [one for one in (self.server.dispatcher.handle(part) for part in message) if one is not None] if isinstance(message, list) else self.server.dispatcher.handle(message)
        if answers is None or answers == []:
            return self.reply(202)
        return self.reply(200, answers)

    def do_GET(self):
        if self.path.split('?')[0] == LOOK_PATH:
            if self.local_only():
                self.reply(200, self.server.owner.payload())
            return
        self.reply(405, {'error': 'The Zygote bridge answers POST requests only.'})

    do_DELETE = do_PUT = do_GET


class BridgeHttpServer(ThreadingHTTPServer):
    """The HTTP server. The address is never shared with a second listener. On Windows the setting that lets a restart reuse a closing port would also let a second server share a live one,
    so it stays off there; elsewhere it only lets a restart take a port that is merely closing (a live listener still refuses), so off then on again works at once."""
    allow_reuse_address = os.name != 'nt'
    daemon_threads = True

    def __init__(self, address, owner):
        self.owner = owner
        self.dispatcher = McpDispatcher(owner)
        super().__init__(address, McpHandler)


class McpServer:
    """Start and stop. One serving thread (the server waiting for requests); stop() ends it and lets the port go."""

    def __init__(self, host, port, owner):
        self.host, self.port, self.owner = host, port, owner
        self.http = None
        self.thread = None

    def url(self):
        return f'http://{self.host}:{self.port}{PATH}'

    def is_running(self):
        return self.http is not None

    def start(self):
        if self.http is not None:
            raise McpError('The bridge is already on.')
        try:
            self.http = BridgeHttpServer((self.host, self.port), self.owner)
        except OSError as error:
            self.http = None
            raise McpInUse(f'The MCP bridge is in use: port {self.port} on this computer is held by another Zygote window or another program ({error}). Nothing was started.') from error
        self.thread = threading.Thread(target=self.http.serve_forever, name='zygote-mcp', daemon=True)
        self.thread.start()

    def stop(self):
        if self.http is None:
            return
        http, thread, self.http, self.thread = self.http, self.thread, None, None
        http.shutdown()                                                        # ends serve_forever (the one thread); the port is let go below
        http.server_close()
        thread.join(5)
