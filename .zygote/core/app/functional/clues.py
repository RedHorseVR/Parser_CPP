"""Chatbot clues (Z 2.19.97, first step): when a button that works on a chat page succeeds, it writes down what it did, for that chatbot, so the next iteration of the page
parser can learn from it. ONE WAY: the buttons write here, nothing reads these files yet.

Layout, under the project's .zygote folder: chatbots\\<Chatbot>_clues\\<action>_clue.json (for example chatbots\\Claude_clues\\send_zip_clue.json). The folder is per
chatbot, never per window: a Claude primary and a Claude helper write the same file. A clue holds control names and steps only (the page's own button labels, the words Zygote
types for Pause and Play): never the chat's text, never an address of the person, never an e-mail. The date is inside the data."""
import datetime
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from functional import core

CLUES_FOLDER = 'chatbots'                          # Z 2.19.126.42: .zygote/chatbots/<Chatbot>_clues (was .zygote/chatbot_clues)


def chatbot_folder_name(url):
    """'Claude_clues', 'ChatGPT_clues': the chatbot's name (data\\chatbots.json), or its site when it is not in that list, made safe as a folder name."""
    name = core.chatbot_name(url) if urlparse(url).netloc else 'unknown'
    return re.sub(r'[^A-Za-z0-9]+', '_', name).strip('_') + '_clues'


def clue_path(project, url, action):
    return Path(project) / '.zygote' / CLUES_FOLDER / chatbot_folder_name(url) / f'{action}_clue.json'


def write_clue(project, url, action, steps, buttons=None):
    """Write (replace) the clue of this action for this chatbot. `steps` = what was done, in order (short phrases); `buttons` = the page's button labels seen at the time (optional).
    One writer: the clue is rewritten whole each time, so two windows never mix lines. Returns the path."""
    path = clue_path(project, url, action)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {'action': action, 'chatbot': core.chatbot_name(url), 'site': urlparse(url).netloc, 'written': datetime.datetime.now().isoformat(timespec='seconds'),
            'steps': list(steps), 'buttons': list(buttons or [])}
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    return path
