"""Z 2.19.126.4: the test copy of a merge. After a push request's merge the merged ZIP is unpacked into ONE folder that belongs to the helper (its chat folder, `MERGE_TEST`), the person runs it, reads its
run log and either approves it (the merged ZIP goes on to the chat) or deletes the test files. Plain Python, no Qt, no nested functions.

Rules this module keeps:
- The folder is made by the person's press (Continue at the test stage) and removed by the person's act (Delete, Approve with clean-up, Abort). Nothing removes it on a timer and nothing is
  decided because the folder exists: the saved push request (data) says where the person is.
- One test process at a time: `start` refuses while the last one still runs. The process is started only by the Run press and stopped only by a press (Stop, Delete, Approve, Abort, the bar closing).
- The run log is written to disk AS the program runs (stdout and stderr go straight into the file), so a crash cannot take it away. It holds the program's output and nothing the chat said."""
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from functional import core

TEST_FOLDER = 'MERGE_TEST'
TREE_FOLDER = 'tree'                                       # the unpacked merged project (one top folder, the project's name)
RUN_LOG = 'RUN_LOG.txt'                                   # beside the tree, so removing the tree never touches a log the person is sending


def folder(project, helper):
    return core.chat_folder(project, helper) / TEST_FOLDER


def tree_root(project, helper):
    """The unpacked project's folder (the ZIP's one top folder), or None when nothing is unpacked."""
    tree = folder(project, helper) / TREE_FOLDER
    tops = [one for one in tree.iterdir() if one.is_dir()] if tree.is_dir() else []
    return tops[0] if len(tops) == 1 else None


def log_path(project, helper):
    return folder(project, helper) / RUN_LOG


def exists(project, helper):
    return folder(project, helper).is_dir()


def unpack(project, helper, merged_zip):
    """Make the test folder from the merged ZIP: an old one is removed first (every round is a new merge). Returns the unpacked project's folder."""
    remove(project, helper)
    target = folder(project, helper) / TREE_FOLDER
    target.mkdir(parents=True)
    with zipfile.ZipFile(merged_zip) as pack:
        pack.extractall(target)
    root = tree_root(project, helper)
    if root is None:
        raise core.ZygoteError(f'The merged ZIP {Path(merged_zip).name} does not hold exactly one project folder: nothing can be run from it.')
    return root


def remove(project, helper):
    """Delete the test folder (the tree and the run log). Fails loud: a folder that cannot be removed is said, never left half-silent."""
    path = folder(project, helper)
    if path.is_dir():
        try:
            shutil.rmtree(path)
        except OSError as error:
            raise core.ZygoteError(f'The test files in {path} could not be removed ({error}).') from error


def command(root, env, title, color, version, extra=()):
    """The words that start the merged Zygote (bare: its own window, no project opened, so no update question and no second window of the real project). Z 2.19.126.7: it borrows the environment of the
    Zygote that starts it (the unpacked copy has none: the env folder is never zipped), and takes its helper's title, color and version for this run only. Z 2.19.126.8: `extra` are the launch parameters of the run bar's box, passed exactly as typed or dropped; with none, the merged copy opens its own project (the review project), so it never asks for one."""
    main = Path(root) / 'app' / 'main.py'
    if not main.is_file():
        raise core.ZygoteError(f'The merged copy has no app/main.py ({main}): it cannot be run.')
    if not Path(env).is_dir():
        raise core.ZygoteError(f'The environment to borrow is not there ({env}): the merged copy cannot be started.')
    words = list(extra) if extra else [core.PROJECT_SWITCH, str(root)]
    return [sys.executable, str(main), core.USE_ENV_SWITCH, str(env), core.TITLE_SWITCH, title, core.COLOR_SWITCH, color, core.VERSION_SWITCH, version] + words


class TestRun:
    """The one test process. start() is the Run press, stop() the Stop press (and Delete, Approve, Abort and the bar closing). It never restarts anything by itself."""

    def __init__(self):
        self.process = None
        self.log_file = None

    def running(self):
        return self.process is not None and self.process.poll() is None

    def start(self, project, helper, env, title, color, version, extra=()):
        if self.running():
            raise core.ZygoteError('The merged build is already running: stop it first.')
        root = tree_root(project, helper)
        if root is None:
            raise core.ZygoteError('There is no merged copy to run: press Continue on the push request to unpack it.')
        words = command(root, env, title, color, version, extra)
        self.close_log()
        self.log_file = open(log_path(project, helper), 'w', encoding='utf-8')
        self.log_file.write(f'Run of the merged build: {" ".join(words)}\n')
        self.log_file.flush()
        self.process = subprocess.Popen(words, cwd=str(root), stdout=self.log_file, stderr=subprocess.STDOUT)
        return words

    def exit_code(self):
        """None while it runs or never ran, else the code it ended with."""
        return None if self.process is None else self.process.poll()

    def stop(self):
        """Stop the process if it runs (a press). Returns True when one was stopped."""
        stopped = self.running()
        if stopped:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.close_log()
        return stopped

    def close_log(self):
        if self.log_file is not None:
            self.log_file.close()
            self.log_file = None
