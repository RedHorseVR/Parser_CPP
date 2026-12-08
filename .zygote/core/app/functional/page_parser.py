"""The page parser (Z 2.19.97, first step; Z 2.19.101, second step: the page's STATE): it reads the HTML of a chat page (the page gives it as text) and answers what it can see, as a small summary.

Only the controls are read: a button (or a link or a box) is known by its label (aria-label, title, or its own words). The chat's own text is never kept, and the
links of the page are not listed (a link is often the title of a chat). What the words mean (which label says the page is signed out) is data: data\\page_words.json.
Nothing is guessed: a page the parser cannot read gives a summary with `readable` False and every answer None.
The STATE is one of 'signed_out' (a control carries a sign-in word), 'new_chat' or 'chat' (the words the page's chat box shows in itself, as its placeholder: data\\page_words.json) or None
(the page is not recognised: no guess, no light). The words are data, to grow from the pages Save page keeps."""
import re
from html.parser import HTMLParser

from functional import core

MAX_CONTROLS = 40
MAX_LABEL = 40
BOX_TAGS = ('textarea',)


class Controls(HTMLParser):
    """Collects the buttons (tag button, or role=button) with their labels, and says whether there is a box to type in."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.buttons = []                                   # [label, ...] of the page's buttons, in page order
        self.boxes = 0                                      # boxes to type in (a text area, or something editable)
        self.box_words = []                                 # Z 2.19.101: what each box says in itself (its placeholder or label), lower case; never what is typed in it
        self.open = None                                    # the button being read: [label from attributes, words inside]
        self.depth = 0
        self.links = []                                     # Z 2.19.121: the SHORT labels of links (Grok's Sign in and Sign up are links); only tested for sign-in words, never listed
        self.link = None                                    # the link being read: [label from attributes, words inside]
        self.link_depth = 0

    def handle_starttag(self, tag, attrs):
        found = dict(attrs)
        if tag in BOX_TAGS or found.get('contenteditable') == 'true' or found.get('role') == 'textbox' or (tag == 'input' and found.get('type', 'text') == 'text'):
            self.boxes += 1
            said = found.get('placeholder') or found.get('data-placeholder') or found.get('aria-placeholder') or found.get('aria-label') or ''
            if said.strip():
                self.box_words.append(re.sub(r'\s+', ' ', said.strip().lower())[:MAX_LABEL * 2])
        if self.link is not None:
            self.link_depth += 1
        elif tag == 'a':
            self.link = [found.get('aria-label') or found.get('title') or '', []]
            self.link_depth = 0
        if self.open is not None:
            self.depth += 1
        if tag == 'button' or found.get('role') == 'button':
            if self.open is None:
                self.open = [found.get('aria-label') or found.get('title') or '', []]
                self.depth = 0

    def handle_endtag(self, tag):
        if self.link is not None:
            if self.link_depth == 0:
                label = re.sub(r'\s+', ' ', (self.link[0] or ' '.join(self.link[1])).strip())
                self.link = None
                if label and len(label) <= MAX_LABEL:
                    self.links.append(label)
            else:
                self.link_depth -= 1
        if self.open is None:
            return
        if self.depth == 0:
            label = (self.open[0] or ' '.join(self.open[1])).strip()
            self.open = None
            label = re.sub(r'\s+', ' ', label)[:MAX_LABEL]
            if label:
                self.buttons.append(label)
        else:
            self.depth -= 1

    def handle_data(self, data):
        if self.open is not None and data.strip():
            self.open[1].append(data.strip())
        if self.link is not None and data.strip():
            self.link[1].append(data.strip())


def words_of(key):
    """The words of one list of data\\page_words.json (lower case). A missing or broken file is loud."""
    import json
    path = core.PAGE_WORDS_FILE
    try:
        return [str(word).lower() for word in json.loads(path.read_text(encoding='utf-8'))[key]]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise core.ZygoteError(f'The page words cannot be read ({path}, {key}): {error}') from error


def sign_in_words():
    """The words that say a page is signed out."""
    return words_of('sign_in')


def page_state(signed_out, box_words, labels=()):
    """The state of a readable page: 'signed_out', 'chat', 'new_chat', or None (not recognised: no guess). In this order (Z 2.19.121, from the captures of the four chatbots):
    1. a sign-in word on a button or link decides at once (signed-out pages of every chatbot still show a full message box);
    2. a control that exists only once a conversation has messages ('chat_controls': Copy, Retry, Message actions...) says chat;
    3. the box's own words: a box that replies says chat ('chat_box'), one that asks or greets says new chat ('new_chat_box'), a chat first (some start with "Ask" in both);
    4. a control that exists only on an empty new chat ('new_chat_controls': Use incognito, Switch to Private Chat...) says new chat.
    The address decides a chat before this is asked (chat_address_ok); these words are for the bare addresses."""
    if signed_out:
        return 'signed_out'
    names = [label.lower() for label in labels]
    if any(has_word(name, word) for name in names for word in words_of('chat_controls')):
        return 'chat'
    if any(said.startswith(word) for said in box_words for word in words_of('chat_box')):
        return 'chat'
    if any(said.startswith(word) for said in box_words for word in words_of('new_chat_box')):
        return 'new_chat'
    if any(has_word(name, word) for name in names for word in words_of('new_chat_controls')):
        return 'new_chat'
    return None


def has_word(label, word):
    return re.search(r'(^|[^a-z0-9])' + re.escape(word) + r'($|[^a-z0-9])', label.lower()) is not None


def read_page(html):
    """What the page shows: {'readable', 'signed_out', 'box', 'buttons', 'state'}. `signed_out` is True when a button carries a sign-in word. Not readable: None for each answer."""
    if not isinstance(html, str) or not html.strip():
        return {'readable': False, 'signed_out': None, 'box': None, 'buttons': [], 'state': None}
    reader = Controls()
    reader.feed(html)
    words = sign_in_words()
    signed_out = any(has_word(label, word) for label in reader.buttons + reader.links for word in words)
    return {'readable': True, 'signed_out': signed_out, 'box': reader.boxes > 0, 'buttons': reader.buttons[:MAX_CONTROLS], 'state': page_state(signed_out, reader.box_words, reader.buttons)}
