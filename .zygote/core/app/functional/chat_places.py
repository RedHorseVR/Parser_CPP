"""Z 2.19.126.48: ChatPlaces, the ONE class that knows where everything of a chat lives (DESIGN_LAYOUT.md). A chat is its fixed CODE ('Main' for the main chat, the helper's id for a helper); on disk it is ALWAYS
`chatbot_<code>` (the display name is only a label in the workbench, so a rename moves nothing), and NO place has a company level: a chat that moves to another company keeps its folders. The places of one chat:
  * app_tree/chatbots/chatbot_<code>/mailbox     the project side (blue; travels in the Zygote ZIP; never deployed; empty for now; a future chatbot tool is a sibling of mailbox)
  * .zygote/chatbots/chatbot_<code>/              what Zygote keeps about the chat (LAST_SENT.zip)
  * .zygote/user/chatbots/chatbot_<code>/         this computer's side of the chat (never in a ZIP)
  * downloads/chatbot_<code>/                     what the chat gives (handoffs, branch ZIP); disposable contents, protected folder
The company profile (.zygote/user/<company>_profile) is shared by all chats of a company and is not one of these; the company clue folders (.zygote/chatbots/<Company>_clues) are per company.
No code builds these paths by hand: it asks this class."""
import json
import os
import re
from pathlib import Path

from functional import core

PREFIX = core.CHAT_PREFIX
CHATBOTS_TREE = 'app_tree/chatbots'


def supported_companies():
    """The companies Zygote works with (data/chatbots.json: the ones that take a ZIP). Copilot, Mistral and DeepSeek are one-way and have no folders."""
    data = json.loads((Path(core.__file__).resolve().parents[1] / 'data' / 'chatbots.json').read_text(encoding='utf-8'))
    return [one['name'] for one in data['chatbots'] if one.get('zip')]


def all_companies():
    """Every chatbot Zygote knows by name (data/chatbots.json: the four that take a ZIP and the one-way ones)."""
    data = json.loads((Path(core.__file__).resolve().parents[1] / 'data' / 'chatbots.json').read_text(encoding='utf-8'))
    return [one['name'] for one in data['chatbots'] + data.get('others', [])]


def company_word(name):
    """One company, one folder word, from a chatbot's name: the same word company_key gives from its site ('claude', 'chatgpt', 'gemini', 'grok')."""
    return re.sub(r'[^a-z0-9]+', '_', str(name).lower()).strip('_') or 'chatbot'


class ChatPlaces:
    def __init__(self, project):
        self.project = Path(project)

    # ---- the names ------------------------------------------------------------------------------------------------------
    @staticmethod
    def folder_name(code):
        return PREFIX + code

    @staticmethod
    def code_of(folder_name):
        """The chat code of a `chatbot_<code>` folder name (a name without the prefix is a code already)."""
        return folder_name[len(PREFIX):] if folder_name.startswith(PREFIX) else folder_name

    @staticmethod
    def is_chat_folder_name(name):
        return name.startswith(PREFIX) and len(name) > len(PREFIX)

    # ---- the places of one chat -----------------------------------------------------------------------------------------
    def company(self, helper=None):
        return core.company_key(core.chat_address(self.project, helper))

    def mailbox(self, helper=None):
        return self.project / 'app_tree' / 'chatbots' / self.folder_name(helper or core.MAIN_CHAT_ID) / 'mailbox'

    def record(self, helper=None):
        return self.project / '.zygote' / 'chatbots' / self.folder_name(helper or core.MAIN_CHAT_ID)

    def user(self, helper=None):
        return self.project / '.zygote' / 'user' / 'chatbots' / self.folder_name(helper or core.MAIN_CHAT_ID)

    def downloads(self, helper=None):
        return core.chat_folder(self.project, helper)

    def codes(self):
        return [core.MAIN_CHAT_ID] + [one['id'] for one in core.helpers(self.project)]

    # ---- the tree ---------------------------------------------------------------------------------------------------------
    def ensure(self):
        """Make every folder of the tree that is missing (the folders are plain structure: nothing happens because one exists). Returns (made, moved) so the owner can say so in the Log:
        the company clue folders, then the places of every chat. The old places are moved first, never copied."""
        made = []
        moved = self.adopt_old()
        tree = (self.project / 'app_tree').is_dir()                  # a folder from before app_tree gets none until it is restructured (the restructure makes app_tree itself)
        for name in supported_companies():
            folder = self.project / '.zygote' / 'chatbots' / f'{name}_clues'
            if not folder.is_dir():
                folder.mkdir(parents=True, exist_ok=True)
                made.append(folder)
        unsupported = self.project / '.zygote' / 'user' / core.UNSUPPORTED_FOLDER             # Z 2.19.126.51: always there, empty until a chat that takes no ZIP is made (the profiles of those chats go in it)
        if not unsupported.is_dir():
            unsupported.mkdir(parents=True, exist_ok=True)
            made.append(unsupported)
        for code in self.codes():
            helper = None if code == core.MAIN_CHAT_ID else code
            for folder in ([self.mailbox(helper)] if tree else []) + [self.record(helper), self.user(helper), self.downloads(helper)]:
                if not folder.is_dir():
                    folder.mkdir(parents=True, exist_ok=True)
                    made.append(folder)
        return made, moved

    # ---- the end of a chat (Z 2.19.126.51) ---------------------------------------------------------------------------------
    def remove(self, code, downloads, label):
        """A chat that is deleted takes its folder out of ALL FOUR places: app_tree/chatbots (its mailbox too), .zygote/chatbots, .zygote/user/chatbots and downloads. Each goes to the project's recycle
        bin (nothing is deleted for good). `downloads`: 'delete' (it goes to the recycle bin with the others) or 'keep' (the folder leaves Zygote's structure: it is renamed <label>_<date and time>, an ordinary folder
        the person deletes by hand; the label is the chat's last friendly name, read BEFORE its record went). Main is never removed. Returns the list of what was done, in words."""
        if code == core.MAIN_CHAT_ID:
            raise core.ZygoteError('Main can never be deleted.')
        if downloads not in ('delete', 'keep'):
            raise core.ZygoteError(f'Downloads of a deleted chat are deleted or kept, not {downloads!r}.')
        done = []
        for folder in (self.mailbox(code).parent, self.record(code), self.user(code)):
            if folder.exists():
                core.trash_path(self.project, folder, leftover=True)
                done.append(f'{core.project_relative(self.project, folder)} to the recycle bin')
        folder = self.downloads(code)
        if folder.exists() and downloads == 'delete':
            core.trash_path(self.project, folder, leftover=True)
            done.append(f'{core.project_relative(self.project, folder)} to the recycle bin')
        elif folder.exists():
            kept = self.kept_name(folder.parent, label)
            os.replace(folder, folder.parent / kept)
            done.append(f'downloads kept as {kept}')
        return done

    @staticmethod
    def kept_name(parent, label):
        """<label>_<YYYYMMDD_HHMM>: the date and time are in the NAME because the folder has left Zygote's structure (an exception to dates-inside-data, written down: nothing of Zygote reads it). A name that is taken gets seconds."""
        word = core.BAD_NAME_CHARACTERS.sub('_', str(label)).strip(' .') or 'chat'
        when = core.now()
        name = f'{word}_{when:%Y%m%d_%H%M}'
        return name if not (Path(parent) / name).exists() else f'{word}_{when:%Y%m%d_%H%M%S}'

    # ---- the move of the old places ----------------------------------------------------------------------------------------
    def adopt_old(self):
        """The folders of the builds before this one move to their places: .zygote/zip/<id> to .zygote/chatbots/chatbot_<id> (47); app_tree/chatbots/<company>/chatbot_<id> up to app_tree/chatbots/chatbot_<id>;
        downloads/<company>/chatbot_<id> or downloads/<company>/<id> to downloads/chatbot_<id> (48: no company level). A plain rename (nothing is copied or lost); when the new folder already exists the old one's
        files move in, none replaced. A company folder left EMPTY is removed; one that still holds something of the person's stays. Returns [(old, new), ...]."""
        moved = []
        old_records = self.project / '.zygote' / 'zip'
        if old_records.is_dir():
            for one in sorted(old_records.iterdir()):
                if one.is_dir():
                    code = core.MAIN_CHAT_ID if one.name.lower() == core.MAIN_CHAT_ID.lower() else one.name
                    moved.append(self.move(one, self.project / '.zygote' / 'chatbots' / self.folder_name(code)))
            if not any(old_records.iterdir()):
                old_records.rmdir()
        self.adopt_unsupported_profiles(moved)
        for top, new_top in ((self.project / 'app_tree' / 'chatbots', self.project / 'app_tree' / 'chatbots'), (core.downloads_folder(self.project), core.downloads_folder(self.project))):
            self.lift_company_levels(top, new_top, moved)
        return moved

    def adopt_unsupported_profiles(self, moved):
        """Z 2.19.126.49: the profile of a one-way chatbot made before this build (.zygote/user/<company>_profile) moves into .zygote/user/unsupported/ (a plain rename: the sign-in stays)."""
        supported = {company_word(name) for name in supported_companies()}
        home = self.project / '.zygote' / 'user'
        for name in all_companies():
            word = company_word(name)
            old = home / f'{word}_profile'
            new = home / core.UNSUPPORTED_FOLDER / f'{word}_profile'
            if word not in supported and old.is_dir() and not new.exists():
                new.parent.mkdir(parents=True, exist_ok=True)
                os.replace(old, new)
                moved.append((old, new))

    def lift_company_levels(self, top, new_top, moved):
        """Every company folder (claude, chatgpt, gemini, grok...) directly under `top` gives its chat folders up one level, then goes when empty. Only folders named like a company of data/chatbots.json
        (supported or not) are looked into: any other folder is the person's and is left exactly as it is."""
        if not top.is_dir():
            return
        words = {company_word(name) for name in all_companies()}
        for company in sorted(top.iterdir()):
            if not (company.is_dir() and company.name.lower() in words):
                continue
            for one in sorted(company.iterdir()):
                code = self.code_for_folder(one.name) if one.is_dir() else None
                if code:
                    moved.append(self.move(one, new_top / self.folder_name(code)))
            if not any(company.iterdir()):
                company.rmdir()
        if top == core.downloads_folder(self.project):
            for one in sorted(top.iterdir()):           # a folder straight under downloads from an older build (code or chat name, no prefix): renamed with the prefix
                code = self.code_for_folder(one.name) if one.is_dir() and not self.is_chat_folder_name(one.name) else None
                if code:
                    moved.append(self.move(one, new_top / self.folder_name(code)))

    def code_for_folder(self, name):
        """The chat code a folder name stands for, or None when the folder is not one of a chat Zygote knows: `chatbot_<code>`, a bare code (Main, or a helper's id), or a helper's NAME (the folders
        of the first builds were named by the name, so 'Dude' is chat Dude's). Any other folder is the person's and gets no code."""
        low = self.code_of(name).lower()
        if low == core.MAIN_CHAT_ID.lower():
            return core.MAIN_CHAT_ID
        for one in core.helpers(self.project):
            if low in (one['id'].lower(), str(one.get('name', '')).lower(), core.helper_short_name(one.get('name', '')).lower()):
                return one['id']
        return None

    @classmethod
    def move(cls, old, new):
        """A plain rename when `new` is free; otherwise the old folder's contents move in, folder by folder (a file already there is never replaced), and the emptied old folder goes."""
        new.parent.mkdir(parents=True, exist_ok=True)
        if not new.exists():
            os.replace(old, new)
            return old, new
        for item in sorted(old.iterdir()):
            target = new / item.name
            if not target.exists():
                os.replace(item, target)
            elif item.is_dir() and target.is_dir():
                cls.move(item, target)
        if not any(old.iterdir()):
            old.rmdir()
        return old, new
