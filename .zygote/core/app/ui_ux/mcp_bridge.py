"""The MCP bridge of a Zygote window (Z 2.19.126.61): what a chatbot may do through the bridge, and how the server's request reaches the window.

The server (functional/mcp_server.py) answers on its own thread; Zygote's window may only be touched from its own thread. So a request becomes a Job: the server thread puts it on the window's thread
(a queued signal) and waits for its words; the window's thread runs it and finishes it. A tool that needs a folder to be read first (selecting a file whose folder is not listed yet) leaves
its job waiting; the folder's own "loaded" signal finishes it (no timer, no polling). A job the server gave up waiting for is dropped.

Every tool is the same path a button would take: Run presses the Run button; execute_command runs a tool of the commands folder through the Tools menu's own method; the workbench tools use the
tree and the folder views. Only a tool of the project's commands folder whose file says "mcp": true can be run; a file given to it must be inside the workbench and not one of Zygote's own."""
import datetime
import json
import threading
from functools import partial
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal

from functional import core
from functional.mcp_router import McpRouter, RouterError
from functional.mcp_server import McpToolError

WAIT_SECONDS = 20                                              # how long the server waits for the window (a dialog may be open)
LIST_LIMIT = 300                                               # most names workbench_list returns
TOOLS_FILE = Path(__file__).resolve().parents[1] / 'data' / 'mcp_tools.json'


class Job:
    """One tool call on its way to the window's thread."""

    def __init__(self, name, arguments):
        self.name, self.arguments = name, arguments
        self.done = threading.Event()
        self.text = ''
        self.failed = False
        self.abandoned = False
        self.wanted = None                                     # a file this job waits to select, once its folder is listed

    def finish(self, text, failed=False):
        self.text, self.failed = text, failed
        self.done.set()


class BridgeTools:
    """The tools, on the window's thread. A tool is the method of the same name as in data/mcp_tools.json; it returns its words or raises McpToolError."""

    def __init__(self, window, bridge):
        self.window, self.bridge = window, bridge
        self.written = []                                      # the temp files this session wrote (removed when MCP goes off)
        self.downloading = []                                  # download_file jobs that wait for their file (finished when it arrives, or when the bridge goes)

    def project(self):
        if self.window.project is None:
            raise McpToolError('No project is open in this Zygote window.')
        return self.window.project

    def inside(self, text, what):
        """A path the chatbot wrote, as an absolute path inside the workbench. '' is the top. Zygote's own folders and anything outside are refused."""
        path, rel = self.resolved(text, what)
        if rel and not core.is_working(core.clean_path(self.project()), path):
            raise McpToolError(f'{what}: "{text}" is one of Zygote\'s own items (.git, .zygote, zip, the launcher ...), not part of the workbench.')
        return path

    def seen(self, text, what):
        """Z 2.19.126.69: the path of something the chatbot may LOOK at: the workbench, and also the downloads folder and what is in it (read only: nothing here is ever written or run).
        Every other one of Zygote's own items is still refused."""
        path, rel = self.resolved(text, what)
        if rel.split('/')[0].lower() == core.DOWNLOADS_NAME:
            return path
        return self.inside(text, what)

    def resolved(self, text, what):
        """(absolute path, path relative to the workbench) of what the chatbot named. A spoken name works: case, spaces and underscores do not matter ('open Zygote runtime' finds Zygote_runtime); a bare name
        is looked for in the folder shown first, then its parent, then the top. Outside the workbench is refused."""
        project = core.clean_path(self.project())
        rel = str(text or '').replace('\\', '/').strip('/')
        if '..' in rel.split('/'):
            raise McpToolError(f'{what}: "{text}" is outside the workbench.')
        path = self.named(project, rel)
        self.window.say(f'MCP path ({what}): asked "{text}"; this window is project "{Path(project).name}" (focus: {self.window.isActiveWindow()}); the bridge was started by "{self.bridge.started_by.get("project")}"; tried {path}; exists: {path.exists()}')       # Z 2.19.126.74: one log line per path, to debug a call that resolves against the wrong window's workbench
        made = core.project_relative(project, path)
        if made is None:
            raise McpToolError(f'{what}: "{text}" is outside the workbench.')
        return path, made if rel else ''

    def named(self, project, rel):
        if not rel:
            return project
        parts = rel.split('/')
        starts = [project]
        shown = self.window.shown_folder() if len(parts) == 1 else None
        if shown:
            folder = Path(shown)
            starts = [one for one in (folder, folder.parent, project) if core.project_relative(project, one) is not None]
        for start in starts:
            found = self.walk(start, parts)
            if found is not None:
                return found
        return Path(project / rel)

    def walk(self, start, parts):
        here = Path(start)
        for part in parts:
            if not here.is_dir():
                return None
            if (here / part).exists():
                here = here / part
                continue
            same = [one for one in here.iterdir() if core.spoken_key(one.name) == core.spoken_key(part)]
            if len(same) != 1:
                return None
            here = same[0]
        return here

    def listed(self, entry):
        """An entry of a folder the chatbot looks at: the person's own items, and what is inside downloads."""
        project = core.clean_path(self.project())
        rel = core.project_relative(project, entry) or ''
        return core.is_working(project, entry) or rel.split('/')[0].lower() == core.DOWNLOADS_NAME

    def relative(self, path):
        return core.project_relative(core.clean_path(self.project()), path) or ''

    def run_project(self, arguments, job):
        button = self.window.run_button
        if not button.isEnabled():
            raise McpToolError('Run is not available now (the Run button is off).')
        self.window.say('MCP: Run')
        self.window.message_strip.show_message('Running (asked through the MCP bridge)')
        button.click()
        running = self.window.console_view().is_running()
        where = f'the Zygote window of project {self.bridge.started_by["project"]}'
        return f'Run pressed in {where}: the program was started in its Console tab (whether it printed anything is for the Console tab to show).' if running else f'Run pressed in {where}: nothing is running in its Console now (see the Zygote log; Zygote may be asking something).'

    def show_tab(self, arguments, job):
        """Z 2.19.126.78: show one tab of the bottom row (Zygote log, Project log, Console, a shell) by its spoken name."""
        wanted = core.spoken_key(arguments.get('name', ''))
        tabs = self.window.bottom_tabs
        names = [tabs.tabText(i) for i in range(tabs.count()) if tabs.tabText(i)]
        for i in range(tabs.count()):
            if tabs.tabText(i) and core.spoken_key(tabs.tabText(i)) == wanted:
                tabs.setCurrentIndex(i)
                self.window.say(f'MCP: showing the tab {tabs.tabText(i)}')
                return f'Showing the tab {tabs.tabText(i)}.'
        raise McpToolError(f'There is no tab "{arguments.get("name", "")}". Tabs: {", ".join(names)}.')

    def read_console(self, arguments, job):
        """Z 2.19.126.78: the last lines of the Console tab and whether its program still runs (read only)."""
        view = self.window.console_view()
        lines = [one.rstrip() for one in view.screen_text().splitlines()]
        count = max(1, min(int(arguments.get('lines') or 30), 200))
        tail = '\n'.join(lines[-count:]).strip()
        return f'{"Still running." if view.is_running() else "Not running (ended; the exit code is in the Zygote log when it is known)."}\n{tail or "(the Console shows nothing)"}'

    def press(self, button, words):
        if button is None or not button.isEnabled():
            raise McpToolError(f'{words} is not available now (its button is off or not there).')
        self.window.say(f'MCP: {words}')
        button.click()

    def press_commit(self, arguments, job):
        action = self.window.commit_action
        if not action.isEnabled():
            raise McpToolError('Commit is not available now (see its tooltip in the Git menu).')
        self.window.say('MCP: Commit')
        action.trigger()
        return 'Commit pressed: it runs the way the Git menu runs it (the Zygote log shows how it goes).'

    def press_git_push(self, arguments, job):
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(self.window, 'Push', 'The chatbot asks to push the commits to the remote (Git > Push). Allow?') != QMessageBox.Yes:
            return 'The person said no in the window: nothing was pushed.'
        action = self.window.push_action
        if not action.isEnabled():
            raise McpToolError('Push is not available now.')
        self.window.say('MCP: Git push (the person said yes)')
        action.trigger()
        return 'Pushed as Git > Push does (the Zygote log shows how it went).'

    def press_deploy(self, arguments, job):
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(self.window, 'Deploy', 'The chatbot asks to open Deploy. Allow?') != QMessageBox.Yes:
            return 'The person said no in the window: Deploy was not opened.'
        self.press(self.window.deploy_button, 'Deploy')
        return 'Deploy pressed: its window is open for the person.'

    def press_pull_zip(self, arguments, job):
        panel = self.window.chatbot_panel
        self.press(None if panel is None else panel.get_button, 'Pull ZIP')
        return 'Pull ZIP pressed.'

    def press_push_zip(self, arguments, job):
        panel = self.window.chatbot_panel
        self.press(None if panel is None else panel.send_button, 'Push ZIP')
        return 'Push ZIP pressed.'

    READ_BYTES = 60000                                         # Z 2.19.126.79: read_file never returns more than this (a bigger file is read in parts)
    SEND_BYTES = 20 * 1024 * 1024                              # send_file_to_chat refuses a bigger file, with a plain message

    def workbench_file(self, arguments, what):
        path = self.inside(arguments.get('path', ''), what)
        if not path.is_file():
            raise McpToolError(f'{what}: "{arguments.get("path", "")}" is not a file of the workbench.')
        return path

    def read_file(self, arguments, job):
        """Z 2.19.126.79: the live text of one workbench file, in parts (start line, line count); says its size and line total. A file that is not text is refused."""
        path = self.workbench_file(arguments, 'read_file')
        size = path.stat().st_size
        try:
            lines = path.read_text(encoding='utf-8').splitlines()
        except UnicodeDecodeError as error:
            raise McpToolError(f'read_file: {path.name} is not a text file ({size} bytes). Use send_file_to_chat to give it to the chat.') from error
        start = max(1, int(arguments.get('start') or 1))
        count = int(arguments.get('lines') or len(lines))
        chosen, used = [], 0
        for number in range(start, min(len(lines), start + count - 1) + 1):
            line = lines[number - 1]
            if used + len(line) + 1 > self.READ_BYTES:
                break
            chosen.append(line)
            used += len(line) + 1
        last = start + len(chosen) - 1
        more = f' More: call again with start {last + 1}.' if last < len(lines) else ''
        return f'{self.relative(path)}: {size} bytes, {len(lines)} lines. Lines {start} to {last}.{more}\n' + '\n'.join(chosen)

    def send_file_to_chat(self, arguments, job):
        """Z 2.19.126.79: the file goes into the chat through the one attach path the Send log and the handoff use (attach_file), with one short line and Enter. The file itself is kept."""
        path = self.workbench_file(arguments, 'send_file_to_chat')
        size = path.stat().st_size
        if size > self.SEND_BYTES:
            raise McpToolError(f'send_file_to_chat: {path.name} is {size} bytes; the limit is {self.SEND_BYTES} bytes.')
        panel = self.window.chatbot_panel
        if panel is None:
            raise McpToolError('send_file_to_chat: the Chatbot tab is not open in this Zygote window. Ask the person to open it.')
        self.window.say(f'MCP: sending {self.relative(path)} to the chat')
        panel.attach_file(path, f'File sent from Zygote: {path.name}', True)
        return f'Sending {self.relative(path)} ({size} bytes) to the chat: it arrives as an attached file with one short line, sent by Zygote.'

    def workbench_list(self, arguments, job):
        folder = self.seen(arguments.get('path', ''), 'workbench_list')
        if not folder.is_dir():
            raise McpToolError(f'workbench_list: "{arguments.get("path", "")}" is not a folder.')
        names = []
        for entry in sorted(folder.iterdir(), key=lambda one: (not one.is_dir(), one.name.lower())):
            if self.listed(entry):
                names.append(entry.name + ('/' if entry.is_dir() else ''))
        shown = names[:LIST_LIMIT]
        more = f'\n... and {len(names) - LIST_LIMIT} more' if len(names) > LIST_LIMIT else ''
        return f'{self.relative(folder) or "(workbench top)"}: {len(names)} items\n' + '\n'.join(shown) + more

    def workbench_expand(self, arguments, job):
        return self.set_open(arguments, True)

    def workbench_collapse(self, arguments, job):
        return self.set_open(arguments, False)

    def set_open(self, arguments, opened):
        folder = self.seen(arguments.get('path', ''), 'workbench tree')
        if not folder.is_dir():
            raise McpToolError(f'workbench tree: "{arguments.get("path", "")}" is not a folder.')
        if not self.window.set_tree_folder_open(folder, opened):
            raise McpToolError(f'workbench tree: the tree does not show "{arguments.get("path", "")}".')
        self.window.say(f'MCP: {"expanded" if opened else "collapsed"} {self.relative(folder) or "the top"} in the tree')
        return f'{"Expanded" if opened else "Collapsed"} {self.relative(folder) or "the top"} in the workbench tree.'

    def workbench_select(self, arguments, job):
        path = self.seen(arguments.get('path', ''), 'workbench_select')
        if path.is_dir():
            self.window.open_inside(path)
            self.window.say(f'MCP: selected folder {self.relative(path) or "the top"}')
            return f'Selected the folder {self.relative(path) or "(workbench top)"} in the tree; its files are shown.'
        if not path.is_file():
            raise McpToolError(f'workbench_select: "{arguments.get("path", "")}" is not a file or a folder of the workbench.')
        self.window.browse(path.parent)
        if self.window.select_in_views(path) is not None:
            return self.selected_text(path)
        job.wanted = path                                      # its folder is not listed yet: the folder's loaded signal finishes this job
        self.bridge.waiting.append(job)
        self.window.icon_model.reload(str(path.parent))
        return None

    def selected_text(self, path):
        self.window.say(f'MCP: selected {self.relative(path)}')
        return f'Selected the file {self.relative(path)} (shown in {self.relative(path.parent) or "the workbench top"}).'

    def workbench_selected(self, arguments, job):
        file = self.window.selected_file()
        folder = self.window.shown_folder()
        shown = self.relative(Path(folder)) or '(workbench top)' if folder else '(none)'
        return f'Selected file: {self.relative(Path(file)) if file else "(none)"}\nFolder shown: {shown}'

    def write_temp_file(self, arguments, job):
        """The one place the bridge writes: a file the chatbot made goes into the temp folder of the workbench under a plain name (a number is added on a clash). Nothing is overwritten."""
        try:
            written = core.write_temp_file(self.project(), arguments.get('name', ''), arguments.get('content', ''))
        except core.ZygoteError as error:
            raise McpToolError(str(error)) from error
        self.written.append(written)
        self.window.say(f'MCP: a chatbot file was written: {written}')
        return f'Written {written}. Run a tool on it with execute_command (file: "{written}"). It is removed when MCP goes off.'

    def download_file(self, arguments, job):
        """Z 2.19.126.71: the file the chatbot made in its chat is downloaded THROUGH THE CHAT PAGE of this window (the page is signed in; nothing travels through the connector) into the chat's own
        downloads folder, and a copy goes to temp. The page's finder takes the card whose title or file name is `name`. The job waits for the download's own messages (no timer)."""
        name = str(arguments.get('name', '')).strip()
        if not name:
            raise McpToolError('download_file needs the name of the file you made in the chat (as the chat shows it).')
        panel = self.window.mcp_chat_panel()
        if panel is None:
            raise McpToolError('The chat page is not open in this Zygote window: ask the person to open the Chatbot tab.')
        self.downloading.append(job)
        panel.fetch_file(name, partial(self.downloaded, job))
        return None

    def downloaded(self, job, text, failed, copy=''):
        """The chat page's answer for a download_file job (the file arrived, or why it did not). The copy made in temp is removed when MCP goes off, as every temp file of this session."""
        if copy:
            self.written.append(copy)
        if job in self.downloading:
            self.downloading.remove(job)
        if not job.abandoned:
            job.finish(text, failed)

    def clear_temp(self):
        """MCP went off (a button press): the files this session wrote are removed, and the temp folder when it is then empty. Files of other origin are never touched."""
        project = core.clean_path(self.project())
        for rel in self.written:
            try:
                (project / rel).unlink()
            except OSError:
                pass
        self.written = []
        try:
            (project / core.temp_rel(project)).rmdir()
        except OSError:
            pass

    def list_commands(self, arguments, job):
        lines = []
        for file_name, tool, problem in core.all_commands(self.project()):      # Z 2.19.126.77: the Zygote commands too, read fresh on every call
            if tool is None:
                lines.append(f'{file_name}: cannot be read ({problem})')
            elif tool['mcp']:
                takes = 'takes a file (optional)' if tool['input'] == 'file' and tool['optional'] else ('takes a file' if tool['input'] == 'file' else 'takes no file')
                lines.append(f'{tool["name"]}: {takes}{"; a file may be named" if tool["mcp_send_file"] else "; runs on the selected file only"}{"; may run on a file made with write_temp_file" if tool["mcp_chatbot_file"] else ""}{"; flags allowed: " + " ".join(tool["mcp_flags"]) if tool["mcp_flags"] else ""}')
        return '\n'.join(lines) or 'No command allows the bridge (a command file says "mcp": true to allow it).'

    def execute_command(self, arguments, job):
        project = self.project()
        try:
            tool = core.find_folder_tool(project, arguments.get('name', ''))
        except core.ZygoteError as error:
            raise McpToolError(str(error)) from error
        if not tool['mcp']:
            raise McpToolError(f'The command "{tool["name"]}" is not allowed for the bridge (its file says "mcp": false).')
        if arguments.get('file'):
            wanted = self.inside(arguments['file'], 'execute_command')
            made = core.project_relative(core.clean_path(project), wanted) or ''
            from_temp = made.startswith(core.temp_rel(project) + '/')
            if from_temp and not tool['mcp_chatbot_file']:
                raise McpToolError(f'The command "{tool["name"]}" does not take a file the chatbot made (its file says "mcp_chatbot_file": false).')
            if not from_temp and not tool['mcp_send_file']:
                raise McpToolError(f'The command "{tool["name"]}" does not take a file from the bridge (its file says "mcp_send_file": false). Select the file in the workbench instead.')
            if not wanted.is_file():
                raise McpToolError(f'execute_command: "{arguments["file"]}" is not a file of the workbench.')
            file = str(wanted)
        else:
            file = self.window.selected_file() if tool['input'] == 'file' else ''
        flags = list(arguments.get('flags') or [])
        for one in flags:
            if one not in tool['mcp_flags']:
                raise McpToolError(f'The command "{tool["name"]}" does not allow the flag "{one}". Flags it allows: {" ".join(tool["mcp_flags"]) or "none"}.')
        if flags:
            tool = dict(tool, command=tool['command'] + ' ' + ' '.join(flags))
        self.window.say(f'MCP: executing command {tool["name"]}{" on " + self.relative(Path(file)) if file else ""}')
        started = self.window.run_command_tool(tool, file)
        if not started:
            raise McpToolError(f'The command "{tool["name"]}" did not start (see the Zygote log).')
        copy = getattr(self.window, 'last_copy_sentence', '')               # Z 2.20.25.40 (Luis): the bridge says which copy it started, and its version
        return f'Executing {tool["name"]}{" on " + self.relative(Path(file)) if file else " (no file)"}: it runs in the Console tab.' + (f' {copy}' if copy else '')


TOKEN_WORDS = 'The token Zygote typed into the chat for this project, exactly as sent. It stays the same for the whole session (pressing the MCP button again gives the same one) and is used together with the project name.'
PROJECT_WORDS = 'The project name Zygote typed into the chat together with the token. The name decides which Zygote window answers.'


class WindowSide(QObject):
    """The window's side of every job (Z 2.19.126.72: shared by the owner's bridge and by a window that is attached to another window's bridge, so both run a call by the same code)."""
    job_ready = Signal(object)
    noted = Signal(str)                                        # a line for the Zygote log from another thread (queued onto the window's thread)

    def __init__(self, window, project_name=''):
        super().__init__(window)
        self.window = window
        self.started_by = {'zygote': True, 'project': project_name, 'started': datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}   # the payload of the port check (data, never the token)
        self.tools_run = BridgeTools(window, self)
        self.waiting = []                                      # jobs that wait for a folder to be listed
        self.job_ready.connect(self.execute, Qt.QueuedConnection)
        self.noted.connect(window.say, Qt.QueuedConnection)
        window.icon_model.directoryLoaded.connect(self.folder_loaded)

    def note(self, text):
        self.noted.emit(text)

    def execute(self, job):
        try:
            text = getattr(self.tools_run, job.name)(job.arguments, job)
        except McpToolError as error:
            job.finish(str(error), True)
            return
        except core.ZygoteError as error:
            self.window.say(f'MCP: {job.name} failed: {error}')
            job.finish(str(error), True)
            return
        except Exception as error:                              # the words are the point: said in the log and sent back, never swallowed
            self.window.say(f'ERROR: MCP {job.name}: {error}')
            job.finish(f'{job.name} failed inside Zygote: {error}', True)
            return
        if text is not None:
            job.finish(text)

    def folder_loaded(self, _folder):
        """A folder was listed: a job waiting to select a file in it is tried again."""
        for job in list(self.waiting):
            if job.abandoned:
                self.waiting.remove(job)
            elif self.window.select_in_views(job.wanted) is not None:
                self.waiting.remove(job)
                job.finish(self.tools_run.selected_text(job.wanted))

    def shut_down(self):
        """The bridge goes: every job still waiting is told so."""
        for job in self.waiting:
            job.finish('The Zygote bridge was turned off.', True)
        self.waiting = []
        for job in list(self.tools_run.downloading):
            job.finish('The Zygote bridge was turned off.', True)
        self.tools_run.downloading = []
        self.tools_run.clear_temp()


class ZygoteBridge(WindowSide):
    """The owner the server talks to (on the server's thread). Z 2.19.126.77: it routes a call by the project name it carries (functional/mcp_router.py)."""

    def __init__(self, window, session, project_name=''):
        super().__init__(window, project_name)
        self.session = session                                 # the one-use token and the fingerprint (mcp_session.McpSession)
        self.router = McpRouter(project_name)                  # which window answers: the one whose project name the call carries
        self.definitions = self.read_definitions()

    def payload(self):
        """The answer to a Zygote window's check of the port: who started this bridge and when. Never the token."""
        return dict(self.started_by)

    def token_for(self, project):
        """The token of a project (asked on this computer only): made once, the same every time after."""
        return self.session.token_for(project)

    @staticmethod
    def read_definitions():
        """The tools of data/mcp_tools.json, each with the `project` and `token` arguments every call needs added to its input (Z 2.19.126.62)."""
        try:
            tools = json.loads(TOOLS_FILE.read_text(encoding='utf-8'))['tools']
        except (OSError, ValueError, KeyError) as error:
            raise core.ZygoteError(f'The MCP tool list cannot be read ({TOOLS_FILE}): {error}') from error
        for one in tools:
            schema = one['inputSchema']
            schema.setdefault('properties', {})['token'] = {'type': 'string', 'description': TOKEN_WORDS}
            schema['properties']['project'] = {'type': 'string', 'description': PROJECT_WORDS}
            schema['required'] = list(schema.get('required', [])) + ['project', 'token']
        return tools

    # ---- the server's side (any thread) ---------------------------------------------------------------------------------------------
    def version(self):
        return core.installed_version()

    def tools(self):
        return self.definitions

    def call(self, name, arguments):
        if not any(one['name'] == name for one in self.definitions):
            raise McpToolError(f'Zygote has no tool "{name}". Tools: {", ".join(one["name"] for one in self.definitions)}.')
        arguments = dict(arguments or {})
        token, project = arguments.pop('token', None), arguments.pop('project', None)
        if not self.session.accept(project, token):             # nothing runs: the name and its token are the pair (Z 2.19.126.77)
            reason = self.session.why_refused(project, token)
            self.note(f'MCP: a call to {name} was REFUSED: {reason}.')
            raise McpToolError(f'Refused: {reason}. Do not guess another token. Ask the user to press the green MCP button in the Zygote window of the project: it types the project name and the current token into this chat.')
        try:
            remote = self.router.target(project)
        except RouterError as error:
            raise McpToolError(str(error)) from error
        if remote is not None:                                  # the project is held by another Zygote window: it answers from its own workbench and tools
            text, failed = self.routed(remote, name, arguments)
            if failed:
                raise McpToolError(text)
            return text
        job = Job(name, arguments)
        self.job_ready.emit(job)
        if not job.done.wait(WAIT_SECONDS):
            job.abandoned = True
            raise McpToolError(f'Busy: Zygote did not answer in {WAIT_SECONDS} seconds (a question or a program may be waiting in the window). The request was dropped.')
        if job.failed:
            raise McpToolError(job.text)
        return job.text

    def routed(self, remote, name, arguments):
        """The call goes to the attached window of the project; its words (or its refusal) come back. Returns (text, failed); call() raises a failure."""
        self.note(f'MCP: {name} routed to the window of project {remote.project} (its name was in the call).')
        try:
            text, failed = self.router.send(remote, name, arguments, WAIT_SECONDS)
        except RouterError as error:
            text, failed = str(error), True
        return text, failed

    def window_answered(self, window_id, call_id, text, failed):
        return self.router.answer(window_id, call_id, text, failed)

    def shut_down(self):
        """The bridge goes: the attached windows are let go, then every job still waiting is told so."""
        self.router.close()
        super().shut_down()
