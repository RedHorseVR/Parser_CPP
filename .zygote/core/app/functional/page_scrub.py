"""Z 2.19.107: Send page. The page is read in the browser (the script in chatbot_panel.py walks the RENDERED page: only what the person sees, no scripts, styles or embedded data, attributes from a short
keep-list only); this module makes the last pass in Python: secrets in the text are removed (patterns in data/send_page.json), only the last N lines are kept, and a header line says what it is and when it was taken
(the date lives INSIDE the file). The raw page is never written anywhere."""
import json
import re
from datetime import datetime
from pathlib import Path

SETTINGS_FILE = Path(__file__).resolve().parent.parent / 'data' / 'send_page.json'


class PageScrubError(Exception):
    """The settings file cannot be read."""


def settings():
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
        for name in ('last_lines', 'line_chars', 'attribute_chars', 'skip_tags', 'keep_attributes', 'keep_word', 'secret_patterns', 'secret_word'):
            data[name]
        return data
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise PageScrubError(f'The Send page settings cannot be read ({SETTINGS_FILE}): {error}') from error


def remove_secrets(text, data):
    for pattern in data['secret_patterns']:
        text = re.sub(pattern, data['secret_word'], text)
    return text


def scrub(lines, chatbot, now=None, last=None):
    """The scrubbed text: a header, then the last N of the lines the page script gave (secrets removed). Returns (text, kept, total)."""
    data = settings()
    when = (now or datetime.now()).astimezone().isoformat(timespec='seconds')
    total = len(lines)
    kept = [remove_secrets(str(line), data) for line in lines[-(last or data['last_lines']):]]
    header = f'<!-- Zygote scrubbed page. chatbot: {chatbot}. captured: {when}. kept the last {len(kept)} of {total} lines of what the page showed. -->'
    return '\n'.join([header] + kept) + '\n', len(kept), total


def capture_name(now=None):
    """A name that carries its date and is never used twice (a new capture is a new file)."""
    return 'page_' + (now or datetime.now()).strftime('%Y%m%d-%H%M%S') + '.html'
