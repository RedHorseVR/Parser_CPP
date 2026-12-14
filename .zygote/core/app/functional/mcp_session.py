"""The MCP session (Z 2.19.126.64; Z 2.19.126.77, protocol v2): the tokens of a bridge, ONE PER PROJECT.

Luis (2026-12-09): every Zygote window that takes part has its own token. A call carries the project name AND its token (the plain arguments `project` and `token`); the bridge accepts only the pair and
routes the call by the name, never by which window has the focus. A token is made once for a project and kept for the whole session: pressing the MCP button again gives the SAME token. A wrong token,
an unknown name or a missing one is refused and changes nothing. The hash is gone (a chatbot's standard connector cannot compute one); the pair, the this-computer-only server and the narrow tools are the guard,
and the MCP button ends it all.
Plain Python, no Qt, no files, no timers: the tokens live in memory and go with the session."""
import hmac
import secrets
import threading


def mint():
    """A new long random token."""
    return secrets.token_urlsafe(32)


class McpSession:
    """The tokens of one bridge, by project name. accept() is the only door."""

    def __init__(self):
        self.lock = threading.Lock()
        self.tokens = {}

    def token_for(self, project):
        """The token of this project: made the first time, then the same every time it is asked."""
        with self.lock:
            if project not in self.tokens:
                self.tokens[project] = mint()
            return self.tokens[project]

    def accept(self, project, token):
        """True only when the project is known AND the token is its token. Anything else: False, nothing runs."""
        if not isinstance(project, str) or not project or not isinstance(token, str) or not token:
            return False
        with self.lock:
            known = self.tokens.get(project)
        return known is not None and hmac.compare_digest(token, known)

    def why_refused(self, project, token, held=()):
        """The plain reason a call was refused (Z 2.19.126.86): the chat is told WHICH part is wrong, so it asks for the right thing. `held` = the project names of the windows that are attached."""
        if not isinstance(project, str) or not project:
            return 'the call has no "project" argument'
        if not isinstance(token, str) or not token:
            return f'the call has no "token" argument for project {project}'
        with self.lock:
            known = self.tokens.get(project)
            names = sorted(self.tokens)
        if known is None:
            where = f' Projects with a token on this bridge: {", ".join(names)}.' if names else ' No project has a token on this bridge: it was restarted or turned off.'
            return f'this bridge has no token for the project "{project}" (the name is spelled differently, the window of that project has not asked for one yet, or MCP was turned off and on again, which makes new tokens).{where}'
        return f'the token is not the current token of the project "{project}" (MCP was turned off and on again since it was typed, so every older token is dead). The newest token is the LAST one typed into the chat by the green MCP button'

    def forget(self, project):
        """The project's window left the bridge: its token is gone with it."""
        with self.lock:
            self.tokens.pop(project, None)
