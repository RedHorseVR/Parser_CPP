"""Z 2.19.126.98 (Luis): where the keys of a JSON text sit, so a form can mirror it: keys on one line of the text share one row of the form, keys on different lines get different rows, in the order of the text.
Reads only the text (no file, no state). A key that is not valid JSON text simply gives no rows."""
import json


def key_lines(text):
    """[(key, line number from 0)] of the TOP-LEVEL keys of the object in `text`, in the order they are written."""
    found = []
    depth, line, i, size = 0, 0, 0, len(text)
    while i < size:
        char = text[i]
        if char == '\n':
            line += 1
        elif char == '"':
            j = i + 1
            while j < size and text[j] != '"':
                j += 2 if text[j] == '\\' else 1
            word = text[i + 1:j]
            k = j + 1
            while k < size and text[k] in ' \t\r':
                k += 1
            if depth == 1 and k < size and text[k] == ':':
                try:
                    word = json.loads('"' + word + '"')
                except ValueError:
                    pass
                found.append((word, line))
            i = j
        elif char in '{[':
            depth += 1
        elif char in '}]':
            depth -= 1
        i += 1
    return found


def form_rows(text, known, long_keys, order):
    """The rows of the form: a list of rows, each a list of keys. Only `known` keys appear. Keys on one line of the text share a row, except a key in `long_keys` (a wide text box), which always has a row to itself.
    Known keys the text does not have come after, one row each, in the order of `order`."""
    rows, last = [], None
    seen = []
    for key, line in key_lines(text):
        if key not in known or key in seen:
            continue
        seen.append(key)
        if key in long_keys or line != last or (rows and rows[-1] and rows[-1][0] in long_keys):
            rows.append([key])
        else:
            rows[-1].append(key)
        last = line
    for key in order:
        if key not in seen:
            rows.append([key])
    return rows
