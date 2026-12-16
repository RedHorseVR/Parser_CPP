"""The Chatbot panel (Z 2.19.55): the project's chat page in a web view, inside the Chatbot tab of the bottom area of Zygote. It lives only there.
(Up to Z 2.19.54 the chat had a window of its own; that code is parked in app\\parked\\chatbot_window\\ and nothing in Zygote uses it.)

A thin bar above the page (nothing is laid over the page), the most used button on the left: Get ZIP, Build ZIP, Send ZIP, Paste email, and (until it moves to the
settings) the Auto install tick. Zygote hands the Make ZIP file to the page's own upload box (the page asks for a file, Zygote answers with the path: no mouse drop).
A download is caught through the web view's own messages (never by watching a folder); Get ZIP (or the ticked box) uses the SAME path as a dropped ZIP.
Every message between the page and Zygote is said out loud (`heard`: a toast and a Log line) so the person can see what the page says and what Zygote hears.
The bar shows no text of its own. The labels and the tips of the buttons are all in the constants below (one place to tune them).

Processes (approved 2026-11-26): one panel per project window; the web engine starts its own helper processes (about three) only when the Chatbot button is pressed;
closing the tab ends them. There is no idle shutdown (Luis's flagged exception: this is a panel he works in, not a server; it closes with Zygote)."""
import base64
import functools
import json
import os
from urllib.parse import urlparse
import mimetypes
from pathlib import Path

import shiboken6
import bootstrap
from PySide6.QtCore import QSize, QEvent, QObject, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QFontMetrics, QKeyEvent
from PySide6.QtWidgets import QComboBox, QMenu, QWidgetAction, QStackedLayout, QApplication, QCheckBox, QHBoxLayout, QInputDialog, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage, QWebEngineProfile, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView

from ui_ux import busy_create
from ui_ux.dialogs import AutoSendDialog
from functional import core
from ui_ux.chatbot_setup import ChatbotSetup
from ui_ux.callout import LitHint
from ui_ux.chat_buttons import ChatButtons
from ui_ux.red_x import open_dot_icon, red_x_icon
from functional import clues, languages, merge_test, page_parser, page_scrub, rebase
from ui_ux.card_finder import CardFinder
from ui_ux.run_bar import RunBar
from ui_ux.show_url import ShowUrlPanel
from ui_ux.word_hold import WordHold
from ui_ux.resolver_dialog import ResolverDialog
from ui_ux.merge_view import MergeView
from ui_ux.card_overlay import CardOverlay
from ui_ux.loading_eye import LoadingEye
from ui_ux.project_watcher import ProjectWatcher
from functional.mute import HOLD, make_muter
from ui_ux.shell_tabs import TabColored
from ui_ux.tool_row import PausePicture, ToolRow

ICON_MARGIN = 4                                         # the free space between a picture and the edge of its button (pixels)
ICON_RATIO = 27 / 24                                    # the pictures are 27 wide and 24 high: the extra width is the gap before the word
UPDATE_PICTURE = 'get_zip.svg'      # Z 2.19.83: Update core shows the same Z with the down arrow as Pull ZIP (both bring something down)
BAR_PICTURES = ('get_zip.svg', 'build_mode.svg', 'send_zip.svg')      # the pictures of the three building buttons, in bar order
UPDATE_CORE_LABEL = 'Update core'
UPDATE_CORE_TIP = ('This project\'s Zygote core is behind the installed Zygote. You do not have to update it now, but do it soon, to have the latest Zygote. The same as Project > Update project\'s core. Nothing is sent to your chatbot.')
CHATBOT_LIST_TIP = 'The chatbots of this project. Pick one to switch to it: the chat address the project saved for it opens. Add or select a chatbot… opens the picker.'
ADD_CHATBOT = 'Add or select a chatbot…'
STAR_MARK = '\u2605 '                                       # Z 2.20.25.17: the star of a chatbot the project already has (the picker's)
NEW_CHAT_ROLE = Qt.UserRole + 1                          # Z 2.20.25.17: set on a drop-list line that is a plain new chat of a chatbot (not one the project has)
GO_TO_PRIMARY = 'Go to primary chatbot'
SEND_LOG_NAMES = ('zygote.log.txt', 'project.log.txt')       # the two temporary files Send log makes (Z 2.19.90)
HANDOFF_LABEL = 'Transmit HANDOFF'
ASK_HANDOFF_LABEL = 'Get HANDOFF'                     # Z 2.19.102: the always-there Handoff button while nothing is offered (grey)
ASK_HANDOFF_TIP = 'Asks the chat for a HANDOFF file.'
TRANSMIT_LABEL = 'Transmit HANDOFF'
MAIN_SEND_LABEL = 'Send HANDOFF'                  # Z 2.19.105: the lit button on the MAIN bar (Transmit = a helper sending to Main)
BUILD_TEAL = '#8fd6cc'                                          # Z 2.19.103: Build ZIP stands apart (the yellow states on both sides show against it); the person decides the shade
HELPERS_LABEL = 'Helpers'
HELPERS_TIP = 'Your helper chats: pick one to open its tab, or make a new one (it only sets the tab up, you stay here).'
NEW_HELPER_LABEL = 'New helper'
HELPER_HANDOFF_LABEL = 'Transmit HANDOFF'                           # Z 2.19.92: on a helper the Handoff button takes the place of Pull ZIP
BUILD_HANDOFF_LABEL = 'Build handoff'
BUILD_HANDOFF_TEXT = ('Please write a handoff for the main chat of this project: ONE file whose name starts with the capital letters HANDOFF, '
                      'with the decisions made, the open items and where this chat stopped, so the main chat can continue from it.')
BUILD_HANDOFF_TIP = 'Types a request into this helper chat to write its handoff (a file whose name starts with HANDOFF) for the MAIN chat, and presses Enter.'
SEND_HANDOFF_LABEL = 'Send handoff'
SEND_HANDOFF_TIP = 'Gives the handoff you took from this helper chat to the MAIN chat of the project (attached to it, with a short line). The helper handoff always goes to the main chat.'
HELPER_HANDOFF_TIP = 'Get handoff: yellow when this helper chat has made a handoff (a file whose name starts with HANDOFF): press to download it. Send handoff then gives it to the main chat.'
HELPER_UPDATE_LABEL = 'Update helper'
HELPER_UPDATE_TIP = 'Shown only when this helper chat is behind the project. A press sends the changes to THIS helper only (the main chat is not touched).'
NO_HELPER_HANDOFF = 'No handoff waiting in this chat'
PAUSE_LABEL = 'Pause'
PLAY_LABEL = 'Play'
PAUSE_WORD = 'pause'                                             # what Pause types into the page's box (the chat's voice conversation stops on it)
PAUSE_TIP = 'Pause: types "pause" into the chat and presses Enter, so the voice conversation stops talking. It also ATTEMPTS to mute the PC microphone and the PC sound, so other audio may go quiet too; Play brings them back, and you may have to unmute by hand.'      # Z 2.20.25.29 (Luis)
PLAY_TIP = 'Play: types the greeting into the chat and presses Enter, so the conversation starts again.'
DOCK_TIP = 'Dock window'
MIC_MUTER = make_muter(device='microphone')                    # Z 2.19.101: Pause also mutes the microphone (the same Windows library, the other device; nothing elsewhere)
MUTER = make_muter()                                             # Z 2.19.95: one for the computer (the sound is shared by every chat), chosen by the operating system
HELPER_NAME_TIP = 'The name of this helper chat. Click its tab name once to rename it.'
PICK_FIRST_TIP = 'Pick a chatbot first: press Connect in the panel.'
HELPER_BUBBLE = ("Here's your helper. This is a new chat and not the main conversation: it knows nothing yet. Click its name to rename it. "
                 "Right-click the chat to choose a different chatbot.")
HANDOFF_TIP = ('A handoff is a file your chatbot made for ANOTHER Zygote project (its name starts with HANDOFF). Yellow: your chatbot has one; press to download it and see it in the workbench. '
               'Gray: you took one and it still waits; press to see it again. It stays gray until you drag the handoff out of the workbench window (dragging it off the window clears it too). '
               'Right-click the file and pick Clear handoff to clear it without giving it.')
GET_LEAD = 'NEW CHATBOT UPDATES READY'                                         # Z 2.19.95: the first line of the yellow Pull ZIP bubble
HANDOFF_TITLE = 'HANDOFF'                                    # Z 2.19.107: every handoff bubble starts with this word on a line of its own
HANDOFF_FILE_BUBBLE = HANDOFF_TITLE + '\n{envelope}\nDrag this handoff to another Zygote project to deliver it, or right-click and choose Cancel handoff.'      # the file's bubble: no file name (the file is right there)
HANDOFF_FROM = 'From {origin} for {target}'
HANDOFF_FROM_UNSTAMPED = 'From {main} for another project'
HANDOFF_BUTTON_BUBBLE = HANDOFF_TITLE + '\n{origin} wants to send something to {target}'      # the button's bubble: nothing else
HANDOFF_NONE = 'No handoff from your chatbot yet. A handoff is a file whose name starts with HANDOFF.'
PULL_REQUEST_LABEL = 'Pull request'                 # Z 2.19.126.30: the pull button reads this while it is yellow (the newest ZIP card is newer): the chatbot is asking for a pull
FIRST_PAINT = '#1e1e1e'                            # Z 2.19.126.79: what the page shows before its own page paints
GET_ZIP_LABEL = 'Pull ZIP'                           # the labels of the buttons: changed here, in this one place
MAIN_NAME = 'Main'                                  # Z 2.19.114: what the main chat's bar says
SEND_ZIP_LABEL = 'Push ZIP'
PUSH_REQUEST_LABEL = 'Push request'                 # Z 2.19.114: a helper's Push ZIP reads this while the branch is behind Main
BUILD_MODE_LABEL = 'Build ZIP'
BUILD_BUBBLE = 'Build ZIP tells the chat to begin or continue building. It closes any open voice chat. If it appears stuck, you may press it again.'      # Z 2.20.25.29 (Luis)
GET_ZIP_TIP = "When your chatbot has made a new ZIP: install it into this project. Project > Revert project undoes it."
# Z 2.19.84: the bubbles of the yellow buttons (hover only); the Send ZIP bubble is built by core.send_callout (Z 2.19.85)
GET_CALLOUT = 'CHATBOT HAS {version} UPDATE READY' + '\n' + 'This downloads the newest ZIP from your chatbot, {version}, and installs it into your project, with the changes you asked the chatbot to make.'      # Z 2.19.90: names the ZIP
UPDATE_CALLOUT = "This updates Zygote's core in your project from {old} to {new}. Nothing is sent to the chatbot."
SEND_ZIP_TIP = ("Give your chatbot your latest changes, so it works from what you have now. A fresh ZIP is made first when the project changed since the last one. "
                "This button turns yellow when your project and your chatbot are out of sync.")      # Z 2.19.95: says what the light means
SEND_LIT_NOTHING = ''                                     # the hover has no extra line while the chat is in step
AUTO_INSTALL_TIP = 'On: a new Zygote ZIP from your chatbot is installed as soon as it is downloaded. Off: it waits for Pull ZIP.'
GET_NO_CARD = 'No ZIP found on this page. Are you signed in? You only get a ZIP back after you send one.'
NO_BOX_HINT = ''                                             # (Z 2.19.97: the cause is said by itself, see typing_failed)
BUILD_MODE_TEXT = 'build zip in text mode'                       # what the button types into the page's box
BUILD_MODE_TIP = f'Your chatbot may be waiting for this before it builds anything. Press it when you want your chatbot to start building: it stops the voice conversation (when the page has a stop control), types "{BUILD_MODE_TEXT}" into the page\'s box and presses Enter. To stay in voice mode instead, just say "build zip" aloud.'
BUILD_MODE_STOP_NOT_FOUND = 'Could not find stop button'
# The page scripts. FINDER is one function that finds a control of the chat page by the clues of data\chat_clues.json (the same code for the download button, the stop
# control and the message box). It answers a dict: {found, label, score, sure, ambiguous, pressed}. The clues and the numbers are data, never in this code.
# closed_only (Z 2.19.115, the sidebar): the control is pressed only when the page itself says it is closed (aria-expanded="false"); an open one, or one that says nothing, is never pressed.
FINDER = r'''function (cfg) {
  function visible(el) {
    var r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) { return false; }
    var s = getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none';
  }
  function boxes() {
    var list = document.querySelectorAll('[contenteditable="true"], textarea, input[type="text"]'), best = null;
    for (var i = 0; i < list.length; i++) {
      if (visible(list[i]) && (!best || list[i].getBoundingClientRect().bottom > best.getBoundingClientRect().bottom)) { best = list[i]; }
    }
    return best;
  }
  var box = boxes();
  if (cfg.kind === 'box') {
    if (!box) { return {found: false}; }
    box.focus();
    var range = document.createRange();
    range.selectNodeContents(box);
    range.collapse(false);
    var picked = window.getSelection();
    if (picked) { picked.removeAllRanges(); picked.addRange(range); }
    return {found: true, label: 'message box', score: 1, sure: true, ambiguous: false, pressed: false};
  }
  var spec = cfg.spec, boxRect = box ? box.getBoundingClientRect() : null, scored = [];
  var controls = document.querySelectorAll('button, [role="button"], a[href], a[download]');
  for (var i = 0; i < controls.length; i++) {
    var el = controls[i];
    if (!visible(el)) { continue; }
    var own = (el.getAttribute('aria-label') || el.getAttribute('title') || el.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
    var all = [el.getAttribute('aria-label'), el.getAttribute('title'), el.textContent, el.getAttribute('download'), el.getAttribute('href')].join(' ').replace(/\s+/g, ' ').toLowerCase().slice(0, 200);
    var score = 0;
    for (var k = 0; k < spec.clues.length; k++) {
      var word = spec.clues[k].text.toLowerCase();
      var whole = new RegExp('(^|[^a-z0-9])' + word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '($|[^a-z0-9])');
      if (whole.test(all)) { score += spec.clues[k].weight; }
      if (own === word) { score += spec.exact; }
    }
    if (score > 0 && boxRect) {
      var r = el.getBoundingClientRect();
      if (Math.abs((r.top + r.bottom) / 2 - (boxRect.top + boxRect.bottom) / 2) < boxRect.height / 2 + 40) { score += spec.near_box; }
    }
    score = Math.round(Math.min(score, 1) * 1000) / 1000;                       // no 0.8999999 from adding decimals
    if (score >= spec.min) { scored.push({el: el, score: score, label: own.slice(0, 60), named: !!cfg.guard_word && new RegExp('(^|[^a-z0-9])' + cfg.guard_word + '($|[^a-z0-9])').test(own)}); }
  }
  if (cfg.guard) {                                                              // a control counts only when it sits in a box (up to 8 levels up, a small one) that carries the card's own words: name and version together
    var rule = new RegExp(cfg.guard.source, 'i'), near = [];
    for (var g = 0; g < scored.length; g++) {
      var box = scored[g].el;
      var label = [box.getAttribute('aria-label'), box.getAttribute('title'), box.textContent].join(' ').replace(/[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad\ue000-\uf8ff]/g, '').replace(/\s+/g, ' '), labelNumbers = label.match(/\d+(?:\.\d+)+/g) || [], labelOther = false;      // Z 2.19.123.4: a control that carries the card's own name and version in ITS label ("Download <file name>") is that card's control wherever the page draws it (Grok draws it outside the card's box)
      for (var w = 0; w < labelNumbers.length; w++) { if (labelNumbers[w] !== cfg.guard.version) { labelOther = true; } }
      if (!labelOther && rule.test(label)) { near.push(scored[g]); continue; }
      for (var up = 0; box && up < 8; up++) {
        var words = (box.textContent || '').replace(/[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad\ue000-\uf8ff]/g, '').replace(/\s+/g, ' '), numbers = words.match(/\d+(?:\.\d+)+/g) || [], other = false;
        for (var v = 0; v < numbers.length; v++) { if (numbers[v] !== cfg.guard.version) { other = true; } }
        if (words.length > 200 || other) { break; }                            // too big, or it holds another version too: that box is more than this one card
        if (rule.test(words)) { near.push(scored[g]); break; }
        box = box.parentElement;
      }
    }
    scored = near;
  }
  if (!scored.length) { return {found: false, count: 0}; }
  function rendered(el) {                                                       // drawn on the page (not in a closed side panel pushed out of the window): the scroll position does not matter
    var r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.right + window.scrollX > 0 && r.left + window.scrollX < (window.innerWidth || 800);       // by the place on the page, not the scroll position (a page with no window size yet counts as 800 wide)
  }
  var pick = scored[scored.length - 1], ambiguous = false, marked = [pick], hiddenCount = 0;
  if (cfg.kind === 'download') {
    var drawn = [];
    for (var n = 0; n < scored.length; n++) { if (rendered(scored[n].el)) { drawn.push(scored[n]); } }
    hiddenCount = scored.length - drawn.length;
    if (drawn.length) {
      marked = drawn;
      pick = drawn[0];
      for (var q = 1; q < drawn.length; q++) { if (drawn[q].el.getBoundingClientRect().top > pick.el.getBoundingClientRect().top) { pick = drawn[q]; } }          // the lowest of them: the newest
    }
  } else {
    pick = scored[0];
    for (var j = 1; j < scored.length; j++) { if (scored[j].score > pick.score) { pick = scored[j]; } }
    for (var m = 0; m < scored.length; m++) { if (scored[m] !== pick && Math.abs(scored[m].score - pick.score) < 0.001) { ambiguous = true; } }
    marked = [pick];
  }
  var sure = (pick.score >= cfg.press_at || (!!cfg.guard && pick.named)) && !ambiguous && rendered(pick.el) && (!cfg.closed_only || pick.el.getAttribute('aria-expanded') === 'false'), pressed = false;       // a control labelled with the guard word (download) inside the box of the card's own name and version needs no score
  if ((cfg.act === 'press' || cfg.act === 'press_only') && sure) { pick.el.click(); pressed = true; }
  else if (cfg.act === 'highlight' || cfg.act === 'press') {
    var before = [];
    for (var h = 0; h < marked.length; h++) {                                  // every match is outlined; the picked one is also scrolled into the middle
      before.push(marked[h].el.style.outline);
      marked[h].el.style.outline = '4px solid #ff9800';
      marked[h].el.style.outlineOffset = '2px';
    }
    document.addEventListener('mousedown', function () { for (var u = 0; u < marked.length; u++) { marked[u].el.style.outline = before[u]; } }, {once: true, capture: true});
    pick.el.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});          // into the middle of the viewport, at once, across every scrolling parent
  }
  var rect = pick.el.getBoundingClientRect();
  var shown = rect.width > 0 && rect.height > 0 && rect.bottom > 0 && rect.right > 0 && rect.top < (window.innerHeight || 600) && rect.left < (window.innerWidth || 800);
  return {found: true, label: pick.label, score: Math.round(pick.score * 100) / 100, sure: sure, ambiguous: ambiguous, pressed: pressed, count: scored.length, shown: shown, marked: marked.length, hidden: hiddenCount};
}'''

# Z 2.20.25.39 (Luis: ONE finder): the handoff reader below is the SECOND part of the ONE page script (CARDS_SCRIPT). It is a function the card script calls with its own finder and download clues; it has no observer and no
# injection of its own. Both kinds of file card, and the command words of data/zygote_commands.json, are read by the one script on every page event.
HANDOFF_SCRIPT = r'''(function (find, download) {
  var told = '?';
  var named = /^HANDOFF(?:$|[\s_\-.])/;                                          // the card shows a TITLE ("HANDOFF Zygote core update", no extension); the side panel shows the file name: both start with HANDOFF
  function holdsFile(root) {                                                    // Z 2.19.105: only a FILE card counts, never the chatbot's talk: the box says 'Document' or holds a download control
    return (root.textContent || '').indexOf('Document') >= 0 || !!root.querySelector('[download], [aria-label*="ownload" i], [title*="ownload" i]');
  }
  function isHandoff(text) { return named.test(text) && !/\.zip$/i.test(text); }
  function plain(text) { return String(text).toLowerCase().replace(/\.[a-z0-9]+$/, '').replace(/[\s_\-.]+/g, ' ').trim(); }      // Z 2.19.126.71: a card shows a title or a file name: both are the same words without the extension, underscores and dashes
  function isNamed(wanted) { var want = plain(wanted); return function (text) { return plain(text) === want; }; }
  function cards(match) {                                                       // every text that is a file name the question accepts (default: a handoff), with the box of its card (the nearest box above it that holds a control)
    match = match || isHandoff;
    var found = [], walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null), node;
    while ((node = walker.nextNode())) {
      var text = (node.nodeValue || '').trim();
      if (text.length > 120 || !match(text)) { continue; }
      var root = node.parentElement;
      for (var up = 0; root && up < 8 && !root.querySelector('a, button, [role="button"]'); up++) { root = root.parentElement; }
      if (root && (root.textContent || '').length <= 200 && holdsFile(root)) { found.push({root: root, name: text}); }
    }
    return found;
  }
  function newest(match) {                                                      // the lowest card on the page is the newest
    var all = cards(match), best = null;
    for (var i = 0; i < all.length; i++) {
      if (!best || all[i].root.getBoundingClientRect().top + window.scrollY >= best.root.getBoundingClientRect().top + window.scrollY) { best = all[i]; }
    }
    return best;
  }
  var outlined = null;
  function outline(card) {                                                      // the handoff card wears a yellow outline while it is the one on offer
    if (outlined && outlined !== (card && card.root)) { outlined.style.outline = ''; }
    outlined = card ? card.root : null;
    if (outlined) { outlined.style.outline = '3px solid #e0b000'; }
  }
  function scan() {
    var card = newest(), now = card ? card.name : null;
    if (card) { outline(card); }
    if (now !== told) {                                                         // Z 2.19.106: the light follows the show: a new card is scrolled into view (and outlined) before Zygote tells the button
      told = now;
      if (card) { card.root.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'}); }
      console.log('ZYGOTE_HANDOFF:' + JSON.stringify({name: now}));
    }
  }
  function hover(root) {
    ['pointerover', 'pointerenter', 'mouseover', 'mouseenter', 'mousemove'].forEach(function (kind) { root.dispatchEvent(new MouseEvent(kind, {bubbles: true, view: window})); });
  }
  function pressIt(card) {
    var safe = card.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), number = (card.name.match(/\d+(?:\.\d+)+/) || [''])[0];
    return find({kind: 'download', act: 'press', spec: download.spec, press_at: download.press_at, guard_word: download.guard_word, guard: {source: safe, version: number}});
  }
  function reach(card) {                                                        // the controls in the boxes above the title (the card's own box and up to five more, each small): the one labelled download, else the first icon-only one (the arrow)
    var probe = [], named = null, icon = null, seen = [], box = card.root;
    function label(el) { return (el.getAttribute('aria-label') || el.getAttribute('title') || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 40); }
    for (var up = 0; box && up < 6; up++, box = box.parentElement) {
      if ((box.textContent || '').length > 300) { break; }
      var list = box.querySelectorAll('button, [role="button"], a, [tabindex]');
      for (var i = 0; i < list.length; i++) {
        var el = list[i], r = el.getBoundingClientRect();
        if (seen.indexOf(el) >= 0 || r.width < 2 || r.height < 2) { continue; }
        seen.push(el);
        var own = (el.textContent || '').replace(/\s+/g, ' ').trim(), holdsTitle = own.indexOf(card.name) >= 0;
        probe.push({level: up, tag: el.tagName.toLowerCase(), role: el.getAttribute('role') || '', aria: el.getAttribute('aria-label') || '', title: el.getAttribute('title') || '', text: own.slice(0, 30), left: Math.round(r.left), top: Math.round(r.top), w: Math.round(r.width)});
        if (holdsTitle) { continue; }                                           // the card's own button (it opens the preview) is not the download
        if (!named && /download/i.test([el.getAttribute('aria-label'), el.getAttribute('title'), own, el.getAttribute('download')].join(' '))) { named = el; }
        if (own === '' && (!icon || r.left < icon.getBoundingClientRect().left)) { icon = el; }
      }
    }
    return {probe: probe, named: named, icon: icon, label: label};
  }
  var menuWatch = null;
  function snap(el) { return el ? (el.outerHTML || '').replace(/\s+/g, ' ').slice(0, 900) : ''; }
  function titleElement(card) {                                                 // the smallest element whose own text is the card's name
    var walker = document.createTreeWalker(card.root, NodeFilter.SHOW_TEXT, null), node;
    while ((node = walker.nextNode())) { if ((node.nodeValue || '').trim() === card.name) { return node.parentElement; } }
    return card.root;
  }
  function menuDownload() {                                                     // the open menu's item that says Download
    var items = document.querySelectorAll('[role="menuitem"], [role="menu"] button, [role="menu"] a, [data-radix-menu-content] *');
    for (var i = 0; i < items.length; i++) {
      var text = (items[i].textContent || '').replace(/\s+/g, ' ').trim();
      if (text.length < 40 && /^download/i.test(text)) { return items[i]; }
    }
    return null;
  }
  function menuTexts() {
    var items = document.querySelectorAll('[role="menuitem"]'), out = [];
    for (var i = 0; i < items.length && i < 12; i++) { out.push((items[i].textContent || '').replace(/\s+/g, ' ').trim().slice(0, 30)); }
    return out;
  }
  function rightClick(card, chain) {                                            // no timer: a watcher waits for the menu to be drawn, presses Download, and tells the console
    var target = titleElement(card), r = target.getBoundingClientRect(), before = snap(card.root);
    if (menuWatch) { menuWatch.disconnect(); }
    menuWatch = new MutationObserver(function () {
      var item = menuDownload();
      if (!item) { return; }
      menuWatch.disconnect(); menuWatch = null;
      var shown = menuTexts();
      item.click();
      console.log('ZYGOTE_HANDOFFMENU:' + JSON.stringify({name: card.name, pressed: true, items: shown, before: before, after: snap(card.root)}));
    });
    menuWatch.observe(document.body, {childList: true, subtree: true});
    target.dispatchEvent(new MouseEvent('contextmenu', {bubbles: true, cancelable: true, view: window, button: 2, buttons: 2, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2}));
    var early = menuDownload();                                                 // a menu that was drawn at once
    if (early) { menuWatch.disconnect(); menuWatch = null; var shownNow = menuTexts(); early.click(); console.log('ZYGOTE_HANDOFFMENU:' + JSON.stringify({name: card.name, pressed: true, items: shownNow, before: before, after: snap(card.root)})); }
    return {found: true, name: card.name, pressed: false, rightclick: true, seen: false, how: 'menu', probe: chain.probe, before: before};
  }
  window.__zygoteHandoff = {
    scan: scan,                                                                 // Z 2.20.25.39 (Luis): the ONE finder runs this on every page event (no observer of its own any more)
    cards: cards,                                                               // and reads the handoff cards for the command HANDOFF
    go: function () { return take(newest()); },                                 // Zygote decided: the newest handoff is taken
    fetch: function (wanted) { return take(newest(isNamed(wanted)), true); },         // Z 2.19.126.71: the MCP download command: the card of the file the chatbot named is taken the same way
    look: function () {                                                         // a fresh scan at press time: the page is read NOW, not from what an earlier scan told
      scan();
      var card = newest();
      return {name: card ? card.name : null};
    }
  };
  function take(card, local) {                                                  // scroll to the card and press its download (hover first when it is drawn only on mouse-over); `local`: the download control INSIDE this card's own boxes first (a named file must never press another card's download)
    if (!card) { return {found: false}; }
    card.root.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});
    if (local) {
      var near = reach(card);
      if (near.named) { near.named.click(); return {found: true, name: card.name, pressed: true, label: near.label(near.named), seen: true, how: 'card'}; }
    }
    var done = pressIt(card);
    if (!done.pressed) { hover(card.root); done = pressIt(card); }
    if (done.pressed) { return {found: true, name: card.name, pressed: true, label: done.label || '', seen: true, how: 'finder'}; }
    var chain = reach(card);                                                  // Z 2.19.92: the finder did not see it; look in every box above the title
    if (chain.named) { chain.named.click(); return {found: true, name: card.name, pressed: true, label: chain.label(chain.named), seen: true, how: 'label', probe: chain.probe}; }
    return rightClick(card, chain);                                           // Z 2.19.94: no control at all: ask the card's own right-click menu for its Download (no guessing at icons)
  }
  return window.__zygoteHandoff;
})'''

# The ZIP cards of the chat (no timer: the page's own change events). A card is the box that shows a file name and "ZIP". The page only READS: the box is known by the project's own
# name and a version number together (the name is the letters before the numbers of the project's own version, space, underscore, dash or line break between: never a fixed list),
# so a "Download app" control never matches. Every card gets a plain outline. The newest card (the highest version) is told to Zygote (ZYGOTE_ZIP:{"version": digits or null}); ZYGOTE decides
# whether it is newer than the project (ONE compare, in Python: core.version_key) and says (want) how it is outlined: 'yellow' = newer, waiting; 'green' = being taken; 'none' = plain.
# The download button inside the card may be drawn only while the mouse is over it: "go" asks the page to show it (the same mouse-over) and presses it the moment it exists.
CARDS_SCRIPT = r'''(function () {
  if (window.__zygoteCards) { return; }
  var find = ''' + FINDER + r''', download = __DOWNLOAD__, handoff = ''' + HANDOFF_SCRIPT.strip() + r'''(find, download);                                   // the finder that always found the download button (the clues are data), with the card's own words as the guard
  var told = '?', mode = 'none', waiting = null, name = __NAME__, colors = __COLORS__, tags = __TAGS__, speech = __SPEECH__, boxes = (__BOXES__[location.hostname] || []).join(', '), lastRects = '', rowsSpec = __ROWS__[location.hostname] || null, commandWords = __COMMANDS__;
  var join = '[\\s_\\-\\u00a0]*';                                                 // a space, an underscore, a dash or a line break between the name and the numbers
  var soft = Array.from(name.replace(/[^\p{L}\p{N}]/gu, '')).join('[\\s_\\-.\\u00a0]*');       // Z 2.19.117: the name as letters and digits in order, any separators between them (a page turns Z_TEST into Z TEST)
  var pattern = new RegExp((soft ? soft + join : '') + '(\\d+(?:[\\s_\\-.\\u00a0]+\\d+)+)', 'iu');     // Z 2.20.25.28: the numbers of a version may be joined by dots, spaces, dashes or underscores (a chat turned R_0.0.2 into R_0_0_2); the key below is always dotted
  var gap = '[\\s_\\-.\\u00a0]*';                                              // Z 2.19.126.28: between the parts of a version ANY of a space, a dot, a dash or an underscore (a page turns Z_2.19.126.27_Dude.1 into Z 2.19.126.27 Dude 1)
  var tail = tags.length ? new RegExp('^' + gap + '(' + tags.join('|') + ')' + gap + '(\\d+)', 'i') : null;     // the helper's own name (the data says which) and the one more number after it (tags are letters and digits only: core.helper_tags)
  function lastMatch(words) {                                                   // Z 2.20.25.30: the LAST name+numbers in the card's words is the version ("VFlow 12 15 1620 VFlow 2.0.331 YPJR": the date stamp is no version); a card with one match gives that one
    var all = new RegExp(pattern.source, 'giu'), one, last = null;
    while ((one = all.exec(words)) !== null) { last = one; if (one[0] === '') { all.lastIndex++; } }
    return last;
  }
  function coded(card) {                                                        // Z 2.19.117: the card carries the code Zygote put in the ZIP's name (a whole word, letters only)
    var code = String(window.__zygoteCode || '');
    return !!code && new RegExp('(^|[^A-Za-z])' + code + '([^A-Za-z]|$)', 'i').test(card.full);
  }
  function coreCoded() {                                                        // Z 2.19.126.42: the CORE ZIP of Push CORE ("CORE_<code>.zip": no project name, no version) is no card the finder lists, but the page shows its name: with this send's code it was SENT
    var code = String(window.__zygoteCode || '');
    if (!code) { return false; }
    var want = new RegExp('(^|[^A-Za-z])CORE[\\s_\\-.\\u00a0]*' + code + '([^A-Za-z]|$)', 'i'), walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null), node;
    while ((node = walker.nextNode())) {
      if (node.parentElement && node.parentElement.closest('form, [contenteditable], textarea, [data-testid="chat-input"]')) { continue; }          // a file still sitting in the message box was only pasted
      if (want.test(node.nodeValue || '')) { return true; }
    }
    return false;
  }
  function sure(text) { return /^zip$/i.test(text) || /\.zip$/i.test(text); }
  function textOf(el) {                                                         // the words of a box: its text pieces with ONE space between (a card's name, version and ZIP are separate pieces), the invisible marks the page puts around the file name gone, once
    var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null), pieces = [], node;
    while ((node = walker.nextNode())) { pieces.push(node.nodeValue || ''); }
    return pieces.join(' ').replace(/[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad\ue000-\uf8ff]/g, '').replace(/\s+/g, ' ').trim();
  }
  function rootOf(node) {                                                       // the whole card: from the words up while the parent holds nothing more than the same words (the download button is only a picture)
    var top = node.parentElement;
    while (top && top.parentElement && !pattern.test(textOf(top))) { top = top.parentElement; if (textOf(top).length > 120) { return null; } }
    if (!top) { return null; }
    var base = textOf(top).length;
    for (var up = 0; top.parentElement && up < 6; up++) {
      var next = top.parentElement;
      if (next === document.body || textOf(next).length > base + 2) { break; }
      top = next;
    }
    return top;
  }
  function regionOf(el) {                                                       // the scrolling box the element lives in (the message list, or a side panel); the page itself when none scrolls
    for (var box = el; box && box !== document.body && box !== document.documentElement; box = box.parentElement) {
      var flow = getComputedStyle(box).overflowY;
      if ((flow === 'auto' || flow === 'scroll') && box.scrollHeight > box.clientHeight + 1) { return box; }
    }
    return document.body;
  }
  function cards() {
    var found = [], walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null), node;
    // Z 2.19.126.9: one card is ONE entry (its name and its 'ZIP' label are two words of the same box; the old test compared the box with entries, never equal, so a card was counted twice)
    while ((node = walker.nextNode())) {
      if (!sure((node.nodeValue || '').trim())) { continue; }
      if (node.parentElement && node.parentElement.closest('form, [contenteditable], textarea, [data-testid="chat-input"]')) { continue; }          // Z 2.19.125.1: a file sitting in the message box (pasted, not sent yet) is never a card
      var box = boxes && node.parentElement ? node.parentElement.closest(boxes) : null;                                                     // Z 2.19.126.1: on a page whose card boxes are known (data/chat_clues.json 'card_boxes'), only text INSIDE such a box is a card: an inline mention of a ZIP name in an answer never is
      if (boxes && !box) { continue; }
      var root = box || rootOf(node), words = root ? textOf(root) : '', version = lastMatch(words);
      if (root && version && !found.some(function (one) { return one.root === root; })) {
        var extra = tail ? tail.exec(words.slice(version.index + version[0].length)) : null;                       // Z 2.19.126.28: the key = the numbers, then (when the helper's name and one more number follow) that number: Z 2.19.126.27 Dude 1 -> 2.19.126.27.1
        var dotted = version[1].replace(/[\s_\-\u00a0]+/g, '.');        // Z 2.20.25.36: ONE backslash in a regex literal (build 28 wrote two: the class then held the letters u and a and the digit 0, and "2.20.25.32" became "2.2..25.32")
        found.push({root: root, node: node, version: dotted, key: dotted + (extra ? '.' + extra[2] : ''), words: words.trim().slice(0, 80), full: words});
      }
    }
    var size = found.map(function (one) { return textOf(regionOf(one.root)).length; }), most = Math.max.apply(null, size.concat([0]));
    return found.filter(function (one, i) { return size[i] >= most * 0.5; });          // the chat is the region with the words of the whole conversation: a file shown again in a side panel (its region holds almost no text) is not a card
  }
  function later(a, b) {                                                        // true when version a is newer than version b (numbers, part by part): used to PICK the newest card on the page only
    var x = a.split('.'), y = b.split('.');
    for (var i = 0; i < Math.max(x.length, y.length); i++) {
      var p = parseInt(x[i] || '0', 10), q = parseInt(y[i] || '0', 10);
      if (p !== q) { return p > q; }
    }
    return false;
  }
  function bestOf(list) {                                                       // Z 2.19.123.3: the card with the highest version ALWAYS wins; the same version: the one with the sent code, then the lowest one on the page
    var best = null;
    for (var i = 0; i < list.length; i++) {
      if (!best || later(list[i].key, best.key)) { best = list[i]; continue; }
      if (later(best.key, list[i].key)) { continue; }
      var mine = coded(list[i]), held = coded(best);
      if (mine !== held) { if (mine) { best = list[i]; } continue; }
      if (list[i].root.getBoundingClientRect().top >= best.root.getBoundingClientRect().top) { best = list[i]; }
    }
    return best;
  }
  function view() {                                                             // Z 2.20.25.39 (Luis: ONE finder, Pull is decided by the command): what the page shows NOW, read fresh at every call. A ZIP card is OFFERED only when the command of the JSON list that brings a ZIP (PULL REQUEST) stands in the SAME message; the newest OFFERED card is the one Pull is about. A card with no such command is told as unoffered (the Log says so), never taken.
    var all = cards(), said = readCommands(all), taken = all.filter(function (card) { return said.some(function (one) { return one.kind === 'zip' && one.zip === card; }); });
    return {all: all, said: said, offered: taken, best: bestOf(taken)};
  }
  function newest() { return view().best; }
  var shown = null;                                                             // the version whose card was scrolled into view for the light
  var styled = [];                                                              // the boxes Zygote outlined before: one that is no longer a card (the page drew the card inside another box) loses its outline
  function outline(chosen) {                                                    // Z 2.19.126.28: GREEN around every ZIP card that is used up; YELLOW only around the card that makes Pull light (Zygote says so with want('yellow')). Two yellows, or a yellow card with a grey Pull, means the key is wrong. Colors are data (chat_clues.json 'outline')
    var all = cards(), roots = [], i;
    for (i = 0; i < all.length; i++) { roots.push(all[i].root); }
    for (i = 0; i < styled.length; i++) { if (roots.indexOf(styled[i]) < 0) { styled[i].style.outline = ''; styled[i].style.outlineOffset = ''; } }
    for (i = 0; i < all.length; i++) {
      var style = all[i].root.style, waiting_card = !!chosen && mode === 'yellow' && all[i].root === chosen.root;          // Z 2.19.126.28: YELLOW only on the card that makes Pull light; every other card (older, or already pulled) is GREEN = used up
      style.outline = '4px solid ' + (waiting_card ? colors.back : colors.sent); style.outlineOffset = '3px';
    }
    styled = roots;
  }
  function lost() {                                                             // Z 2.19.125.1: a box Zygote outlined that the page has since restyled (its outline is gone)
    for (var i = 0; i < styled.length; i++) { if (!styled[i].style.outline) { return true; } }
    return false;
  }
  function redraw(why) {                                                        // Z 2.19.125.1: the outlines are drawn again on every event that can have cleared them (never in a loop: only when one is missing)
    var gone = lost(), count = cards().length;
    if (gone || count !== styled.length) {
      if (gone) { console.log('ZYGOTE_OUTLINE:' + JSON.stringify({trigger: typeof why === 'string' ? why : (why && why.type) || 'event', lost: styled.filter(function (one) { return !one.style.outline; }).length, cards: count})); }          // Z 2.19.126.1: WHICH event found an outline gone (names and numbers only)
      outline(newest());
    }
    rects(typeof why === 'string' ? why : (why && why.type) || 'event');
  }
  function rects(why) {                                                         // Z 2.19.126.1: every card's rectangle on the page (numbers only): Zygote draws its own outline over them and logs them; a repeat of the same numbers is not told again
    var out = cards().map(function (one) {
      var box = one.root.getBoundingClientRect();
      return {x: Math.round(box.left), y: Math.round(box.top), w: Math.round(box.width), h: Math.round(box.height), v: one.key, coded: coded(one) ? 1 : 0};
    });
    var key = JSON.stringify(out) + '|' + window.innerWidth + 'x' + window.innerHeight;
    if (key === lastRects) { return; }
    lastRects = key;
    console.log('ZYGOTE_RECTS:' + JSON.stringify({why: why, w: window.innerWidth, h: window.innerHeight, rects: out}));
  }
  function position(card) {                                                     // where the card sits in the chat: the scroll offset and total height of its scrolling box, and its turn (the number of the box's child that holds it). No text.
    if (!card) { return null; }
    var box = regionOf(card.root), child = card.root, turn = 0;
    while (child.parentElement && child.parentElement !== box) { child = child.parentElement; }
    if (child.parentElement === box) { turn = Array.prototype.indexOf.call(box.children, child); }
    var scrolling = box === document.body || box === document.documentElement;
    return {offset: Math.round(scrolling ? window.scrollY : box.scrollTop), height: Math.round(scrolling ? document.body.scrollHeight : box.scrollHeight), turn: turn};
  }
  function reply() {                                                            // Z 2.19.124.4: the chat's answer to Zygote's question, looked for by the agreed words only: the page after the question's last words is searched, the words found are told, and none of the text is kept or told
    var full = textOf(document.body).toLowerCase(), at = full.lastIndexOf(speech.marker.toLowerCase());
    if (at < 0) { return null; }
    var after = full.slice(at + speech.marker.length);
    return after.indexOf(speech.none.toLowerCase()) >= 0 ? 'none' : (after.indexOf(speech.pull.toLowerCase()) >= 0 ? 'pull' : null);
  }
  function rows() {                                                             // Z 2.19.126.9: which messages the page has DRAWN. A long chat draws only its newest turns (the older ones are empty placeholders): a card in a turn that is not drawn cannot be seen, and the count says so (numbers only)
    if (!rowsSpec) { return null; }
    var pattern = new RegExp(rowsSpec.label), first = null, last = null, total = null, drawn = 0;
    Array.prototype.forEach.call(document.querySelectorAll(rowsSpec.selector), function (el) {
      var found = pattern.exec(el.getAttribute('aria-label') || '');
      if (!found) { return; }
      var number = parseInt(found[1], 10);
      total = parseInt(found[2], 10); drawn++;
      first = first === null ? number : Math.min(first, number); last = last === null ? number : Math.max(last, number);
    });
    return total === null ? null : {first: first, last: last, total: total, drawn: drawn};
  }
  function messageOf(node, roots) {                                             // Z 2.20.25.36: the message that holds a text: the highest box above it that holds at most one file card of the kind asked (and not the whole chat)
    var box = node.parentElement, best = box;
    for (var up = 0; box && box !== document.body && up < 14; up++) {
      var inside = roots.filter(function (root) { return box.contains(root); }).length;
      if (inside > 1 || textOf(box).length > 12000) { break; }
      best = box; box = box.parentElement;
    }
    return best;
  }
  function outermost(list) {                                                    // the boxes of a list that sit inside no other box of the list
    return list.filter(function (root) { return !list.some(function (other) { return other !== root && other.contains(root); }); });
  }
  function readCommands(all) {                                                  // Z 2.20.25.39 (Luis: ONE finder): the command words of data/zygote_commands.json (PULL REQUEST, HANDOFF, later more) read in the page's own text, each with the file card of ITS kind in the SAME message (a ZIP card, or a handoff card). The ONE place the commands are read; it reads and returns, it tells nothing and presses nothing
    var found = [], zips = all.map(function (one) { return one.root; }), files = handoff.cards(), walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null), node;
    var roots = {zip: outermost(zips), handoff: outermost(files.map(function (one) { return one.root; }))};
    var wanted = commandWords.map(function (one) { return {words: one.words, kind: one.card, test: new RegExp('(^|[^A-Za-z])' + one.words.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+') + '([^A-Za-z]|$)')}; });
    while ((node = walker.nextNode())) {
      var text = node.nodeValue || '';
      if (!text || (node.parentElement && node.parentElement.closest('form, [contenteditable], textarea, [data-testid="chat-input"], script, style'))) { continue; }
      for (var w = 0; w < wanted.length; w++) {
        if (!wanted[w].test.test(text)) { continue; }
        var box = messageOf(node, roots[wanted[w].kind] || []), zip = null, file = null, i;
        if (wanted[w].kind === 'zip') { for (i = 0; i < all.length; i++) { if (box.contains(all[i].root)) { zip = all[i]; } } }
        else { for (i = 0; i < files.length; i++) { if (box.contains(files[i].root)) { file = files[i]; } } }
        var names = wanted[w].kind === 'zip' ? (textOf(box).match(/[A-Za-z0-9_.\-]+\.zip/gi) || []).length : 0, words = wanted[w].words, kind = wanted[w].kind;
        if (!found.some(function (one) { return one.words === words && one.zip === zip && one.file === file; })) { found.push({words: words, kind: kind, zip: zip, file: file, names: names}); }
      }
    }
    return found;
  }
  function tellable(list) {                                                     // what Zygote is told of the commands: the words, the kind, the card's key or file name, whether it carries the code: numbers and names, no page text
    return list.map(function (one) { return {words: one.words, kind: one.kind, card: one.zip ? one.zip.key : (one.file ? one.file.name : null), coded: one.zip ? coded(one.zip) : false, names: one.names}; });
  }
  function scan(why) {                                                          // Z 2.19.126.9: the finder: it READS, MARKS and TELLS. Every page event runs it (a change of content, a scroll, a resize, a click, the load); it keeps no list of its own and has no timer
    handoff.scan();                                                             // Z 2.20.25.39: the handoff cards are read by the same event (they used to have an observer of their own)
    var seen = rows(), look = view(), card = look.best, now = card ? card.key : null, all = look.all, versions = all.map(function (one) { return one.key; }), hasCode = all.some(coded) || coreCoded(), answer = reply();
    var offered = look.offered.map(function (one) { return one.key; }), unoffered = all.filter(function (one) { return look.offered.indexOf(one) < 0; }).map(function (one) { return one.key; });
    outline(card);
    rects(typeof why === 'string' ? why : (why && why.type) || 'scan');
    var said = tellable(look.said), own = !!card && coded(card), key = now + '|' + versions.join(',') + '|' + offered.join(',') + '|' + hasCode + '|' + own + '|' + answer + '|' + JSON.stringify(seen) + '|' + JSON.stringify(said);   // also what the chat answered (none, pull or nothing yet), which messages the page draws and which command words it shows
    if (key !== told) { told = key; console.log('ZYGOTE_ZIP:' + JSON.stringify({version: now, versions: versions, offered: offered, unoffered: unoffered, coded: hasCode, own: own, commands: said, reply: answer, at: position(card), rows: seen, why: typeof why === 'string' ? why : (why && why.type) || 'scan'})); }
  }
  function guard(version) {                                                     // the card's own words: its name (the project's), the separators and its version
    var safe = function (text) { return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); };
    return {source: (soft ? soft + join : '') + safe(version), version: version};
  }
  function pressIt(card, act) {                                                 // the old finder, asked only about controls that sit with THIS card's words (a card of another version never)
    return find({kind: 'download', act: act, spec: download.spec, press_at: download.press_at, guard_word: download.guard_word, guard: guard(card.version)});
  }
  function listing(card) {                                                      // what the card holds, for the Zygote log when no download is pressed: every element in it
    var list = [];
    Array.prototype.forEach.call(card.root.querySelectorAll('*'), function (el) {
      if (list.length < 40) {
        list.push(el.tagName.toLowerCase() + ' | role=' + (el.getAttribute('role') || '') + ' | label=' + (el.getAttribute('aria-label') || '') + ' | title=' + (el.getAttribute('title') || '') + ' | testid=' + (el.getAttribute('data-testid') || '') +
                  ' | cursor=' + getComputedStyle(el).cursor + ' | class=' + String(el.getAttribute('class') || '').slice(0, 40));
      }
    });
    return list;
  }
  function cards_hover(root) {
    ['pointerover', 'pointerenter', 'mouseover', 'mouseenter', 'mousemove'].forEach(function (name) { root.dispatchEvent(new MouseEvent(name, {bubbles: true, view: window})); });
  }
  window.__zygoteCards = {
    redraw: function () { scan('python'); },                                     // Z 2.19.125.1: Zygote asks for the outlines again (page loaded, address changed)
    reset: function () {                                                        // Z 2.19.125: the page moved to another conversation: what was told and shown before belongs to the old one; the page is scanned afresh
      told = '?'; shown = null; mode = 'none';
      scan('reset');
    },
    want: function (how) {                                                      // Z 2.19.106: Get ZIP lights ('yellow') only with its card shown: scrolled into view once per version, outlined
      mode = how;
      var card = newest();
      outline(card);
      if (card && how === 'yellow' && shown !== card.key) { shown = card.key; card.root.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'}); }
    },
    look: function () {                                                         // what the newest OFFERED card says: nothing is scrolled, pressed or decided here
      var looked = view(), card = looked.best, all = looked.all.map(function (one) { return one.key; });             // Z 2.19.90: every card of the whole page too (top to bottom), so the Zygote log shows what was read
      var unoffered = looked.all.filter(function (one) { return looked.offered.indexOf(one) < 0; }).map(function (one) { return one.key; });          // Z 2.20.25.39: the cards whose message has no PULL REQUEST
      return card ? {found: true, version: card.key, words: card.words, coded: coded(card), versions: all, unoffered: unoffered, size: [window.innerWidth, window.innerHeight], rows: rows()} : {found: false, versions: all, unoffered: unoffered, size: [window.innerWidth, window.innerHeight], rows: rows()};
    },
    go: function (auto) {                                                       // Zygote decided: this card is taken. Scroll to it; with Auto install press its download (a download drawn only later is pressed by the observer)
      var card = newest();
      if (!card) { return {found: false}; }
      card.root.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});
      var answer = {found: true, version: card.key, words: card.words, pressed: false, waiting: false, controls: []};
      if (!auto) { return answer; }
      var done = pressIt(card, 'press');
      if (!done.pressed) { cards_hover(card.root); done = pressIt(card, 'press'); }
      if (done.pressed) { answer.label = done.label; answer.pressed = true; return answer; }
      if (done.found) { answer.control = {label: done.label, score: done.score, sure: done.sure}; }                  // found, not pressed: Zygote says so truthfully
      if (waiting) { waiting.disconnect(); }
      waiting = new MutationObserver(function () {
        var late = pressIt(card, 'press_only');
        if (late.pressed) { waiting.disconnect(); waiting = null; console.log('ZYGOTE_CARD:' + JSON.stringify({pressed: true, label: late.label, words: card.words})); }
      });
      waiting.observe(document.body, {childList: true, subtree: true, attributes: true});
      answer.waiting = true;
      answer.controls = listing(card);
      return answer;
    }
  };
  new MutationObserver(function () { scan('content'); }).observe(document.body, {childList: true, subtree: true, characterData: true});          // Z 2.19.126.9: EVERY change of the page's content runs the finder (it used to run only when the change carried a card word)
  new MutationObserver(function () { redraw('style'); }).observe(document.body, {attributes: true, attributeFilter: ['style'], subtree: true});          // the page cleared an outline (style attribute rewritten): drawn again
  ['scroll', 'click', 'load', 'resize', 'focus', 'pageshow', 'visibilitychange'].forEach(function (name) { window.addEventListener(name, scan, true); });          // Z 2.19.126.9: and every page event
  scan('start');
})()'''
CARDS_LOOK_SCRIPT = 'JSON.stringify(window.__zygoteCards ? window.__zygoteCards.look() : {found: false})'
CARDS_GO_SCRIPT = 'JSON.stringify(window.__zygoteCards ? window.__zygoteCards.go(__AUTO__) : {found: false})'
CARDS_REDRAW_SCRIPT = 'if (window.__zygoteCards) { window.__zygoteCards.redraw(); }'
CARDS_RESET_SCRIPT = 'if (window.__zygoteCards) { window.__zygoteCards.reset(); }'
CARDS_WANT_SCRIPT = 'if (window.__zygoteCards) { window.__zygoteCards.want("__HOW__"); }'


def cards_script(version, project=None):
    """The ONE page script (Z 2.20.25.39: the ZIP finder and the handoff finder are one script, one finder) for a project whose own version text is `version` ("VFlow_2.0.243"): the letters before its numbers are the name a ZIP card must carry ('' = numbers alone)."""
    clues = core.chat_clues()
    texts = core.chatbot_texts()
    speech = {'marker': texts['reply_marker'], 'none': texts['reply_none_phrase'], 'pull': texts['reply_pull_phrase']}
    return CARDS_SCRIPT.replace('__TAGS__', json.dumps(core.helper_tags(project) if project else [])).replace('__NAME__', json.dumps(core.card_name_of(version))).replace('__COLORS__', json.dumps(clues['outline'])).replace('__SPEECH__', json.dumps(speech)).replace('__BOXES__', json.dumps(clues.get('card_boxes') or {})).replace('__COMMANDS__', json.dumps([{'words': one['words'], 'card': one['card']} for one in core.zygote_commands()['commands']])).replace('__ROWS__', json.dumps(clues.get('page_rows') or {})).replace('__DOWNLOAD__', json.dumps({'spec': clues['kinds'].get('download'), 'press_at': clues['press_at_with_guard'], 'guard_word': clues['guard_word']}))


# The HANDOFF cards of the chat (Z 2.19.90; no timer: the page's own change events). A handoff is a file the chat made for ANOTHER Zygote project: its own file card, not inside a ZIP, and its name
# always starts with the capital letters HANDOFF (the naming contract in DOCTRINE.md). The page only READS: the newest handoff card (the lowest on the page) is told to Zygote
# (ZYGOTE_HANDOFF:{"name": text or null}); Zygote decides what the button shows. "go" presses the download control that sits in the card with that name (the same finder, the same guard word).
PAGE_SCRUB_SCRIPT = r'''(function () {
  var data = __SETTINGS__, lines = [], skip = {}, keep = data.keep_attributes;
  data.skip_tags.forEach(function (tag) { skip[tag] = true; });
  function wants(el) {                                                          // a download control is kept even when it is hidden until the mouse is over its card
    var words = (el.getAttribute('aria-label') || '') + ' ' + (el.getAttribute('title') || '');
    return words.toLowerCase().indexOf(data.keep_word) >= 0;
  }
  function holds(el) { return wants(el) || !!el.querySelector('[aria-label*="' + data.keep_word + '" i], [title*="' + data.keep_word + '" i]'); }
  function hidden(el) { var style = getComputedStyle(el); return style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0'; }
  function attrs(el, mark) {
    var out = '';
    keep.forEach(function (name) { if (el.hasAttribute(name)) { out += ' ' + name + '="' + String(el.getAttribute(name)).replace(/"/g, "'").slice(0, data.attribute_chars) + '"'; } });
    return out + (mark ? ' data-zygote-hidden="1"' : '');
  }
  function walk(el, depth) {
    var tag = el.tagName;
    if (skip[tag.toUpperCase()]) { return; }
    var off = hidden(el);
    if (off && !holds(el)) { return; }
    var pad = new Array(Math.min(depth, 40) + 1).join(' '), low = tag.toLowerCase();
    lines.push(pad + '<' + low + attrs(el, off) + '>');
    for (var node = el.firstChild; node; node = node.nextSibling) {
      if (node.nodeType === 1) { walk(node, depth + 1); }
      else if (node.nodeType === 3) { var text = node.nodeValue.replace(/\s+/g, ' ').trim(); if (text) { lines.push(pad + ' ' + text.slice(0, data.line_chars)); } }
    }
    lines.push(pad + '</' + low + '>');
  }
  if (document.body) { walk(document.body, 0); }
  return JSON.stringify(lines);
})()'''


PASTED_TEXT_NAME = 'pasted_text.txt'                                 # Z 2.19.112: the one stable name of the text file a long paste becomes (held in memory)
COPIED_CHAT_NAME = 'chat_copy.txt'                                   # Z 2.19.111: the one stable name of the text file a copied chat becomes (held in memory, never written to disk)


class MemoryFile:
    """A file that exists only in memory: it has what the attach step asks of a path (a name and its bytes), and nothing else."""
    def __init__(self, name, data):
        self.name = name
        self.data = data

    def read_bytes(self):
        return self.data


COPY_CHAT_LIMIT = 200000                                            # Copy chat takes at most this many characters of the page's text (the end of the chat, the newest part)
PAGE_READER_SCRIPT = r'''(function () {
  var limit = __LIMIT__, text = document.body ? (document.body.innerText || '') : '', cut = text.length > limit;
  if (cut) { text = text.slice(text.length - limit); }
  var kinds = {controls: 0, hidden: 0, downloads: [], blobs: 0, menuitems: 0}, all = document.querySelectorAll('button, a, [role="button"], [role="menuitem"], [download]');
  for (var i = 0; i < all.length; i++) {
    var el = all[i], r = el.getBoundingClientRect(), invisible = r.width < 2 || r.height < 2 || getComputedStyle(el).visibility === 'hidden';
    kinds.controls++;
    if (invisible) { kinds.hidden++; }
    if (el.getAttribute('role') === 'menuitem') { kinds.menuitems++; }
    var href = el.getAttribute('href') || '';
    if (href.indexOf('blob:') === 0) { kinds.blobs++; }
    if (el.hasAttribute('download') || /download/i.test((el.getAttribute('aria-label') || '') + ' ' + (el.textContent || '').slice(0, 30))) {
      if (kinds.downloads.length < 12) { kinds.downloads.push({tag: el.tagName.toLowerCase(), label: (el.getAttribute('aria-label') || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 40), hidden: invisible, href: href.slice(0, 60)}); }
    }
  }
  return JSON.stringify({text: text, cut: cut, kinds: kinds});
})()'''
MIC_HOOK_SCRIPT = r'''(function () {
  if (window.__zygoteMic || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { return; }
  var streams = [], silent = false, real = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  function apply() { streams.forEach(function (s) { s.getAudioTracks().forEach(function (t) { t.enabled = !silent; }); }); }
  navigator.mediaDevices.getUserMedia = function (c) {
    return real(c).then(function (s) { streams.push(s); apply(); return s; });
  };
  window.__zygoteMic = function (on) { silent = !on; apply(); return streams.length; };
})();'''
MIC_OFF_SCRIPT = 'window.__zygoteMic ? window.__zygoteMic(false) : -1'
MIC_ON_SCRIPT = 'window.__zygoteMic ? window.__zygoteMic(true) : -1'
HANDOFF_LOOK_SCRIPT = 'JSON.stringify(window.__zygoteHandoff ? window.__zygoteHandoff.look() : {name: null})'
HANDOFF_GO_SCRIPT = 'JSON.stringify(window.__zygoteHandoff ? window.__zygoteHandoff.go() : {found: false})'
FETCH_SCRIPT = 'JSON.stringify(window.__zygoteHandoff ? window.__zygoteHandoff.fetch(__NAME__) : {found: false})'      # Z 2.19.126.71: the MCP download command: the card of the file the chatbot named


# Build ZIP: press the voice conversation's stop control when it is a sure match, then focus the page's message box, put the text in it. It answers by a console message.
BUILD_MODE_SCRIPT = '(function () {\n  var find = ' + FINDER + ', cfg = __CONFIG__, text = __TEXT__;\n' + r'''  var stopped = find(cfg);
  function finish() {
    var box = find({kind: 'box'}), typed = false;
    if (box.found) { typed = document.execCommand('insertText', false, text); }
    console.log('ZYGOTE_BUILD:' + JSON.stringify({stopped: stopped.pressed, found: stopped.found, score: stopped.score, typed: typed}));
  }
  if (stopped.pressed) { var watcher = new MutationObserver(function () { watcher.disconnect(); finish(); }); watcher.observe(document.body, {childList: true, subtree: true}); }
  else { finish(); }
})()'''

# Get ZIP with no ZIP waiting: find the newest download control (highlight it, or press it when Auto send is on and the match is sure)
SIDEBAR_SCRIPT = 'JSON.stringify((' + FINDER + ')(__CONFIG__))'                       # Z 2.19.115: Pull ZIP opens the chat's sidebar when the page says it is closed (the ZIP may be listed only there)
FIND_SCRIPT = 'JSON.stringify((' + FINDER + ')(__CONFIG__))'                 # the page answers as text (a plain object comes back empty from runJavaScript)


# Follow the bottom (no timer: the page's own change events). While the chat is at its bottom, new text keeps it there; one wheel-up or arrow-up stops it, and
# reaching the bottom again (or the right-click item "Go to the bottom of the page") starts it again.
FOLLOW_SCRIPT = r'''(function () {
  if (window.__zygoteFollow) { return; }
  var user = true, paused = false, cache = null, found = 0;           // user: the Auto-scroll choice; paused: the reader scrolled up (until he is at the bottom again)
  function scrolls(el) { var s = getComputedStyle(el); return (s.overflowY === 'auto' || s.overflowY === 'scroll') && el.scrollHeight > el.clientHeight + 50 && el.clientHeight > 100; }
  function biggest() {                                                // the chat's scrolling area: the biggest one the page has
    var all = document.querySelectorAll('div, main, section'), best = null;
    for (var i = 0; i < all.length; i++) { if (scrolls(all[i]) && (!best || all[i].clientHeight * all[i].clientWidth > best.clientHeight * best.clientWidth)) { best = all[i]; } }
    return best || document.scrollingElement;
  }
  function area() {                                                   // looked for again when it is gone, or at most every third of a second (a time stamp, no timer)
    var now = Date.now();
    if (!cache || !document.contains(cache) || !scrolls(cache) || now - found > 300) { cache = biggest(); found = now; }
    return cache;
  }
  function composer() {                                               // the text box the person types in: the lowest visible textarea or editable box that is wide enough
    var all = document.querySelectorAll('textarea, [contenteditable="true"], [contenteditable=""]'), best = null, low = -1;
    for (var i = 0; i < all.length; i++) {
      var r = all[i].getBoundingClientRect();
      if (r.width > 150 && r.height > 10 && r.bottom > 0 && r.top < (window.innerHeight || 600) && r.top > low) { best = all[i]; low = r.top; }
    }
    return best;
  }
  function last_text(el, box) {                                       // the last text with words in it (empty spacers are skipped); its bottom edge and line height
    var n = el;
    while (n.lastChild) { n = n.lastChild; }
    var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    walker.currentNode = n;
    for (var steps = 0; n && steps < 300; steps++) {
      if (n.nodeType === 3 && n.nodeValue.trim() && !(box && box.contains(n))) {
        var range = document.createRange(); range.selectNodeContents(n);
        var rects = range.getClientRects();
        if (rects.length) {
          var parent = n.parentElement, lh = parseFloat(getComputedStyle(parent).lineHeight);
          if (!(lh > 0)) { lh = parseFloat(getComputedStyle(parent).fontSize) * 1.4; }
          return {bottom: rects[rects.length - 1].bottom, line: lh};
        }
      }
      n = walker.previousNode();
    }
    return null;
  }
  function gap(el) {                                                  // how far the last text is BELOW its target (three lines above the text box); null when there is no box or no text
    var box = composer(), text = box ? last_text(el, box) : null;
    return text ? text.bottom - (box.getBoundingClientRect().top - 3 * text.line) : null;
  }
  function settle(el) {                                               // the ONE target of Auto-scroll and Move to bottom: the last text ends three lines above the top of the text box
    var delta = gap(el);
    if (delta === null) { el.scrollTop = el.scrollHeight; return; }   // no box or no text found: the very bottom
    if (delta > 0) { el.scrollTop = el.scrollTop + delta; }
  }
  function at_bottom(el) { var g = gap(el); return el.scrollTop + el.clientHeight >= el.scrollHeight - 40 || (g !== null && g <= 20); }
  function tell() { console.log('ZYGOTE_FOLLOW:' + JSON.stringify({on: user && !paused})); }
  function pause() { if (user && !paused) { paused = true; tell(); } }
  document.addEventListener('scroll', function (e) {
    var el = e.target === document ? document.scrollingElement : e.target;
    if (paused && el && el === cache && at_bottom(el)) { paused = false; tell(); }
  }, {capture: true, passive: true});
  document.addEventListener('wheel', function (e) { if (e.deltaY < 0) { pause(); } }, {capture: true, passive: true});
  document.addEventListener('keydown', function (e) { if (e.key === 'PageUp' || e.key === 'Home') { pause(); } }, {capture: true, passive: true});
  new MutationObserver(function () {
    if (user && !paused) { var el = area(); if (el) { settle(el); } }
  }).observe(document.body, {childList: true, subtree: true, characterData: true});
  window.__zygoteFollow = {
    bottom: function () { paused = false; var el = biggest(); cache = el; found = Date.now(); if (el) { settle(el); } tell(); },
    top: function () { paused = true; var el = biggest(); cache = el; found = Date.now(); if (el) { el.scrollTop = 0; } tell(); },       // Z 2.19.126.83: to the top; Auto-scroll waits (paused) until the reader is at the bottom again
    set: function (on) { user = !!on; paused = false; tell(); }
  };
})()'''
FOLLOW_SET_SCRIPT = 'if (window.__zygoteFollow) { window.__zygoteFollow.set(__ON__); }'
GO_BOTTOM_SCRIPT = 'if (window.__zygoteFollow) { window.__zygoteFollow.bottom(); }'
GO_TOP_SCRIPT = 'if (window.__zygoteFollow) { window.__zygoteFollow.top(); }'       # Z 2.19.126.83: the right-click item "Go to the top of the page", and every page load (a small chat window used to land on the footer)

# Type words into the page's box (the finder's box kind puts the cursor there) and say whether it worked. WAIT: the box may come later (sign-in): it waits for the page to change, once.
TYPE_SCRIPT = '(function () {\n  var find = ' + FINDER + ', text = __TEXT__, host = __HOST__, wait = __WAIT__;\n' + r'''
  var why = '';
  function attempt() {
    if (host && location.host !== host) { why = 'other_page'; return false; }
    var box = find({kind: 'box'});
    if (!box.found) { why = 'no_box'; return false; }
    window.focus();
    var ok = document.execCommand('insertText', false, text);
    why = ok ? '' : 'not_typed:focus=' + document.hasFocus();
    var el = document.activeElement;                                          // Z 2.19.114: what Zygote wrote stays OUTLINED (yellow) until Zygote writes the next thing: the old outline is cleared then
    if (ok && el && el !== document.body) {
      (window.__zygoteMarks || []).forEach(function (old) { old.style.outline = ''; old.style.outlineOffset = ''; });
      window.__zygoteMarks = [el];
      el.style.outline = '3px solid #f2d000'; el.style.outlineOffset = '2px';
    }
    return ok;
  }
  var done = attempt();
  if (done || !wait) { console.log('ZYGOTE_TYPED:' + JSON.stringify({typed: !!done, why: why})); return; }
  var watcher = new MutationObserver(function () { if (attempt()) { watcher.disconnect(); console.log('ZYGOTE_TYPED:' + JSON.stringify({typed: true, why: ''})); } });
  watcher.observe(document.body, {childList: true, subtree: true});
})()'''

def sign_in_script():
    """Z 2.19.121: brings the page's sign-in control into view (scrolls it to the middle). The words are data (data/page_words.json 'sign_in'); a button or a link with one of them is it. Nothing is pressed."""
    return ('(function () {\n  var words = ' + json.dumps(page_parser.sign_in_words()) + ';\n' + r'''
  var items = document.querySelectorAll('button, a, [role="button"]');
  for (var i = 0; i < items.length; i++) {
    var label = (items[i].getAttribute('aria-label') || items[i].textContent || '').trim().toLowerCase();
    if (label && label.length <= 40 && words.indexOf(label) >= 0) { items[i].scrollIntoView({block: 'center', inline: 'center'}); return; }
  }
})()''')


# Z 2.19.97: waits (an event of the page, no timer) until the page has a box to type in, then says so. Nothing is typed.
BOX_WAIT_SCRIPT = '(function () {\n  var find = ' + FINDER + ', host = __HOST__;\n' + r'''
  function ready() { return (!host || location.host === host) && find({kind: 'box'}).found; }
  if (ready()) { console.log('ZYGOTE_BOXREADY:{}'); return; }
  var watcher = new MutationObserver(function () { if (ready()) { watcher.disconnect(); console.log('ZYGOTE_BOXREADY:{}'); } });
  watcher.observe(document.body, {childList: true, subtree: true});
})()'''

# Put the ZIP into the page's own file input (no file chooser, no click: the page is told as if the person had picked the file) and say what it found. Z 2.19.80.
# Then it watches the page (an event, no timer) until the ZIP's name shows in the page: ZYGOTE_SEEN. Nothing is pressed here.
ATTACH_SCRIPT = '(function () {\n  var name = __NAME__, data = __DATA__;\n' + r'''
  var inputs = document.querySelectorAll('input[type="file"]'), chosen = null, accepts = [], labels = [];
  for (var i = 0; i < inputs.length; i++) {
    var accept = (inputs[i].getAttribute('accept') || '').toLowerCase();
    accepts.push(accept);
    if (!chosen && !inputs[i].disabled && (accept === '' || accept.indexOf('*') >= 0 || accept.indexOf('zip') >= 0 || accept.indexOf('application') >= 0)) { chosen = inputs[i]; }
  }
  var buttons = document.querySelectorAll('button, [role="button"]');
  for (var b = 0; b < buttons.length && labels.length < 12; b++) {
    var label = (buttons[b].getAttribute('aria-label') || buttons[b].textContent || '').trim().toLowerCase();
    if (label && /(attach|upload|add|file|plus|\+)/.test(label)) { labels.push(label.slice(0, 40)); }
  }
  if (!chosen) { console.log('ZYGOTE_ATTACH:' + JSON.stringify({attached: false, inputs: inputs.length, accepts: accepts, buttons: labels})); return; }
  var bytes = Uint8Array.from(atob(data), function (c) { return c.charCodeAt(0); });
  var transfer = new DataTransfer();
  transfer.items.add(new File([bytes], name, {type: __TYPE__}));
  chosen.files = transfer.files;
  var given = chosen.files.length === 1;                                      // Z 2.19.111: judged BEFORE the page reacts: a page (ChatGPT) empties its file input as soon as it has taken the file, so reading it afterwards said "not attached" for a file it had taken
  chosen.dispatchEvent(new Event('input', {bubbles: true}));
  chosen.dispatchEvent(new Event('change', {bubbles: true}));
  console.log('ZYGOTE_ATTACH:' + JSON.stringify({attached: given, inputs: inputs.length, accepts: accepts, buttons: labels}));
  var low = name.toLowerCase();
  function seen() {                                                          // the file's name shows as text, or as the label, title or picture description of what the page drew for it (a picture has no visible name)
    if (document.body.innerText.indexOf(name) >= 0) { return true; }
    var marked = document.querySelectorAll('[aria-label], [title], img[alt]');
    for (var k = 0; k < marked.length; k++) {
      var words = ((marked[k].getAttribute('aria-label') || '') + ' ' + (marked[k].getAttribute('title') || '') + ' ' + (marked[k].getAttribute('alt') || '')).toLowerCase();
      if (words.indexOf(low) >= 0) { return true; }
    }
    return false;
  }
  function mark() {                                                          // Z 2.19.114: the card (or chip) the page drew for the file is OUTLINED (yellow) until the next thing Zygote puts in
    (window.__zygoteMarks || []).forEach(function (old) { old.style.outline = ''; old.style.outlineOffset = ''; });
    window.__zygoteMarks = [];
    var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null), node;
    while ((node = walker.nextNode())) {
      if (node.nodeValue && node.nodeValue.indexOf(name) >= 0 && node.parentElement) {
        var card = node.parentElement.parentElement || node.parentElement;
        card.style.outline = '3px solid #f2d000'; card.style.outlineOffset = '2px';
        (window.__zygoteMarks = window.__zygoteMarks || []).push(card);
        return;
      }
    }
    var shown = document.querySelectorAll('[aria-label], [title], img[alt]');
    for (var m = 0; m < shown.length; m++) {
      var words = ((shown[m].getAttribute('aria-label') || '') + ' ' + (shown[m].getAttribute('title') || '') + ' ' + (shown[m].getAttribute('alt') || '')).toLowerCase();
      if (words.indexOf(low) >= 0) { shown[m].style.outline = '3px solid #f2d000'; shown[m].style.outlineOffset = '2px'; (window.__zygoteMarks = window.__zygoteMarks || []).push(shown[m]); return; }
    }
  }
  if (seen()) { mark(); console.log('ZYGOTE_SEEN:' + JSON.stringify({seen: true})); return; }
  var watcher = new MutationObserver(function () { if (seen()) { watcher.disconnect(); mark(); console.log('ZYGOTE_SEEN:' + JSON.stringify({seen: true})); } });
  watcher.observe(document.body, {childList: true, subtree: true, characterData: true});
})()'''

REVISED_WATCH_SCRIPT = r'''(function () {
  window.__zygoteRevisedWatcher && window.__zygoteRevisedWatcher.disconnect();
  var block = /^[ \t]*BEGIN REVISED[ \t]*\r?\n[\s\S]*?\r?\n[ \t]*END REVISED[ \t]*$/gm;
  function count() { return document.body && document.body.textContent.indexOf('END REVISED') >= 0 ? (document.body.innerText.match(block) || []).length : 0; }
  var before = count();
  var watcher = window.__zygoteRevisedWatcher = new MutationObserver(function () { if (count() > before) { watcher.disconnect(); console.log('ZYGOTE_REVISED:{}'); } });
  watcher.observe(document.body, {childList: true, subtree: true, characterData: true});
})()'''          # Z 2.20.25.2 (Luis): armed by Revise using AI; an event of the page (no timer): it says once when a NEW answer block (more than were there when armed) is in the chat, then ends. The question itself has the two words inside a sentence, never on lines of their own

PROFILES = []                                       # the profiles whose page is still alive: nothing but this list holds them until the page is gone


def bury(panel):
    """The page of this panel has ended: now the panel (its web view) is deleted, one turn of the event loop later. The view is never deleted together with its page
    (a Python event filter meeting the half-deleted insides of a web view crashes Qt)."""
    if shiboken6.isValid(panel):
        panel.deleteLater()


COMPANY_PROFILES = {}                                  # (project, company) -> its web profile: ONE per company, shared by every chat of that company (Z 2.19.115)
PROFILE_PAGES = {}                                     # profile -> how many chat pages use it now


def company_profile(project, url):
    """The web profile of the company this address belongs to (Z 2.19.115): the main chat and every helper of that company use it, so one sign-in serves them all. Its sign-in and cache live in
    .zygote\\user\\<company>_profile. An address with no site yet gets a profile that keeps nothing (the page shows the picker; nothing loads before the pick)."""
    from urllib.parse import urlparse
    if not urlparse(url or '').netloc:
        profile = QWebEngineProfile()
        PROFILES.append(profile)
        return profile
    key = (str(project), core.company_key(url))
    found = COMPANY_PROFILES.get(key)
    if found is not None:
        return found
    folder = core.profile_folder(project, url)
    profile = QWebEngineProfile(f'zygote-{key[1]}-{abs(hash(key[0]))}')      # no parent: it is deleted after its last page (profile_page_ended)
    PROFILES.append(profile)
    profile.setPersistentStoragePath(str(folder / 'profile'))
    profile.setCachePath(str(folder / 'cache'))
    COMPANY_PROFILES[key] = profile
    return profile


def profile_page_ended(profile):
    """A page of this profile has ended. The last page takes the profile with it (a profile released before its page makes the web engine fail)."""
    if not shiboken6.isValid(profile):                          # Z 2.19.116.1: the engine already deleted it at shutdown: it is dropped by identity (hashing or comparing a deleted wrapper raised the crash at restart)
        forget_profile(profile)
        return
    PROFILE_PAGES[profile] = max(0, PROFILE_PAGES.get(profile, 0) - 1)
    if PROFILE_PAGES[profile] == 0:
        forget_profile(profile)
        profile.deleteLater()


def forget_profile(profile):
    """Every record of a profile goes, found by identity (never by hash or equality: a deleted profile's wrapper cannot be hashed)."""
    kept = {key: count for key, count in PROFILE_PAGES.items() if key is not profile and shiboken6.isValid(key)}
    PROFILE_PAGES.clear()
    PROFILE_PAGES.update(kept)
    for key, one in list(COMPANY_PROFILES.items()):
        if one is profile or not shiboken6.isValid(one):
            COMPANY_PROFILES.pop(key)
    PROFILES[:] = [one for one in PROFILES if one is not profile and shiboken6.isValid(one)]


def pages_using(profile):
    """How many chat pages use this profile now (0 for a profile that is already deleted)."""
    return PROFILE_PAGES.get(profile, 0) if shiboken6.isValid(profile) else 0


class ChatbotView(QWebEngineView):
    """The chat page's view: its right-click menu is the standard one without Save page and View source (Reload stays), plus Zygote's own items."""
    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.url_panel = None                                    # Z 2.20.10: the Show URL panel of this view, made when first asked for

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu()
        drop = (self.page().action(QWebEnginePage.WebAction.SavePage), self.page().action(QWebEnginePage.WebAction.ViewSource))
        for action in menu.actions():
            if action in drop:
                menu.removeAction(action)
        self.add_show_url(menu)
        self.add_items(menu)
        menu.exec(event.globalPos())

    def add_show_url(self, menu):
        """Z 2.20.10 (Luis): "Show URL" right under Reload (the page's own back, forward, reload stay as they are). One panel per view, shown again when it is already there."""
        reload = self.page().action(QWebEnginePage.WebAction.Reload)
        entries = menu.actions()
        at = entries.index(reload) + 1 if reload in entries else len(entries)
        action = QAction('Show URL', menu)
        action.triggered.connect(self.show_url)
        if at < len(entries):
            menu.insertAction(entries[at], action)
        else:
            menu.addAction(action)

    def show_url(self):
        if self.url_panel is None:
            self.url_panel = ShowUrlPanel(self)
        self.url_panel.follow(self.url())
        self.url_panel.show()
        self.url_panel.raise_()
        self.url_panel.activateWindow()

    def add_helpers(self, menu):
        """Z 2.19.92, 2.19.96: ONE builder for every chat's Chatbot helpers list. The primary: New helper chatbot first. A helper: Go to primary chatbot first, no new helper.
        Then a separator and each saved helper in the order it was made, as 'Chatbot helper 2: ChatGPT' (a press opens it, or jumps to it when it is open: the same path for both)."""
        sub = menu.addMenu('Chatbot helpers')
        if self.panel.helper:
            sub.addAction(GO_TO_PRIMARY, self.panel.primary_wanted.emit)
        else:
            sub.addAction('New helper chatbot', lambda: self.panel.helper_wanted.emit(''))
        saved = core.helpers(self.panel.project)
        if saved:
            sub.addSeparator()
        for one in saved:
            action = sub.addAction(core.helper_menu_label(self.panel.project, one), lambda id=one['id']: self.panel.helper_wanted.emit(id))
            if one['id'] in self.panel.main.helper_panels:                      # Z 2.19.101: a dot in front of the helpers that are open (a press on one only brings it forward)
                action.setIcon(open_dot_icon())

    def add_items(self, menu):
        """The items Zygote adds to the page's own right-click menu, in this order (Z 2.19.89: the pasting items apart from the navigation items)."""
        menu.addSeparator()
        self.add_helpers(menu)                                                 # Z 2.19.110: four groups, a separator between them. Group 1: the chatbot helpers, alone
        menu.addSeparator()
        menu.addAction('Paste clipboard and send', self.panel.paste_and_send)   # group 2: the pastes. The clipboard goes into the page's box and Enter is pressed, no click into the box needed
        menu.addAction('Paste clipboard', self.panel.paste_clipboard)            # the same without Enter: the person reads it first
        menu.addAction('Paste email', self.panel.paste_email)
        menu.addSeparator()
        texts = core.chatbot_texts()                                           # group 3: what goes out of the page (the page to Main, the chat text, the downloads folder)
        if self.panel.helper:                                                   # Z 2.19.115: the main chat has no "Send page to Main" (removed, not greyed): it IS Main
            menu.addAction(texts['send_page_label'].format(main=core.helper_short_name(core.primary_name(self.panel.project))), self.panel.send_page)     # the scrubbed page goes to the main chat (and a copy is kept per chatbot)
        menu.addAction('Copy chat', self.panel.copy_chat)                         # the chat page's text (up to the size cap) to the clipboard; Paste clipboard puts it in a box
        menu.addAction(QIcon(str(core.DOWNLOADS_ICON)), 'Open Downloads folder', self.panel.open_downloads)
        menu.addSeparator()
        scroll = menu.addAction('Auto-scroll', self.panel.toggle_follow)       # group 4: moving around in the chat. Two states, on by default (saved for the project)
        scroll.setCheckable(True)
        scroll.setChecked(self.panel.following)
        menu.addAction('Go to the top of the page', self.panel.go_top)
        menu.addAction('Go to the bottom of the page', self.panel.go_bottom)
        finder = menu.addAction(texts['find_chat_label'], self.panel.find_chat)       # Ctrl+K on the page: the chatbot's own finder (a palette on Grok, the chat list on the others); grey where the site has none
        finder.setEnabled(core.site_finds_chat(self.panel.url))


def add_colored_line(menu, text, colors, then, open_now=False):
    """Z 2.19.105: one line of the Helpers list painted in the color of its tab, (background, text). A click closes the menu and runs `then`. A green dot marks an open helper."""
    button = QPushButton(text)
    button.setFlat(True)
    button.setStyleSheet(f'QPushButton {{ background: {colors[0]}; color: {colors[1]}; text-align: left; padding: 6px 16px; border: 2px solid {colors[0]}; font-weight: bold; }} '
                         f'QPushButton:hover {{ border: 2px solid #ffffff; }}')
    if open_now:
        button.setIcon(open_dot_icon())
    button.clicked.connect(menu.close)
    button.clicked.connect(then)
    action = QWidgetAction(menu)
    action.setDefaultWidget(button)
    menu.addAction(action)
    return button


class ChatbotPage(QWebEnginePage):
    """The page: it answers the page's file-chooser with the armed file, and says what the page asks for."""
    heard = Signal(str)
    armed_changed = Signal(object)                    # the armed file (a Path) or None once the page took it
    build_result = Signal(object)                     # Build ZIP's script says what it did (as a dict): the page's console message ZYGOTE_BUILD:{...}
    follow_state = Signal(object)                     # the follow script says Auto-scroll is on or paused: ZYGOTE_FOLLOW:{"on": bool}
    rects_state = Signal(object)                      # Z 2.19.126.1: every card's rectangle on the page (numbers only): ZYGOTE_RECTS:{...}
    outline_lost = Signal(object)                     # Z 2.19.126.1: the page script found an outline gone, and says which event: ZYGOTE_OUTLINE:{...}
    zip_state = Signal(object)                        # the ZIP-card script tells the version on the newest ZIP card (null: none): ZYGOTE_ZIP:{"version": text or null}
    card_result = Signal(object)                      # the card's download button showed late and was pressed: ZYGOTE_CARD:{"pressed": true, ...}
    typed_result = Signal(object)                     # a script that types words into the page's box says whether it did: ZYGOTE_TYPED:{...}
    attach_result = Signal(object)                    # the attach script says what it found and whether the ZIP went into the page's file input: ZYGOTE_ATTACH:{...}
    handoff_card = Signal(object)                     # the handoff script tells the newest handoff card's file name (null: none): ZYGOTE_HANDOFF:{"name": text or null}
    handoff_menu_result = Signal(object)              # Z 2.19.94: the card's right-click menu was read and its Download pressed: ZYGOTE_HANDOFFMENU:{...}
    box_ready = Signal(object)                        # Z 2.19.97: the page has a box to type in (a first-connection wait): ZYGOTE_BOXREADY:{}
    seen_result = Signal(object)                      # the page now shows the ZIP's name (it took the file): ZYGOTE_SEEN:{...}
    revised_result = Signal(object)                   # Z 2.20.25.2: the page now holds a revised block (BEGIN REVISED ... END REVISED on lines of their own): ZYGOTE_REVISED:{}

    def javaScriptConsoleMessage(self, level, message, line, source):
        if message.startswith('ZYGOTE_BUILD:'):
            self.build_result.emit(json.loads(message[len('ZYGOTE_BUILD:'):]))
            return
        if message.startswith('ZYGOTE_FOLLOW:'):
            self.follow_state.emit(json.loads(message[len('ZYGOTE_FOLLOW:'):]))
            return
        if message.startswith('ZYGOTE_RECTS:'):
            self.rects_state.emit(json.loads(message[len('ZYGOTE_RECTS:'):]))
            return
        if message.startswith('ZYGOTE_OUTLINE:'):
            self.outline_lost.emit(json.loads(message[len('ZYGOTE_OUTLINE:'):]))
            return
        if message.startswith('ZYGOTE_ZIP:'):
            self.zip_state.emit(json.loads(message[len('ZYGOTE_ZIP:'):]))
            return
        if message.startswith('ZYGOTE_CARD:'):
            self.card_result.emit(json.loads(message[len('ZYGOTE_CARD:'):]))
            return
        if message.startswith('ZYGOTE_TYPED:'):
            self.typed_result.emit(json.loads(message[len('ZYGOTE_TYPED:'):]))
            return
        if message.startswith('ZYGOTE_ATTACH:'):
            self.attach_result.emit(json.loads(message[len('ZYGOTE_ATTACH:'):]))
            return
        if message.startswith('ZYGOTE_HANDOFF:'):
            self.handoff_card.emit(json.loads(message[len('ZYGOTE_HANDOFF:'):]))
            return
        if message.startswith('ZYGOTE_HANDOFFMENU:'):
            self.handoff_menu_result.emit(json.loads(message[len('ZYGOTE_HANDOFFMENU:'):]))
            return
        if message.startswith('ZYGOTE_SEEN:'):
            self.seen_result.emit(json.loads(message[len('ZYGOTE_SEEN:'):]))
            return
        if message.startswith('ZYGOTE_BOXREADY:'):
            self.box_ready.emit(json.loads(message[len('ZYGOTE_BOXREADY:'):]))
            return
        if message.startswith('ZYGOTE_REVISED:'):
            self.revised_result.emit(json.loads(message[len('ZYGOTE_REVISED:'):]))
            return
        super().javaScriptConsoleMessage(level, message, line, source)

    def __init__(self, profile, parent=None):
        super().__init__(profile, parent)
        self.pick = None                                  # the file the next file chooser gets (set by Send ZIP, used once)
        self.microphone_host = ''                         # the host of the ticked chat address when "Use microphone" is ticked; '' = the microphone is refused
        if hasattr(self, 'permissionRequested'):
            self.permissionRequested.connect(self.refuse_permission)

    def arm(self, path):
        self.pick = path
        self.armed_changed.emit(path)

    def chooseFiles(self, mode, old_files, accepted_types):
        if self.pick is not None:
            path, self.pick = self.pick, None
            self.armed_changed.emit(None)
            self.heard.emit(f'The page asked for a file: Zygote gave {Path(path).name}')
            return [str(path)]
        self.heard.emit(f'The page asked for a file (no ZIP is armed: press {SEND_ZIP_LABEL} first)')
        return super().chooseFiles(mode, old_files, accepted_types)

    def refuse_permission(self, permission):
        """Only the microphone, only for the ticked chat address and only while "Use microphone" is ticked, is granted (the page's own voice button then turns it on).
        Camera, location and everything else: never given."""
        kind = permission.permissionType()
        name = kind.name
        host = permission.origin().host()
        if kind == permission.PermissionType.MediaAudioCapture and self.microphone_host and host == self.microphone_host:
            self.heard.emit(f'The page asked for the microphone: given ({host})')
            permission.grant()
            return
        self.heard.emit(f'The page asked for permission ({name}, {host or "unknown page"}): not given')
        permission.deny()


class ChatZoom(QObject):
    """Ctrl + wheel over the chat page zooms the chat page and nothing else; the size is kept per project (core zoom 'chat'; a page factor)."""
    SMALLEST = 0.25
    LARGEST = 5.0

    LIVE = []                                                  # every panel's filter: while one panel's web view ends, the others rest (a Python filter must not meet its half-deleted insides)

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        QApplication.instance().installEventFilter(self)
        ChatZoom.LIVE.append(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Wheel and event.modifiers() & Qt.ControlModifier and isinstance(watched, QWidget) and self.view.isAncestorOf(watched):
            self.step(1 if event.angleDelta().y() > 0 else -1)
            return True
        return False

    def step(self, direction):
        self.view.setZoomFactor(min(self.LARGEST, max(self.SMALLEST, round(self.view.zoomFactor() + 0.1 * direction, 2))))

    def close(self):
        QApplication.instance().removeEventFilter(self)
        if self in ChatZoom.LIVE:
            ChatZoom.LIVE.remove(self)

    @staticmethod
    def rest(others):
        """The filters of the other panels step off the application while this panel's view ends; they come back with `resume`."""
        for one in others:
            QApplication.instance().removeEventFilter(one)
        return others

    @staticmethod
    def resume(others):
        for one in others:
            if shiboken6.isValid(one) and one in ChatZoom.LIVE:
                QApplication.instance().installEventFilter(one)


class NameLabel(QLabel):
    """The helper's name on its bar: a click asks to rename it (the owner opens the box)."""
    clicked = Signal()

    def __init__(self, text):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.LeftButton:
            self.clicked.emit()


class ChatbotPanel(TabColored):
    abort_quiet = False                               # Z 2.19.126.7: the Abort question's tick 'Don't ask again': this Zygote session only, in memory
    copied_chat = ''                                  # the text Copy chat last put on the clipboard (any chat window): Paste puts exactly this text in as a file, whatever the length

    """The bar, the ready line and the chat page. The owner puts it into the Chatbot tab (a window shell around it is parked in app\\parked\\chatbot_window\\)."""
    log_line = Signal(str)                            # a line for the Zygote log tab only (no toast)
    changed_files = Signal(object)                    # Z 2.19.90: the right click on Send ZIP: [(name, 'changed' | 'new' | 'deleted')], to be shown as a list in the code window
    heard = Signal(str)
    handoff_show = Signal(str)                        # Z 2.19.90: show this handoff file in the workbench (selected, with the bubble over it)
    handoff_forget = Signal()                         # the handoff reminder is over: the bubble over the file goes
    working = Signal(str)                             # Build ZIP has started: its own toast (the result has another)
    closed = Signal()
    revised_waiting = Signal(object)                  # Z 2.20.25.2: a revised block is waiting in the chat (Take the answer turns yellow)
    permission_changed = Signal()                     # Z 2.19.109: Allow sending ZIP was stored here (Always): the open Chatbot settings and the other bars show it
    handoff_to_primary = Signal(object, object)       # Z 2.19.92 (a helper): (this panel, the handoff file): give it to the primary chat
    delete_wanted = Signal()                          # Z 2.19.95: a helper's right-click Delete chatbot (the main window asks, then removes it for good)
    primary_wanted = Signal()                         # Z 2.19.96: a helper's right-click Go to primary chatbot (the main window shows the primary's tab)
    helper_quiet = Signal(str)                        # Z 2.19.103: a closed helper picked in the Helpers menu opens its tab without the jump
    helper_stay = Signal()                            # Z 2.19.102: the Helpers button's New helper: a tab is set up, the person stays where they are
    helper_wanted = Signal(str)                       # the right-click menu: '' = a new helper, else the id of a saved helper to open
    closing = Signal()                                # the panel starts to end: its helpers end first (they share its sign-in)
    helper_removed = Signal(object)                   # a helper's tab menu: remove its record (asks first)
    rename_wanted = Signal(object)                    # Z 2.19.94: the name on a helper's bar was clicked

    def __init__(self, main, project, url, helper=None):
        super().__init__(None)
        self.main = main
        self.project = Path(project)
        self.url = url
        self.helper = helper                               # None = the primary chat; else the id of the helper this panel is (its own record, its own toolbar set)
        self.look = None
        self.waiting = None                                # the downloaded ZIP that waits for the Get ZIP press
        self.asking = False                                # Z 2.19.124.1: Pull ZIP's question is being typed into the chat
        self.find_automatic = False                        # Z 2.19.124.1: the search for a card was started by Zygote itself (the push request), not by the person's press
        self.fetching = None                               # Z 2.19.126.71: the MCP download command waits here: {'done': the bridge's answer, 'pressed': the page pressed the card's download}
        self.pull_pending = False                          # Z 2.19.123.3: Pull ZIP found its card and (pressed or not) the download has not started yet
        self.handoff_name = None                           # the file name on the chat's newest handoff card (the page tells it), None when there is none
        self.rects_told = None                                  # Z 2.19.126.1: the card rectangles last written to the event log
        self.resolver = None                                    # Z 2.19.126: the open conflict resolver (a window that stays beside Zygote), or None
        self.passed = None                                      # Z 2.19.126.16: the posting a Reset or a Cancel on Pull passed over, in memory only: {'kind': 'reset' | 'cancel', 'version', 'turn', 'count'}; the finder ignores that posting
        self.buttons = ChatButtons(self)                      # Z 2.19.125: the one owner of the push and pull buttons (made first: everything below may ask it)
        self.card_version = None                           # the version on the chat's newest ZIP card (the page tells it), None when there is no card
        self.auto_install_picked = None                    # Z 2.20.25.26: the Auto install tick of the question after Always (None = not asked)
        self.commands_told = None                          # Z 2.20.25.36: the command words the page showed at the last finder change (told once per change)
        self.unoffered_told = ''                           # Z 2.20.25.39: the newer ZIP cards without a PULL REQUEST the Log has told about (once per change)
        self.own_told = False                              # Z 2.20.25.29: the last finder list had the ZIP Zygote sent as its newest card (told once)
        self.lit_version = None                            # Z 2.20.25.25 (Luis): the ZIP version that lit Pull: held until it is pulled or cancelled; a later message that does not match never clears it
        self.hello_due = False                             # a new chatbot was connected: the hello is typed once its page has loaded
        self.new_project = False                           # Z 2.19.126.50: this chat is the start of a brand new project (a blank session): its introduction is the new-project one
        self.once_send = False                             # Z 2.19.108: This time only: Return is pressed for this one ZIP whatever Auto send says
        self.was_behind = False                            # the Update core light was yellow at the last look (its clearing says Updated, once)
        self.typing_why = ''                               # why the last typing into the page failed (the page says; for the Log)
        self.kept_tips = {}                                # Z 2.19.102: the tooltips the buttons had before they went grey for the pick
        self.bubble_due = False                            # Z 2.19.102: set by the owner for a NEW helper: its welcome bubble shows when its chatbot is picked
        self.last_typing = None                            # Z 2.19.102: the words, the callback and the host of the last typing: a busy box is waited for with the same request
        self.waiting_for_box = False                       # Z 2.19.102: the words wait for the page's box (one request at a time)
        self.box_retried = False                           # Z 2.19.102.1: a request waits for a busy box once
        self.shut = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.bar = ToolRow()                               # the grey bar every bottom tab has; the owner puts it in the row under the tab names
        self.get_button = QPushButton(GET_ZIP_LABEL)
        self.get_button.setMinimumWidth(max(self.get_button.fontMetrics().horizontalAdvance(word) for word in (GET_ZIP_LABEL, PULL_REQUEST_LABEL)) + 32)      # Z 2.19.126.30: the longer word 'Pull request' is never cramped
        self.get_button.setToolTip(GET_ZIP_TIP)
        self.build_button = QPushButton(BUILD_MODE_LABEL)
        self.build_button.setToolTip(BUILD_MODE_TIP)
        self.send_button = QPushButton(SEND_ZIP_LABEL)
        self.send_button.setToolTip(SEND_ZIP_TIP)
        self.send_button.setMinimumWidth(max(self.bold_width(self.send_button, word) for word in (SEND_ZIP_LABEL, PUSH_REQUEST_LABEL, core.chatbot_texts()['flavor_ask_label'], core.chatbot_texts()['flavor_introduce_label'], core.chatbot_texts()['sign_in_first_label'], *self.buttons.stage_words())) + 32)      # Z 2.19.123.4: the longer word 'Push request' is never cramped (only the width, nothing else of the button moves)
        self.word_hold = WordHold(self.send_button, self.buttons.stage_words())       # Z 2.19.126.5: the one display pause for the stage words on the push button
        self.update_button = QPushButton(UPDATE_CORE_LABEL)
        self.update_button.setToolTip(UPDATE_CORE_TIP)
        self.handoff_button = QPushButton(HANDOFF_LABEL)
        self.handoff_button.setToolTip(HANDOFF_TIP)
        self.helpers_button = QPushButton(HELPERS_LABEL)           # Z 2.19.102: on the primary, beside Handoff: a menu of the helpers, New helper at the bottom
        self.helpers_button.setToolTip(HELPERS_TIP)
        self.helpers_button.setFixedHeight(ToolRow.button_height())
        self.chatbot_list = QComboBox()
        self.chatbot_list.setToolTip(CHATBOT_LIST_TIP)
        self.chatbot_list.setFixedHeight(ToolRow.button_height())
        self.chatbot_list.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)       # Z 2.19.95: the same width whatever it holds (the bar never moves its buttons)
        self.chatbot_list.setMinimumContentsLength(12)                         # room for a chatbot's name; the opened list is wide enough for the longest item below
        self.chatbot_list.view().setMinimumWidth(self.chatbot_list.fontMetrics().horizontalAdvance(ADD_CHATBOT) + 44)
        self.send_hint = LitHint(self.send_button)                # 83: the callout above the lit Send ZIP button (hover only) replaces the 82 label
        self.get_hint = LitHint(self.get_button)                  # 84: every yellow button has its bubble
        self.update_hint = LitHint(self.update_button)
        self.handoff_hint = LitHint(self.handoff_button)
        self.tip_hints = []                                       # Z 2.19.94: the buttons whose tooltip is the yellow bubble (a torn-off window shows it in the right place)
        self.bar_buttons = (self.get_button, self.build_button, self.send_button, self.update_button)      # the building buttons on the left, the most used first; Update core is on its own
        self.name_label = NameLabel(core.helper_short_name(self.helper_name()) if self.helper else MAIN_NAME)          # Z 2.19.94: a helper's name, bigger and bolder, just right of the chatbot list (the primary has none)
        self.name_label.setObjectName('helpername')
        self.name_label.setToolTip(HELPER_NAME_TIP)
        self.pause_button = QPushButton()                      # Z 2.19.94: Pause / Play, at the far right before the ticks
        self.pause_button.setObjectName('toolbutton')
        self.pause_button.setIconSize(QSize(18, 18))
        self.pause_button.setFixedHeight(ToolRow.button_height())
        self.paused = False
        self.muted_label = QLabel(core.chatbot_texts()['muted_label'])      # Z 2.19.97: to the left of Pause/Play, while Pause has muted the sound
        self.muted_label.setStyleSheet(f'QLabel {{ background: {core.MUTED_FILL}; color: #ffffff; font-weight: bold; padding: 2px 8px; border-radius: 3px; }}')
        self.muted_label.hide()
        self.mic_muted_label = QLabel(core.chatbot_texts()['mic_muted_label'])      # Z 2.19.101: next to MUTED: it is safe to talk
        self.mic_muted_label.setStyleSheet(self.muted_label.styleSheet())
        self.mic_muted_label.hide()
        self.build_hint = LitHint(self.build_button, BUILD_BUBBLE, blue=True)            # Z 2.20.25.29 (Luis): Build ZIP's words are its own short blue bubble, also while the button is grey
        self.build_button.setToolTip('')
        self.pause_tip = LitHint(self.pause_button, PAUSE_TIP)
        QApplication.instance().focusChanged.connect(self.focus_moved)          # Z 2.20.25.29 (Luis): the mute is read when this window gets the focus
        self.pause_button.setToolTip('')
        self.build_handoff_button = QPushButton(BUILD_HANDOFF_LABEL)          # Z 2.19.92: the helper's own buttons (a helper has no Get ZIP, Build ZIP or Update core)
        self.build_handoff_button.setToolTip(BUILD_HANDOFF_TIP)
        self.send_handoff_button = QPushButton(SEND_HANDOFF_LABEL)
        self.send_handoff_button.setToolTip(SEND_HANDOFF_TIP)
        self.build_handoff_button.setFixedHeight(ToolRow.button_height())
        self.send_handoff_button.setFixedHeight(ToolRow.button_height())
        for button in (self.update_button, self.send_button, self.handoff_button):
            button.setFixedHeight(ToolRow.button_height())
        for button, picture in zip(self.bar_buttons[:3], BAR_PICTURES):
            button.setIcon(QIcon(str(core.system_picture(picture))))        # hand-drawn pictures (app\\assets), word beside each
            high = ToolRow.button_height() - 2 * ICON_MARGIN                 # Z 2.19.61: as big as the button allows (the bar keeps its height)
            button.setIconSize(QSize(round(high * ICON_RATIO), high))
            button.setFixedHeight(ToolRow.button_height())                    # a bigger picture never makes the button (or the bar) taller
        for button in self.bar_buttons[:3]:                                      # Z 2.19.103: the three building buttons are bold
            bold = button.font()
            bold.setBold(True)
            button.setFont(bold)
        self.build_button.setStyleSheet(f'QPushButton {{ background: {BUILD_TEAL}; color: #10201e; }} QPushButton:disabled {{ background: #cfe6e2; color: #7a8a87; }}')
        self.update_button.setIcon(QIcon(str(core.system_picture(UPDATE_PICTURE))))      # 83: the Z with the down arrow: the core comes DOWN into the project
        high = ToolRow.button_height() - 2 * ICON_MARGIN
        self.update_button.setIconSize(QSize(round(high * ICON_RATIO), high))
        self.bar.add_widget(self.chatbot_list)                # the project's chatbots: far left (Paste email is only in the right-click menu)
        if self.helper:
            self.make_helper_bar()
        else:
            self.build_handoff_button.hide()
            self.send_handoff_button.hide()
            self.name_label.setStyleSheet(f'QLabel#helpername {{ color: {core.CHATBAR_TEXT}; font-weight: bold; font-size: 16px; padding: 0 6px; background: transparent; }}')      # Z 2.19.123: Main's name in its tab's black (white words on the grey bar could not be read)
            self.bar.add_widget(self.name_label)                   # Z 2.19.114: the main bar says its short name too (Main), like every helper bar
            self.bar.add_gap()
            for button in self.bar_buttons[:3]:
                self.bar.add_button(button)
                if button is not self.send_button:
                    self.bar.add_gap(8)                                            # Z 2.19.103: Get ZIP, Build ZIP and Send ZIP sit close together
            self.update_button.hide()                                              # Z 2.19.112: Update core left the chat bar: it is in the header now (Core label + Update to)
            self.bar.add_stretch()
            self.bar.add_button(self.handoff_button)                               # Z 2.19.103: Handoff and Helpers are a pair, centered between Send ZIP and Pause
            self.bar.add_gap()
            self.bar.add_button(self.helpers_button)
            self.bar.add_stretch()
            self.bar.add_widget(self.muted_label)
            self.bar.add_widget(self.mic_muted_label)
            self.bar.add_widget(self.pause_button)                # Z 2.19.94: far right, before Auto install
        self.show_pause()
        profile_url = url or (core.chat_address(self.project, self.helper) if self.helper else '')      # a new helper has no chat address yet: it starts on the site it was made on
        self.company = core.company_key(profile_url)
        if not self.helper:
            core.adopt_old_profile(self.project, profile_url)      # the one shared profile of the builds before 115 becomes the company's (a plain rename: the sign-in stays)
        self.profile = company_profile(self.project, profile_url)
        self.page = self.make_page()
        self.page.setBackgroundColor(QColor(FIRST_PAINT))         # Z 2.19.126.79: the chat area is dark from the first paint (it came up white, then dark)
        self.view = ChatbotView(self)
        self.loading_eye = LoadingEye(self.view)                  # Z 2.19.126.75: the Cylon eye and the words over the page while it loads
        self.card_overlay = CardOverlay(self.view)                # Z 2.19.126.1: Zygote's own (orange) outline of the cards, over the page
        self.view.setPage(self.page)
        self.wire_page()
        self.profile.downloadRequested.connect(self.download_requested)
        self.setup = ChatbotSetup(self.project, self.helper)               # black, with the one button: shown while there is no chat address (or Select chatbot was chosen)
        self.setup.heard.connect(self.say)
        self.setup.connected.connect(self.connect_address)
        self.setup.cancelled.connect(self.back_to_chat)
        self.holder = QWidget()
        self.stack = QStackedLayout(self.holder)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(self.view)
        self.stack.addWidget(self.setup)
        self.version_strip = QLabel('')                                    # Z 2.19.126.17: a helper's thin version bar, always on its panel (docked or in a window of its own); the main chat has none
        self.version_strip.setObjectName('versionstrip')
        self.version_strip.setVisible(bool(self.helper))
        layout.addWidget(self.version_strip)
        layout.addWidget(self.holder, 1)
        policy = self.chatbot_list.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.chatbot_list.setSizePolicy(policy)
        if not url:
            self.setup.reset(True)                                          # Z 2.19.102: no chat address yet (a new helper, a fresh install): the connection panel (drop list, Connect, Cancel) shows by itself, never a 'Click here' button first
        self.show_page(self.view if url else self.setup)
        self.set_connected(bool(url))
        self.chat_zoom = ChatZoom(self.view)
        self.build_button.clicked.connect(self.build_mode)
        self.pause_button.clicked.connect(self.pause_pressed)
        if self.helper:
            self.name_label.clicked.connect(lambda: self.rename_wanted.emit(self))      # the main chat has no rename: its bar just says Main
        self.handoff_button.clicked.connect(self.handoff_pressed)
        self.helpers_button.clicked.connect(self.helpers_pressed)
        self.handoff_button.setContextMenuPolicy(Qt.CustomContextMenu)
        self.handoff_button.customContextMenuRequested.connect(self.handoff_menu)
        self.send_reason_told = None                          # the reason Send ZIP was last lit for (None: not looked at yet, so the first look is silent)
        self.core_toast = False                               # Z 2.19.126.48: the 'Please wait, loading core' toast of Push CORE is on the screen (it goes when `sending` becomes None)
        self.sending = None                                   # the ZIP Send ZIP is giving the page now (None: not sending)
        self.send_splash = None                               # Z 2.20.25.29: the busy box of a send in progress
        self.journal_versions = core.chat_event_cards(self.project, self.helper, self.url)      # Z 2.19.124.4: what the chat's event log (a file of events, never of chat text) says this chat showed before: used only when the page shows no card
        self.events = []                                      # the events of this session, in memory (the same lines the log file holds)
        self.finder_state = {}                                 # Z 2.19.126.9: the last thing the page told (the finder's list is in self.finder)
        self.event_told = None                                # the last card event written, so a line is written only when something changed
        self.reply_told = None                                # what the chat last answered to the Pull question (none / pull)
        self.pull_asked = False                               # the Pull question was sent and the chat has not answered yet
        self.page_cards = []                                  # Z 2.19.124.3: the versions of this project's ZIP cards the page shows (the script tells them on every change)
        self.record_when_seen = ''                            # Z 2.19.124.3: set when a ZIP was pasted; cleared when its card shows in the conversation
        self.quiet_told = False                               # Z 2.19.124.2: the 'cannot tell' note was said for this page
        self.page_state = None                                # Z 2.19.124.2: what the page parser says the page is: 'chat', 'new_chat' or None (not recognised)
        self.page_signed_out = False                          # Z 2.19.121: the page shows a sign-in (read on every page change): Send ZIP says PLEASE LOG IN
        self.zip_given = True                                 # Z 2.19.113: False from the press of Send ZIP until the page has answered the attach (a second press in between is ignored)
        self.sending_name = None
        self.rebase_sending = False                          # Z 2.19.116: the ZIP being sent is a push request's merged ZIP
        self.merge_report = None
        self.run_bar = None                                   # Z 2.19.126.4: the run bar of the test stage (one per push request); None = not open
        self.review_unpacked = False                           # Z 2.19.126.7: the review folder was made by this request's Run (an older folder is asked about before Run replaces it)
        self.merge_view = None                                 # Z 2.19.126.30: the read-only merge window of the push request (None = not open)
        self.merge_seen = False                                # the merge window was shown once for this request (it opens by itself only once; Review merge opens it again)
        self.merge_files = None                                # the branch's files, read once for the merge window's diffs
        self.merge_nothing = False                             # Z 2.19.126.31: the open merge window is the 'nothing to merge' one: closing it pushes
        self.test_run = merge_test.TestRun()                  # the one test process (started only by the bar's Run press)
        self.sending_log = None                               # the temporary file Send log is giving the page now (None: none)
        self.file_seen = False                                # Z 2.19.105: the page showed the attached file's name
        self.seen_waiting = None                              # what runs when it does (Enter for a handoff or log file)
        self.sending_line = ''
        self.sending_keep = False
        self.remove_log_leftovers()                           # a log file a run before left in downloads (the page never answered) goes now
        self.after_typing = None                              # what to do when the page says the words are in its box (set by whoever typed)
        self.send_button.clicked.connect(self.buttons.press_push)
        self.send_button.setContextMenuPolicy(Qt.CustomContextMenu)
        self.send_button.customContextMenuRequested.connect(self.show_changed_files)
        self.get_button.clicked.connect(lambda: self.buttons.press_pull(False))
        self.get_button.setContextMenuPolicy(Qt.CustomContextMenu)
        self.get_button.customContextMenuRequested.connect(self.pull_menu)       # Z 2.19.126.16: a helper's Pull has Reset and Cancel (the main chat's has no menu)
        self.update_button.clicked.connect(self.update_pressed)
        self.chatbot_list.activated.connect(self.chatbot_picked)
        self.following = core.chatbot_follow(self.project)
        self.refresh_chatbot_list()
        self.refresh_core_state()
        self.show_handoff_state()
        self.project_watcher = ProjectWatcher(self.project, self)       # Z 2.19.80: a change in the project's files lights Send ZIP (see refresh_send_light)
        self.project_watcher.changed.connect(self.refresh_send_light)
        self.project_watcher.problem.connect(self.main.say)
        self.fell_back = False

    def make_page(self):
        """A chat page on this panel's profile: the microphone hook, and the count of pages the profile serves (the last page to end takes the profile with it)."""
        page = ChatbotPage(self.profile, self)
        mic_hook = QWebEngineScript()                           # Z 2.19.103: the page's own microphone streams are known to Zygote, so Pause can silence them where they are (the Windows device mute did not stop the dictation)
        mic_hook.setName('zygote-mic')
        mic_hook.setSourceCode(MIC_HOOK_SCRIPT)
        mic_hook.setInjectionPoint(QWebEngineScript.DocumentCreation)
        mic_hook.setWorldId(QWebEngineScript.MainWorld)
        mic_hook.setRunsOnSubFrames(True)
        page.scripts().insert(mic_hook)
        PROFILE_PAGES[self.profile] = PROFILE_PAGES.get(self.profile, 0) + 1
        page.destroyed.connect(functools.partial(profile_page_ended, self.profile))
        if core.microphone_allowed(self.project, self.url):
            page.microphone_host = QUrl(self.url).host()
        return page

    def move_to_company(self, url):
        """Z 2.19.115: this chat is given an address of ANOTHER company: its page moves onto that company's profile (a page cannot change its profile, so a new page takes the view; the sign-in
        of each company stays in its own folder). The main chat that meets its first company takes in the one shared profile of the builds before 115 (a plain rename)."""
        if core.company_key(url) == self.company:
            return
        if not self.helper:
            core.adopt_old_profile(self.project, url)
        old = self.page
        zoom = old.zoomFactor()
        self.profile.downloadRequested.disconnect(self.download_requested)
        self.company = core.company_key(url)
        self.profile = company_profile(self.project, url)
        self.profile.downloadRequested.connect(self.download_requested)
        self.page = self.make_page()
        self.wire_page()
        self.page.setZoomFactor(zoom)
        self.view.setPage(self.page)
        old.blockSignals(True)
        old.deleteLater()

    def wire_page(self):
        """Everything the chat page tells this panel (Z 2.19.115: one method, so a page made for another company is wired the same way as the first)."""
        self.page.build_result.connect(self.build_mode_done)
        self.finder = CardFinder(self)                       # Z 2.19.126.9: the finder's one list; the page tells it on every page event, and its ONE signal tells the buttons
        self.finder.changed.connect(self.finder_changed)
        self.page.zip_state.connect(self.card_seen)
        self.page.rects_state.connect(self.rects_seen)
        self.page.outline_lost.connect(self.outline_lost_seen)
        self.page.handoff_card.connect(self.handoff_seen)
        self.page.handoff_menu_result.connect(self.handoff_menu_done)
        self.page.card_result.connect(self.card_pressed)
        self.page.typed_result.connect(self.typed)
        self.page.box_ready.connect(self.box_ready)
        self.page.attach_result.connect(self.attach_done)
        self.page.seen_result.connect(self.attach_seen)
        self.page.revised_result.connect(self.revised_waiting.emit)
        self.page.follow_state.connect(self.follow_changed)
        self.page.heard.connect(self.say)
        self.page.loadStarted.connect(lambda: self.say('Page: loading ...'))
        self.page.loadStarted.connect(self.show_loading)
        self.page.loadFinished.connect(lambda ok: self.say('Page: loaded' if ok else 'Page: did not load'))
        self.page.loadFinished.connect(self.page_loaded)
        self.page.titleChanged.connect(self.title_changed)
        self.page.urlChanged.connect(self.url_changed)

    saved_zoom = 1.0                                          # set by the owner (MainWindow.open_chatbot) from the project's kept zoom before start()

    def set_connected(self, connected):
        """Z 2.19.102: the buttons that type into the chat page (or act on its downloads) wait until a chatbot is picked: before that they are grey and say why (never hidden)."""
        for button in self.page_buttons():
            if not connected:
                self.kept_tips.setdefault(button, button.toolTip())
                button.setToolTip(PICK_FIRST_TIP)
            elif button in self.kept_tips:
                button.setToolTip(self.kept_tips.pop(button))
            button.setEnabled(connected)
        self.show_zip_state()

    def show_zip_state(self):
        """Z 2.19.108: what the chatbot's site is allowed to take. A site that takes no ZIP greys the push button, and the tip says why. Nothing is hidden. (Z 2.19.125: Auto send is a tick per company in Chatbot settings; Auto install is in the Zygote menu.)"""
        if not self.url:
            return
        self.buttons.show_limits()

    def page_buttons(self):
        return (self.get_button, self.build_button, self.send_button, self.update_button, self.handoff_button, self.pause_button, self.build_handoff_button, self.send_handoff_button)       # Z 2.19.106: the Helpers button is never in this list: it is always active

    def select_chatbot(self):
        """Right-click > Select chatbot: the picker shows over the same black. Cancel (when a chat page is behind) goes back to it."""
        self.setup.reset(True, can_cancel=bool(self.url))
        self.setup.preselect(self.url)
        self.show_page(self.setup)

    def open_downloads(self):
        """Right-click > Open Downloads folder: THIS chat's own folder in downloads (downloads/chatbot_<code>, made if it is not there yet) in the workbench. Z 2.19.126.49: it used to open the root downloads."""
        folder = core.chat_folder(self.project, self.helper)
        folder.mkdir(parents=True, exist_ok=True)
        self.main.show_folder_in_workbench(folder)                  # Z 2.19.109: Zygote's own file view, not the system's file manager

    def back_to_chat(self):
        self.show_page(self.view)

    def show_page(self, widget):
        """The one way the tab switches between the chat page and the picker. The drop list of chatbots hides while the picker is up, but keeps its place (the bar does not slide)."""
        self.stack.setCurrentWidget(widget)
        self.chatbot_list.setVisible(widget is not self.setup)
        self.set_connected(widget is not self.setup and bool(self.url))       # Z 2.19.108: the buttons that act on the chat page are grey while the picker is up over it (Select chatbot), not only before the first pick

    def guide_note(self):
        """Z 2.19.126.98: tell the window the state changed (a chatbot picked, signed in, the button lit): the first-run guide moves its bubble. Nothing when no guide runs."""
        note = getattr(self.main, 'first_run_changed', None)
        if note is not None:
            note()

    def connect_address(self, url, new):
        """The picker kept an address: the page takes the tab and loads it. A chatbot the project did not have before gets the hello when its page has loaded (a chatbot the
        project already had never does: its saved address is the only sign that it is connected)."""
        if url != self.url:
            self.forget_old_conversation()
        self.move_to_company(url)
        self.url = url
        self.set_connected(True)
        if self.bubble_due:
            self.bubble_due = False                           # Z 2.19.102: a new helper's welcome shows when its chatbot is picked, not before
            self.main.show_toast(HELPER_BUBBLE)
        self.fell_back = False
        self.hello_due = False                                # Z 2.19.104: connecting types NOTHING (the introduction is right-click > Introduce Zygote; the first Send ZIP carries the instructions)
        if core.microphone_allowed(self.project, self.url):
            self.page.microphone_host = QUrl(url).host()
        self.say(f'Connected to {url}')
        self.show_page(self.view)
        self.refresh_chatbot_list()
        self.start()
        self.guide_note()

    def forget_old_conversation(self):
        """Z 2.19.104.1 / 2.19.107.1: a different chat is a different conversation: cards taken or dismissed in the old one do not count (two chats can both offer a card named HANDOFF).
        The one place: the picker's address and the page moving to another thread both come here."""
        core.set_handoff_record(self.project, None, core.handoff_record(self.project, self.helper).get('file'), self.helper, dismissed='')
        self.handoff_name = None
        self.show_handoff_state()

    def refresh_chatbot_list(self):
        """The drop list on the bar: the project's chatbots (the first is the active one), then Add a chatbot..."""
        self.chatbot_list.blockSignals(True)
        self.chatbot_list.clear()
        for one in core.chatbot_lines(self.project, self.helper):
            self.chatbot_list.addItem(STAR_MARK + core.chatbot_name(one['url']), one['url'])          # Z 2.20.25.17 (Luis): the chatbots this project already has wear the star, as in the picker
        self.chatbot_list.setCurrentIndex(0 if self.chatbot_list.count() else -1)
        for one in core.free_chatbots()[0]:                                   # and every chatbot the picker offers as a new chat follows (one click: no second window)
            self.chatbot_list.addItem(one['name'], one['url'])
            self.chatbot_list.setItemData(self.chatbot_list.count() - 1, True, NEW_CHAT_ROLE)
        self.chatbot_list.addItem(ADD_CHATBOT, '')
        self.chatbot_list.blockSignals(False)

    def chatbot_picked(self, index):
        """The drop list: Add or select a chatbot… opens the picker; a chatbot of the project opens the chat address saved for it (no hello: it is already connected)."""
        url = self.chatbot_list.itemData(index)
        if not url:
            self.refresh_chatbot_list()
            self.select_chatbot()
            return
        if self.chatbot_list.itemData(index, NEW_CHAT_ROLE):          # Z 2.20.25.17 (Luis): a chatbot the project does not have yet: the picker's own Connect does it (its add question, its login pick-up), in one click
            self.setup.fill()
            if self.setup.choose_new(url):
                self.setup.connect_pressed()
            else:
                self.select_chatbot()
            return
        if self.helper:                                    # Z 2.19.96: a helper keeps the choice in its own record; the project's primary is never written from here
            core.update_helper(self.project, self.helper, url=url)
        else:
            core.add_chosen_chatbot(self.project, url)
        self.connect_address(url, False)

    def show_changed_files(self, _position=None):
        """Right click on Send ZIP: every file the chat is behind in (the same comparison as the count in the bubble) as a list in the code window. Z 2.19.116: while a push request is saved,
        the menu is Continue / Resolve conflicts / Abort instead. Z 2.19.126.5: on a helper's yellow Push request the menu is View files / Continue / Abort (request_menu)."""
        if self.sending is not None and not self.zip_given:             # Z 2.19.126.48: a send that is not over: the one item is the way out
            menu = QMenu(self)
            menu.addAction(core.chatbot_texts()['cancel_send_menu'], self.cancel_send)
            menu.exec(self.send_button.mapToGlobal(_position) if _position is not None else self.send_button.mapToGlobal(self.send_button.rect().center()))
            return
        actions = self.request_menu() if self.helper and self.buttons.request_due() else []
        yellow = self.send_button.property('ready') == 'true'
        if yellow or self.helper:
            if not actions:
                actions = [(core.chatbot_texts()['rebase_view_files'], self.view_changed_files, True)]
            actions = actions + [(core.chatbot_texts()['reset_menu'], self.reset_pressed, True)]          # Z 2.19.126.7: a way out on every yellow Push button, Main's and a helper's; Z 2.19.126.16: on a helper's Push in every state
        if actions:
            menu = QMenu(self)
            for label, method, enabled in actions:
                menu.addAction(label, method).setEnabled(enabled)
            menu.exec(self.send_button.mapToGlobal(_position) if _position is not None else self.send_button.mapToGlobal(self.send_button.rect().center()))
            return
        self.view_changed_files()

    def reset_items(self):
        """What a reset would delete, found now: the saved push request, the review files, the record of what the chat was given. [] when nothing is saved."""
        texts = core.chatbot_texts()
        name = core.helper_short_name(self.name_label.text()) if self.helper else self.name_label.text()
        items = []
        found = rebase.state(self.project, self.helper) if self.helper else None
        if found is not None:
            items.append(texts['reset_item_request'].format(stage=found['stage']))
        if self.helper and merge_test.exists(self.project, self.helper):
            items.append(texts['reset_item_files'])
        if self.helper and core.request_declined(self.project, self.helper, self.page_cards or self.journal_versions):          # Z 2.19.126.16: an aborted request's decline is a state Reset clears (it was only cleared along with the record before)
            items.append(texts['reset_item_declined'].format(name=name))
        if not self.helper and core.chat_record(self.project, self.helper, self.page_address()) is not None:      # Z 2.19.126.16: a helper's record of what it was given is KEPT by Reset (the merge's base); the main chat's goes as before
            items.append(texts['reset_item_record'].format(name=name))
        return items

    def reset_pressed(self):
        """Right-click > Reset... on a yellow Push button: a guard names what will be deleted; Yes deletes it and the chat counts as never sent (the known starting state). Nothing is deleted before Yes."""
        texts = core.chatbot_texts()
        name = core.helper_short_name(self.name_label.text()) if self.helper else self.name_label.text()
        items = self.reset_items()
        if not items:
            self.say(texts['reset_nothing'].format(name=name))
            return
        if not self.ask_reset(name, items):
            self.say(texts['reset_cancel'])
            return
        self.test_run.stop()
        self.close_run_bar()
        self.close_merge_view()
        self.merge_report = None
        self.review_unpacked = False
        self.sending = None
        self.rebase_sending = False
        if self.helper:
            try:
                merge_test.remove(self.project, self.helper)
            except core.ZygoteError as problem:
                self.say(str(problem))
                return
            rebase.clear_state(self.project, self.helper)
            core.forget_declined(self.project, self.helper)                  # Z 2.19.126.11: Reset clears an aborted request's decline too
        if not self.helper:
            core.clear_chat_record(self.project, self.helper, self.page_address())
            self.record_when_seen = ''
        self.say(texts['reset_helper_done' if self.helper else 'reset_done'].format(name=name, items='; '.join(items)))
        self.refresh_send_light()

    # ---- a helper's Pull: Reset and Cancel (Z 2.19.126.16) --------------------------------------------------------------
    def pull_menu(self, position):
        """Right-click on a helper's Pull: Reset... (every state: a way out that always asks the chat again) and Cancel this pull (while Pull is lit). The main chat's Pull has no menu."""
        texts = core.chatbot_texts()
        menu = QMenu(self)
        if self.helper:
            menu.addAction(texts['pull_reset_menu'], self.pull_reset_pressed)
        menu.addAction(texts['pull_cancel_menu'], self.pull_cancel_pressed).setEnabled(self.card_is_newer())      # Z 2.20.25.16 (Luis, serious): the MAIN chat's Pull has Cancel too (a ZIP the chatbot's server cannot give leaves Pull and Push stuck)
        menu.exec(self.get_button.mapToGlobal(position))

    def pull_reset_pressed(self):
        """Reset on Pull: the posting the finder sees is passed over (a posting with the same name arriving LATER counts as new), Pull goes grey and Push is on again, and the chat is asked for a fresh copy of that ZIP.
        Every press asks again (a poor network). Nothing is deleted: the record of what the chat was given stays. A chat that cannot be asked now is told loud, and the reset still stands."""
        texts = core.chatbot_texts()
        name = core.helper_short_name(self.name_label.text())
        self.pass_posting('reset')
        zip_name = self.zip_name(self.passed['version']) if self.passed else ''
        self.buttons.show_pull()
        self.refresh_send_light()
        if self.asking or self.waiting_for_box or self.page_signed_out or not core.is_chat_address(self.page_address()):
            self.say(texts['pull_reset_not_asked'].format(name=name, why=texts['box_busy']))
            return
        line = texts['pull_reset_line'].format(zip=zip_name) if zip_name else texts['pull_reset_line_plain']
        self.asking = True
        self.log_line.emit(f'Reset asks the chat: {line}')
        self.type_words(line, lambda typed: self.pull_reset_typed(typed, name, zip_name))

    def pull_reset_typed(self, typed, name, zip_name):
        """The words are in the box: Enter sends them. Not typed = nothing was sent, and it is said."""
        texts = core.chatbot_texts()
        self.asking = False
        if not typed:
            self.say(texts['pull_reset_not_asked'].format(name=name, why=texts['box_busy']))
            return
        self.view.setFocus()
        self.press_enter()
        self.reply_told = None
        self.note_event('pull_reset_asked')
        self.say(texts['pull_reset_done'].format(name=name, zip=zip_name or 'none'))

    def pull_cancel_pressed(self):
        """Cancel on a lit Pull: the last way out. Nothing is sent to the chat; Pull goes grey, Push is on again, and the posting is passed over until a newer one arrives or Pull is pressed again."""
        texts = core.chatbot_texts()
        name = core.helper_short_name(self.name_label.text()) if self.helper else self.name_label.text()
        self.pass_posting('cancel')
        self.buttons.show_pull()
        self.refresh_send_light()
        self.say(texts['pull_cancel_done'].format(name=name, zip=self.zip_name(self.passed['version']) if self.passed else 'none'))

    def cancelled_unpulled(self):
        """True while a Cancel passed over a posting whose ZIP is still not pulled (the newest card still beats what is held). A pull that takes the ZIP in, or a newer posting, ends it."""
        return self.helper is not None and self.passed is not None and self.passed['kind'] == 'cancel' and self.posting_passed() and self.card_is_newer(raw=True)

    def ask_cancelled_push(self):
        """The question when Push is pressed after a Cancel: 'rebase' (the push request), 'push' (plain push, warned) or '' (closed: nothing happens). Tests replace this."""
        texts = core.chatbot_texts()
        name = core.helper_short_name(self.name_label.text())
        box = QMessageBox(self)
        box.setWindowTitle(texts['cancelled_push_title'].format(name=name))
        box.setText(texts['cancelled_push_ask'].format(name=name))
        yes = box.addButton(texts['cancelled_push_yes'], QMessageBox.AcceptRole)
        no = box.addButton(texts['cancelled_push_no'], QMessageBox.DestructiveRole)
        box.exec()
        return {yes: 'rebase', no: 'push'}.get(box.clickedButton(), '')

    def ask_reset(self, name, items):
        """True = reset. The guard says exactly what is deleted. Tests replace this."""
        texts = core.chatbot_texts()
        return QMessageBox.question(self, texts['reset_title'].format(name=name), texts['reset_helper_ask' if self.helper else 'reset_ask'].format(name=name, items='; '.join(items))) == QMessageBox.Yes

    def view_changed_files(self):
        """The list of files the chat is behind in, in the code window (the right-click View files)."""
        rows = core.changed_rows(self.project, self.helper, self.page_address())
        if not rows:
            self.say('Nothing differs from what your chatbot holds.')
            return
        self.changed_files.emit(rows)

    # ---- a helper's own toolbar (Z 2.19.92) ----------------------------------------------------------------------------
    def make_helper_bar(self):
        """The helper's set, in the order of the main bar (Z 2.19.94): [Chatbot v] name | Get handoff | Build handoff | Send ZIP | Send handoff | Update helper (only when behind) ... Pause.
        The primary's Get ZIP, Build ZIP and Update core are not on it, and neither are Auto install and Auto send (Send ZIP and Send handoff always press Enter on a helper)."""
        self.handoff_button.setText(HELPER_HANDOFF_LABEL)
        self.update_button.setText(HELPER_UPDATE_LABEL)
        self.update_button.setToolTip(HELPER_UPDATE_TIP)
        self.update_button.setIcon(QIcon(str(core.system_picture('send_zip.svg'))))        # Z 2.19.112: Update helper SENDS the project up to the chat: the Z with the up arrow, as Send ZIP has
        self.update_hint.set_reason('')
        self.bar.add_widget(self.name_label)
        self.bar.add_gap()
        for button in self.bar_buttons[:3]:                            # Z 2.19.113: the same three building buttons as the main bar, in the same order and gaps
            self.bar.add_button(button)
            if button is not self.send_button:
                self.bar.add_gap(8)
        self.update_button.hide()                                      # Z 2.19.114: Update helper is gone: Push ZIP (Push request while behind) carries the light and the bubble
        self.bar.add_stretch()
        self.bar.add_button(self.handoff_button)                       # Z 2.19.103: the one HANDOFF button (Get / Transmit), centered between Send ZIP and Pause
        self.bar.add_gap(8)
        self.bar.add_button(self.helpers_button)                       # Z 2.19.105: the Helpers list is on a helper's bar too (the same button)
        self.bar.add_stretch()
        self.bar.add_widget(self.muted_label)
        self.bar.add_widget(self.mic_muted_label)
        self.bar.add_widget(self.pause_button)
        self.build_handoff_button.hide()                               # Z 2.19.103: Build handoff and Send handoff are the one button now
        self.send_handoff_button.hide()
        self.apply_bar_look()

    def helper_name(self):
        """The name this helper has now (its record's); the main chat has none."""
        if not self.helper:
            return ''
        return core.helper_full_name((core.helper_record(self.project, self.helper) or {}).get('name', core.HELPER_DEFAULT_NAME))

    def set_helper_name(self, text):
        """The tab was renamed: the bar says the new name too."""
        self.name_label.setText(core.helper_short_name(text))     # Z 2.19.114: the short name, no Chatbot in front (the tab says it)

    def show_version_strip(self):
        """The helper's version bar says the same words as the bubble's first line (core.helper_version_lines), from the same record. Called with the push light: no timer."""
        if not self.helper:
            return
        name = core.helper_short_name(self.name_label.text())
        self.version_strip.setText(core.helper_version_lines(name, core.helper_branch_version(self.project, self.helper, self.page_address()), core.read_version(self.project))[0])

    def apply_bar_look(self):
        """The helper's bar takes its tab's colour (Z 2.19.94 experiment); the name is bold and bigger, in the tab's text colour. Primary: the grey bar as it was."""
        if not self.helper or self.look is None:
            return
        background, text = self.look
        self.bar.setStyleSheet(f'QWidget#chatbar {{ background: {background}; }}')
        self.name_label.setStyleSheet(f'QLabel#helpername {{ color: {text}; font-weight: bold; font-size: 16px; padding: 0 6px; background: transparent; }}')
        shade = QColor(background).darker(125).name()                        # Z 2.19.126.17: the version bar is the tab's colour family, one shade deeper
        self.version_strip.setStyleSheet(f'QLabel#versionstrip {{ background: {shade}; color: {text}; font-size: 12px; padding: 1px 8px; }}')

    def show_pause(self):
        """Pause shows two bars (press = pause); after a press it shows Play (press = play)."""
        self.pause_button.setIcon(PausePicture.icon(self.paused))
        self.pause_tip.set_reason(PLAY_TIP if self.paused else PAUSE_TIP)

    def pause_pressed(self):
        """Pause / Play: types the one word into the page's box and presses Enter (the chat itself stops or starts talking). The button flips only when the word was typed."""
        other = HOLD.other(id(self))
        if other:                                              # Z 2.20.25.29 (Luis): only the window that muted owns the mute: this press does nothing and says so
            self.say(core.chatbot_texts()['mute_held_line'].format(name=other))
            return
        if self.paused:
            self.sound_back()                                  # Z 2.19.97: Play ALWAYS gives the sound back (what Pause muted), whether or not the word can be typed
            self.mic_back()                                    # Z 2.19.101: and the microphone, even when the sound's restore failed
            word = core.play_word(self.url)
        else:
            word = PAUSE_WORD
        self.type_words(word, self.pause_typed)

    def pause_typed(self, typed):
        if not typed:
            self.typing_failed()                               # nothing was typed: nothing changes (Pause does not mute; Play already gave the sound back)
            return
        self.view.setFocus()
        self.press_enter()
        self.paused = not self.paused
        self.show_pause()
        word = PAUSE_WORD if self.paused else core.play_word(self.url)
        self.write_clue('pause' if self.paused else 'play', ['found the message box', 'focused it', f'typed "{word}"', 'pressed Enter'])
        self.say(f'Paused: "{word}" was sent to the chat.' if self.paused else f'Playing: "{word}" was sent to the chat.')
        if self.paused:
            HOLD.take(id(self), self.bubble_name())
            self.mute_for_pause()
            self.mute_mic_for_pause()
        else:
            HOLD.release(id(self))                                 # Z 2.20.25.29: Play gave the mute back: the next window may take it
        self.show_muted()

    def mute_mic_for_pause(self):
        """Z 2.19.101: Pause also mutes the microphone (the chat must not hear who walked in). Its own try: a failure of the sound's mute never stops this one, and the reverse."""
        self.page.runJavaScript(MIC_OFF_SCRIPT, lambda count: self.say(f'The chat page\'s own microphone streams silenced: {count} (-1 = the page has no hook).'))       # Z 2.19.103
        texts = core.chatbot_texts()
        try:
            result = MIC_MUTER.mute()
        except Exception as error:
            self.say(f"{texts['mic_mute_failed']} {error}")
            return
        if result == 'unavailable':
            self.say(texts['mic_mute_unavailable'])
        self.show_muted()
        if result == 'muted':
            self.main.show_toast(texts['mic_muted_toast'])

    def mute_for_pause(self):
        """Z 2.19.95: Pause also mutes the computer's sound, Play gives it back, only when Pause was what muted it. Where there is no way to mute the words say so (the chat word was sent anyway).
        A failure of the mute itself is told loudly, never swallowed."""
        texts = core.chatbot_texts()
        try:
            result = MUTER.mute()
        except Exception as error:
            self.say(f"{texts['mute_failed']} {error}")
            return
        if result == 'unavailable':
            self.say(texts['mute_unavailable'])
        self.show_muted()
        if result == 'muted':
            self.main.show_toast(texts['muted_toast'])

    def sound_back(self):
        """Play: the sound Pause muted comes back (a sound that was muted before Pause stays as it was), the MUTED word goes, a toast says so."""
        texts = core.chatbot_texts()
        try:
            result = MUTER.restore()
        except Exception as error:
            self.say(f"{texts['mute_failed']} {error}")
            return
        self.show_muted()
        if result == 'restored':
            self.main.show_toast(texts['unmuted_toast'])

    def mic_back(self):
        """Play: the microphone Pause muted comes back (one that was muted before Pause stays as it was), MIC MUTED goes, a toast says so. Never stopped by the sound's restore failing."""
        self.page.runJavaScript(MIC_ON_SCRIPT, lambda count: self.say(f'The chat page\'s own microphone streams back on: {count} (-1 = the page has no hook).'))       # Z 2.19.103
        texts = core.chatbot_texts()
        try:
            result = MIC_MUTER.restore()
        except Exception as error:
            self.say(f"{texts['mic_mute_failed']} {error}")
            return
        self.show_muted()
        if result == 'restored':
            self.main.show_toast(texts['mic_unmuted_toast'])

    def show_muted(self):
        """The MUTED and MIC MUTED words beside the button: each shown exactly while Pause has muted its device. Z 2.20.25.29: a window that is NOT the owner of the mute shows the same red words (the microphone IS muted)
        and its Pause button is grey with a bubble naming the owner (state only: Play of the owner brings it back; no event but a press or a focus reads this)."""
        other = HOLD.other(id(self))
        self.muted_label.setVisible(bool(MUTER.we_muted) or bool(other and MUTER.we_muted))
        self.mic_muted_label.setVisible(bool(MIC_MUTER.we_muted))
        self.pause_button.setEnabled(not other)
        if other:
            self.pause_tip.set_reason(core.chatbot_texts()['mute_held_tip'].format(name=other))
        else:
            self.show_pause()

    def focus_moved(self, old, new):
        """Z 2.20.25.29 (Luis): when this chat window gets the focus it reads the mute (an event, no timer): the red look and a grey Pause when another window holds it, the plain look when nobody does."""
        if new is not None and (new is self or self.isAncestorOf(new)):
            self.show_muted()

    def apply_look(self):
        """The tab's color pair (set once, in TabColored): a helper's bar takes it."""
        self.apply_bar_look()

    def build_handoff(self):
        """Build handoff: the request to write the handoff goes into this helper's box and Enter is pressed."""
        self.type_words(BUILD_HANDOFF_TEXT, self.build_handoff_typed)

    def build_handoff_typed(self, typed):
        if not typed:
            self.typing_failed()
            return
        self.view.setFocus()
        self.press_enter()
        self.write_clue('build_handoff', ['found the message box', 'focused it', 'typed the request for a handoff', 'pressed Enter'])
        self.say('The request for a handoff was sent to this helper chat. When its card shows, Get handoff turns yellow.')

    def send_handoff(self):
        """Send handoff: the file taken from this helper goes to the PRIMARY chat (the owner attaches it there). Nothing waiting = a short toast."""
        waiting = core.handoff_pending(self.project, self.helper)
        if waiting is None:
            self.say(NO_HELPER_HANDOFF)
            return
        self.say(f'Transmitting {waiting.name} to {core.helper_short_name(core.primary_name(self.project))}')
        self.handoff_to_primary.emit(self, waiting)

    def handoff_sent(self, path):
        """The primary took the file: this helper's handoff is done (the file stays in downloads\\handoffs)."""
        self.handoff_done(f'Handoff {path.name} was given to the main chat.')

    def refresh_core_state(self):
        if self.helper:
            return self.refresh_helper_update()
        return self.refresh_primary_core_state()

    def refresh_helper_update(self):
        """Update helper: not shown until this helper chat is behind (it has been sent something before), then lit; a press sends the changes to this helper only."""
        behind = self.push_behind()
        late = not behind['cold'] and (bool(behind['core']) or core.anything_changed(behind))
        self.update_button.setProperty('behind', 'true' if late else 'false')
        self.update_button.style().unpolish(self.update_button)
        self.update_button.style().polish(self.update_button)
        self.update_button.updateGeometry()
        self.update_button.setVisible(False)                       # Z 2.19.114: never shown; the send button says it
        self.refresh_send_light()                                  # Z 2.19.124.1: the word on the button is set there, from the one gate
        return late

    def refresh_primary_core_state(self):
        """Update core is yellow while this project's core copy is not the installed Zygote's version (the same check that offers the update when a project opens)."""
        behind = self.project != core.ZYGOTE_ROOT and core.core_version(self.project) != core.installed_version()
        if self.was_behind and not behind:
            self.main.show_toast(core.chatbot_texts()['updated_ready'].format(version=core.installed_version()))     # Z 2.19.97: the install is confirmed, the yellow clears
        self.was_behind = behind
        self.update_button.setProperty('behind', 'true' if behind else 'false')
        self.update_button.style().unpolish(self.update_button)
        self.update_button.style().polish(self.update_button)
        self.update_button.updateGeometry()                        # the yellow style is bold, so wider: the bar lays the button out again (it kept the width of the plain text and cut the first letter)
        self.update_hint.set_reason('')       # Z 2.19.112: the button is not on this bar any more
        self.main.refresh_core_header()                           # Z 2.19.112: the header's Update to button shows while the core is behind (Project > Update project's core is always there)
        self.refresh_send_light()                                  # the chat's core may now differ from the project's (or no longer)
        return behind

    def page_address(self):
        """Z 2.19.121: the address of the page as it is now (what the send record is kept under); the saved chat address when the page has none yet."""
        shown = self.view.url().toString() if self.view is not None and not self.view.url().isEmpty() else ''
        return shown or self.url or ''

    def page_read_for_light(self, summary):
        self.buttons.page_read(summary)                          # Z 2.19.125: the buttons' owner

    def bubble_name(self):
        """Z 2.19.109: the name the Send ZIP bubble uses for this chat: a helper's own name, the main's chatbot name."""
        return core.helper_short_name(self.helper_name()) if self.helper else core.helper_short_name(core.primary_name(self.project))      # Z 2.19.124.3: the chat's own name (Main), never the company's

    def refresh_send_light(self):
        """Z 2.19.125: the push button is the buttons' owner's (ChatButtons); this name stays for the callers (the watcher, the window coming back, an install, an Update core, a send)."""
        self.buttons.show_push()

    def push_behind(self):
        return self.buttons.behind()

    def send_label(self, behind, no_zip=False):
        return self.buttons.label(behind, no_zip)

    def rebase_bubble(self):
        """The words of the Push request bubble while one is in progress: the stage (number of 4 and what it is doing), the conflicts waiting, and the right-click hint. '' when none is."""
        found = rebase.state(self.project, self.helper)
        if found is None:
            return ''
        texts = core.chatbot_texts()
        lines = [texts['rebase_bubble_lead'], texts['rebase_bubble_stage'].format(number=rebase.stage_number(found['stage']), stage=texts['rebase_stage_' + self.push_phase()])]
        if found['conflicts']:
            lines.append(texts['rebase_bubble_conflicts'].format(count=len([one for one in found['conflicts'] if found['choices'].get(one) not in (rebase.MAIN, rebase.BRANCH)])))
        lines.append(texts['rebase_bubble_hint'])
        return '\n'.join(lines)

    def update_pressed(self):
        """Update core: the SAME single path as Project > Update project's core (same question, same toasts, the core version named). Nothing is sent: sending is Send ZIP's."""
        if self.helper:
            self.send_zip()                                     # Update helper: the changes go to this helper only
            return
        self.main.update_core()
        self.refresh_core_state()

    def start(self):
        """Load the chat page (after the owner has connected `heard`, so the first messages are heard). No address yet: the black page with its one button shows instead."""
        if not self.url:
            self.say('no chat address is ticked yet. Click the message in the Chatbot tab to choose one.')
            return
        self.say(f'Opened {self.url}')
        self.view.setZoomFactor(self.saved_zoom)
        self.show_loading()                                      # Z 2.19.126.75: BEFORE the load: a frozen window cannot paint it later
        self.view.load(QUrl(self.url))

    # ---- what Zygote hears and says ---------------------------------------------------------------------------------
    def say(self, text):
        """Tell the owner (a toast and a Log line). The bar itself shows no text."""
        self.heard.emit(text)

    # ---- Send ZIP -------------------------------------------------------------------------------------------------------
    def send_zip(self):
        """Send ZIP: the press goes to the buttons' owner (ChatButtons.press_push), which routes it: the push request, or push_zip. Z 2.19.112: a second press while a send is in progress does nothing."""
        self.buttons.press_push()

    def push_zip(self, again):
        """The one path that sends the project to the chat (Introduce, Ask ZIP and Push ZIP are this): the last ZIP is used only when nothing in the project is newer than it; otherwise a fresh one is made first.
        Z 2.19.80: the line is typed, then the ZIP is put into the page's file input, and only when the page shows the ZIP does Enter get pressed (Auto send)."""
        if getattr(self, 'push_working', False):
            return                                            # Z 2.20.25.27 (Luis): a second press while the first is still making and giving its ZIP does nothing (a double press sent two ZIPs)
        self.push_working = True
        self.send_splash = busy_create.BusySplash(core.ui_texts()['sending_busy'])         # Z 2.20.25.29 (Luis): the "Working on your project" box stands for the WHOLE send (making the ZIP, typing, giving it to the page), not only the encoding; it closes when the page has the ZIP or the send ends
        self.send_splash.show()
        QApplication.processEvents()
        try:
            self.push_zip_work(again)
        finally:
            self.push_working = False
            if self.sending is None:
                self.close_send_splash()

    def close_send_splash(self):
        """The one place the send's busy box goes (the page has the ZIP, the send ended, or it never started)."""
        splash = getattr(self, 'send_splash', None)
        self.send_splash = None
        if splash is not None:
            splash.close()

    def push_zip_work(self, again):
        path = core.last_zip(self.project)
        if path is None or core.zip_is_stale(self.project):
            path = self.main.make_zip_quiet()
        behind = self.push_behind()
        if core.send_flavor(behind, self.page_address(), self.page_state) == 'ask':                  # Z 2.19.124.1: the chat has no record but may know the project: the ZIP goes with the question
            words = core.ask_words(self.project, self.helper)
        else:
            words = core.helper_line(self.project, self.helper, again, behind) if self.helper else core.send_words(self.project, behind, None, again)
            if behind.get('base_missing'):
                words = core.chatbot_texts()['repair_note'].format(name=self.bubble_name()) + ' ' + words      # Z 2.19.126.37: the chat is told this send repairs Zygote's saved copy
            elif behind['cold'] is False:                                            # Z 2.19.124.3: the chat has had a ZIP: the line begins by saying what this send is
                words = core.chatbot_texts()['push_again_note' if again else 'push_note'] + ' ' + words
        self.send_file(path, words)

    @property
    def sending(self):
        return self.sending_path

    @sending.setter
    def sending(self, path):
        """Z 2.19.126.48: the one place a send ends is `sending` becoming None: the Push CORE toast goes with it."""
        self.sending_path = path
        if path is None:
            self.end_core_toast()
            self.close_send_splash()

    def show_core_toast(self):
        """Z 2.19.126.48 (pin 1655): 'Please wait, loading core' over the window the chat is in, held (no clock) until the send ends or is cancelled. Called at the press and again at every press while the send is not over: it only
        shows the toast again."""
        self.core_toast = True
        self.main.show_toast(core.chatbot_texts()['core_wait_toast'], hold=True, over=self.window())

    def end_core_toast(self):
        if self.core_toast:
            self.core_toast = False
            self.main.close_toast()

    def cancel_send(self):
        """Z 2.19.126.48: the way out of a send that is stuck (right-click on the push button while a send is not over): the send ends here, the wait toast goes, the words that wait for the page's box are dropped. The copy staged for
        this send (LAST_SENT_PENDING.zip) is never made the saved copy: only a confirmed send does that, so nothing is recorded as sent."""
        name = self.sending.name if self.sending is not None else ''
        self.waiting_for_box = False
        self.after_typing = None
        self.once_send = False
        self.rebase_sending = False
        self.zip_given = True                                 # the state before any press
        self.sending = None
        self.refresh_send_light()
        self.say(core.chatbot_texts()['send_cancelled'].format(name=name))

    def send_is_repeat(self):
        return self.buttons.is_repeat()

    def ask_resend(self):
        """The question before a repeated send: True = send it again. Tests replace this."""
        texts = core.chatbot_texts()
        box = QMessageBox(self)
        box.setWindowTitle(texts['resend_title'])
        box.setText(texts['resend_ask'])
        again = box.addButton(texts['resend_yes'], QMessageBox.AcceptRole)
        box.addButton(texts['resend_no'], QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is again

    def ask_grey(self, which):
        """Z 2.19.125.1: the one question before a press on a GREY Push or Pull button ('push' or 'pull'): OK = go on. The words name the helper (or the chat for Main). Tests replace this."""
        texts = core.chatbot_texts()
        box = QMessageBox(self)
        box.setWindowTitle(texts[f'grey_{which}_title'])
        box.setText(texts[f'grey_{which}_ask_' + ('helper' if self.helper else 'main')].format(name=self.bubble_name()))
        ok = box.addButton(texts['grey_ok'], QMessageBox.AcceptRole)
        box.addButton(texts['grey_cancel'], QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is ok

    def push_core(self):
        """Z 2.19.126.35, Push CORE: gives the chat the project's core and NOTHING else. The ZIP is made by core.make_core_zip (only names under .zygote/core can get in; nothing but the ZIP is written) and goes
        through the one send path (send_file) like every other ZIP, for Main and every helper. The chat's saved copy becomes its old copy with only the core replaced (LastSent.stage_core), when the send is confirmed."""
        texts = core.chatbot_texts()
        self.show_core_toast()                              # Z 2.19.126.48: the toast shows first (painted at once), then the core ZIP is made
        try:
            names = core.make_core_zip(self.project)
        except core.ZygoteError as problem:
            self.end_core_toast()
            self.say(str(problem))
            return
        self.zip_given = False
        self.rebase_sending = False
        words = core.bootstrap_words(self.project) + ' ' + texts['core_push_note'] + ' ' + texts['core_push_line']
        if self.send_file(core.core_zip_path(self.project), words, core_only=True):
            self.say(texts['core_push_sent_line'].format(name=self.bubble_name(), count=len(names)))
        else:
            self.end_core_toast()

    def send_file(self, path, words, core_only=False):
        """The one place a ZIP and its line go to the chat (Send ZIP and the push request both end here). Z 2.19.126.34: the send is GATED: a proven copy of the ZIP is saved first (LAST_SENT_PENDING.zip, checked
        against the original); when that fails nothing is attached and the reason is said. The copy becomes LAST_SENT.zip only when the send is confirmed (keep_sent)."""
        self.last = core.last_sent(self.project, self.helper)
        try:
            if core_only:
                self.last.stage_core(path)                  # Z 2.19.126.35: the copy kept is the old copy with only its core replaced
            else:
                self.last.stage(path)
        except core.ZygoteError as problem:
            self.sending = None
            self.once_send = False
            self.rebase_sending = False                         # a push request stays saved at its push stage: Continue tries again
            self.say(str(problem))
            self.refresh_send_light()
            return False
        self.sending = path
        self.sent_path = path
        self.incoming_after = (not core_only) and not self.helper          # Z 2.20.25.27: the main chat's project ZIP is followed by the incoming source bundle (when one waits)
        code = core.new_send_code()                           # Z 2.19.117: this send's code goes in the ZIP's name; the page's card for the returned ZIP is found by it (then the name confirms)
        core.set_sent_code(self.project, code, self.helper)
        self.sending_name = core.coded_name(path.name, code)
        self.page.runJavaScript(f'window.__zygoteCode = {json.dumps(code)};')
        self.log_line.emit(f'Send ZIP name: {self.sending_name}')
        self.page.arm(path)                                   # the page's own chooser, if it opens one, still gets this ZIP
        self.log_line.emit(f'Send ZIP line: {words}')      # 83: the exact line that is typed goes in the Zygote log (one line per send), so what the chat was told can be checked
        self.type_words(words, self.bootstrap_typed)      # the line says why this ZIP comes: a cold start, the core, the files
        return True

    # ---- the push request (Z 2.19.116) -------------------------------------------------------------------------------------
    def push_request_due(self):
        return self.buttons.request_due()

    def push_request_pressed(self):
        """The button: a push request in progress continues; a new one asks first (what it does, in plain words) and then starts."""
        if rebase.state(self.project, self.helper) is not None:
            self.rebase_continue()
            return
        if core.request_declined(self.project, self.helper, self.page_cards or self.journal_versions):
            self.say(core.chatbot_texts()['rebase_declined'].format(name=core.helper_short_name(self.name_label.text())))
            return
        if not self.buttons.request_due():                                      # Z 2.19.126.7: a finished push is never merged again: nothing changed since the merged ZIP was given
            self.say(core.chatbot_texts()['rebase_nothing_changed'].format(name=core.helper_short_name(self.name_label.text())))
            return
        if not self.ask_push_request():
            self.say(core.chatbot_texts()['rebase_cancelled'])
            return
        self.main.show_click_toast(core.chatbot_texts()['push_request_started'], self.window())      # Z 2.19.126.91 (Luis): a press is never silent: a delayed Push request must not look like nothing happened
        self.save_stage('pull')
        self.rebase_step()

    def ask_push_request(self):
        """The dialog before a push request starts: True = start. Tests replace this."""
        texts = core.chatbot_texts()
        box = QMessageBox(self)
        box.setWindowTitle(texts['rebase_title'])
        box.setText(texts['rebase_ask'].format(name=self.name_label.text()))
        start = box.addButton(texts['rebase_start'], QMessageBox.AcceptRole)
        box.addButton(texts['rebase_cancel'], QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is start

    def rebase_continue(self):
        """Right-click > Continue (and a press while one is in progress): the saved stage goes on from where it stopped."""
        if rebase.state(self.project, self.helper) is None:
            return
        if self.sending is not None and not self.zip_given:
            self.say(core.chatbot_texts()['rebase_busy'])
            return
        self.rebase_step()

    def save_stage(self, *arguments):
        """The ONE place the panel saves a push request's stage (Z 2.19.126.5): saved, then the push button shows its word (Pulling..., Merging..., ...)."""
        rebase.save_state(self.project, self.helper, *arguments)
        self.refresh_send_light()

    def rebase_step(self):
        """Run the saved stage. A stage that waits for the page (the pull) is taken up again by the event that ends it (download_finished); a stage that waits for the person (the resolver) stays saved."""
        found = rebase.state(self.project, self.helper)
        if found is None:
            return
        texts = core.chatbot_texts()
        if found['stage'] == 'pull':
            if self.card_is_newer():                                           # the pull is lit: pull first (the download ends in download_finished, which comes back here)
                self.say(texts['rebase_pulling'])
                self.get_pressed(True)
                return
            self.save_stage('merge')
            found = rebase.state(self.project, self.helper)
        if found['stage'] == 'merge':
            if self.merge_view is not None:                                    # Z 2.19.126.31: the window of nothing-to-merge is open: it comes forward (closing it takes the request on)
                self.merge_view.raise_()
                self.merge_view.activateWindow()
                return
            self.merge_seen = False                                            # Z 2.19.126.30: a new merge: its window opens again
            branch = core.branch_zip(self.project, self.helper)
            if not branch.is_file():
                self.say(texts['rebase_no_branch'].format(name=self.name_label.text()))
                self.show_nothing_to_merge()
                return
            try:
                result = rebase.plan(self.project, self.helper, branch)
            except core.ZygoteError as problem:                                # Z 2.19.126.49: a file called BRANCH.zip that is not a build ZIP (a leftover) is said loud, put in the recycle bin and the request ends: the button is never left stuck on Merging
                self.branch_unreadable(branch, problem)
                return
            if result['stale']:                                                # Z 2.19.126.15: a ZIP left from before the last send holds none of the chat's work: nothing to merge, the push goes on
                self.say(texts['rebase_branch_stale'].format(name=self.name_label.text(), branch=result['version'], sent=result['sent_core']))
                self.show_nothing_to_merge()
                return
            if result['no_record']:                                            # Z 2.19.126.16: nothing was ever recorded as sent: with no base every file that differs would look like the chat's work. Said loud, nothing changed.
                self.say(texts['rebase_no_record'].format(name=core.helper_short_name(self.name_label.text())))
                rebase.clear_state(self.project, self.helper)
                self.refresh_send_light()
                return
            self.log_line.emit(texts['rebase_versions_line'].format(main=result['main_version'], name=core.helper_short_name(self.name_label.text()), branch=result['version'], base=result['base_core'] or '?', source=result['base_source']))
            if result['branch_older']:                                          # Z 2.19.126.27: the branch is older than Main: said before the merge
                self.say(texts['rebase_branch_older'].format(name=core.helper_short_name(self.name_label.text()), branch=result['version'], main=result['main_version'], base=result['base_core'] or '?'))
            self.log_line.emit(texts['rebase_merged'].format(taken=len(result['take']), kept=len(result['keep']), same=result['same'], conflicts=len(result['conflicts'])))
            if result['base_core'] is not None:                                # Z 2.19.126.13: say which send the merge used as the common base
                self.log_line.emit(texts['rebase_base_line'].format(core=result['base_core'], differing=result['base_differing']))
            self.save_stage('resolve' if result['conflicts'] else 'test', result['conflicts'], None, result['take'], result['keep'], result['cluster'])
            found = rebase.state(self.project, self.helper)
        if found['stage'] == 'resolve':
            self.rebase_resolve()
            return
        if found['stage'] == 'test':
            self.rebase_test()
            return
        if found['stage'] == 'push':
            self.rebase_push()

    def branch_unreadable(self, branch, problem):
        """Z 2.19.126.49: the saved branch copy cannot be read (not a build ZIP, damaged). It is not the chat's work, so it goes to the project's recycle bin (nothing is deleted), the push request ends and the
        buttons go back to what they were: a next push request finds no branch and says so, the way a chat that returned nothing does."""
        slot = core.trash_path(self.project, branch, leftover=True)
        rebase.clear_state(self.project, self.helper)
        self.say(core.chatbot_texts()['rebase_branch_unreadable'].format(name=core.helper_short_name(self.name_label.text()), problem=str(problem), slot=slot.name))
        self.refresh_send_light()

    def rebase_resolve(self):
        """The resolver: opened as a window that stays beside the rest of Zygote (not modal). Confirm saves the choices and the push goes on (resolver_answered); Not now leaves the push request saved at this
        stage (resolver_left; right-click > Resolve conflicts). While it is open Pull, Build and Push are off (ChatButtons.lock)."""
        found = rebase.state(self.project, self.helper)
        if found is None or not found['conflicts']:
            return
        if self.resolver is not None:                                            # one window per push request: a second ask brings it forward
            self.resolver.raise_()
            self.resolver.activateWindow()
            return
        self.resolver = self.open_resolver(found['conflicts'], found['choices'], {'main': found.get('keep') or [], 'branch': found.get('take') or [], 'cluster': found.get('cluster') or []})
        self.resolver.answered.connect(self.resolver_answered)
        self.resolver.left.connect(self.resolver_left)
        self.buttons.lock(True)
        self.resolver.show()

    def open_resolver(self, conflicts, choices, contributions):
        """The window itself (tests replace this)."""
        return ResolverDialog(self.name_label.text(), conflicts, self, choices, contributions)

    def resolver_closed(self):
        self.resolver = None
        self.buttons.lock(False)

    def resolver_answered(self, choices):
        """Confirm: the choices are saved and the push goes on."""
        found = rebase.state(self.project, self.helper)
        self.resolver_closed()
        if found is None:
            return
        self.save_stage('test', found['conflicts'], choices, found.get('take'), found.get('keep'), found.get('cluster'))
        self.rebase_test()

    def resolver_left(self):
        """Not now (or the window was closed): the push request stays saved at the resolve stage."""
        found = rebase.state(self.project, self.helper)
        self.resolver_closed()
        if found is not None:
            self.say(core.chatbot_texts()['rebase_waiting_resolve'].format(count=len(found['conflicts'])))
        self.refresh_send_light()

    def rebase_push(self):
        """The last stage: the merged ZIP is built (the losers go to the recycle bin) and given to the chat. The saved state ends when the page took the ZIP (attach_done)."""
        found = rebase.state(self.project, self.helper)
        texts = core.chatbot_texts()
        if self.sending is not None and not self.zip_given:
            self.say(texts['rebase_busy'])
            return
        if not self.zip_permitted():
            return
        branch = core.branch_zip(self.project, self.helper)
        if branch.is_file():
            if self.merge_report is not None and rebase.merged_zip(self.project, self.helper).is_file():        # Z 2.19.126.4: the test stage built it: that same ZIP is what goes
                report = self.merge_report
            else:
                try:
                    report = rebase.build(self.project, self.helper, branch, found['choices'])
                except core.ZygoteError as problem:
                    self.say(str(problem))
                    return
                self.merge_report = report
                self.journal_merge(report, found['choices'])
            path, words = report['path'], core.helper_line(self.project, self.helper) + ' ' + texts['rebase_line']
        else:
            self.merge_report = {'taken': [], 'kept': [], 'conflicts': [], 'binned': []}
            path = core.last_zip(self.project)
            if path is None or core.zip_is_stale(self.project):
                path = self.main.make_zip_quiet()
            words = core.helper_line(self.project, self.helper)
        self.zip_given = False
        self.rebase_sending = True
        self.send_file(path, words)

    # ---- the test stage (Z 2.19.126.4) ---------------------------------------------------------------------------------------
    def rebase_test(self):
        """The stage between the merge and the push: the merged ZIP is built (once) and unpacked into the helper's test folder, and the run bar opens. The request stays saved at this stage until Approve (the push goes on),
        Delete (the test files go, the request stays) or Abort. Closing the bar leaves it here: Continue brings the bar back."""
        found = rebase.state(self.project, self.helper)
        if found is None:
            return
        if self.run_bar is not None:
            self.run_bar.raise_()
            self.run_bar.activateWindow()
            return
        if self.merge_view is not None:
            self.merge_view.raise_()
            self.merge_view.activateWindow()
            return
        branch = core.branch_zip(self.project, self.helper)
        if not branch.is_file():
            self.save_stage('push')
            self.rebase_push()
            return
        if not self.merge_seen:                                                 # Z 2.19.126.30: the merge is SHOWN first (read-only); closing that window opens the review bar
            self.show_merge_view(found)
            return
        self.open_review_bar()

    def open_review_bar(self):
        """The run bar of the review (Run, Stop, Review merge, Send log, Approve)."""
        self.run_bar = self.open_run_bar()
        self.run_bar.run_pressed.connect(self.test_run_pressed)
        self.run_bar.stop_pressed.connect(self.test_stop_pressed)
        self.run_bar.log_pressed.connect(self.test_log_pressed)
        self.run_bar.approve_pressed.connect(self.test_approve_pressed)
        self.run_bar.merge_pressed.connect(self.review_merge_pressed)
        self.run_bar.closed.connect(self.test_bar_closed)
        self.say(core.chatbot_texts()['rebase_waiting_test'])
        self.run_bar.show()
        self.refresh_send_light()

    def build_merge(self, found):
        """The merged ZIP, built once per request (the review and the push use this same one)."""
        branch = core.branch_zip(self.project, self.helper)
        if self.merge_report is None or not rebase.merged_zip(self.project, self.helper).is_file():
            report = rebase.build(self.project, self.helper, branch, found['choices'])
            self.merge_report = report
            self.journal_merge(report, found['choices'])

    def show_merge_view(self, found):
        """Z 2.19.126.30: the read-only merge window: what the merge brings in from each side. Not modal. Closing it (its button, the X) takes the request on to the review."""
        try:
            self.build_merge(found)
        except core.ZygoteError as problem:
            self.say(str(problem))
            return
        self.merge_files = None
        self.merge_view = self.open_merge_view(self.merge_report, found['choices'] or {})
        self.merge_view.finished_viewing.connect(self.merge_view_closed)
        self.merge_seen = True
        self.say(core.chatbot_texts()['merge_view_opened'])
        self.merge_view.show()
        self.refresh_send_light()

    def show_nothing_to_merge(self):
        """Z 2.19.126.31: the helper returned nothing (no branch ZIP, or one older than what it was sent): the merge window still opens, green Merging, and says so. Closing it pushes Main's copy to the helper:
        there is nothing to review, so there are no tests and no Approve. The loop never skips a stop."""
        self.merge_nothing = True
        self.merge_view = self.open_merge_view({'taken': [], 'kept': [], 'conflicts': []}, {}, core.chatbot_texts()['merge_view_nothing'].format(name=core.helper_short_name(self.name_label.text())))
        self.merge_view.finished_viewing.connect(self.merge_view_closed)
        self.merge_view.show()
        self.refresh_send_light()

    def open_merge_view(self, report, choices, note=''):
        """The window itself (tests replace this)."""
        return MergeView(self.name_label.text(), report, choices, self, self.merge_diff, note)

    def merge_diff(self, rel):
        """What the merge changes in one file (the merge window asks when a row is clicked): the branch's files are read once."""
        if self.merge_files is None:
            self.merge_files = rebase.branch_files(core.branch_zip(self.project, self.helper))[0]
        return rebase.file_diff(self.project, rel, self.merge_files)

    def merge_view_closed(self):
        """The merge window was closed: the review bar opens (when it is not open already and the request is still at the review)."""
        self.merge_view = None
        found = rebase.state(self.project, self.helper)
        if self.merge_nothing:                                                  # Z 2.19.126.31: nothing was merged: Main's copy goes on to the push
            self.merge_nothing = False
            if found is not None:
                self.save_stage('push')
                self.rebase_push()
            return
        if found is not None and found['stage'] == 'test' and self.run_bar is None:
            self.open_review_bar()
        self.refresh_send_light()

    def review_merge_pressed(self):
        """Review merge (in the run bar): the merge window opens again, or comes forward."""
        found = rebase.state(self.project, self.helper)
        if found is None:
            return
        if self.merge_view is not None:
            self.merge_view.raise_()
            self.merge_view.activateWindow()
            return
        self.show_merge_view(found)

    def close_merge_view(self):
        """The merge window goes away without opening anything (Approve, Abort, Reset)."""
        view, self.merge_view = self.merge_view, None
        self.merge_nothing = False
        self.merge_seen = False
        self.merge_files = None
        if view is not None:
            view.finished_viewing.disconnect(self.merge_view_closed)
            view.close()

    def push_phase(self):
        """Z 2.19.126.30: the word and colour of the push button during a push request: the saved stage, except that the review stage is 'merge' (Merging...) while the merge window is the thing to look at. '' when no request is saved."""
        found = rebase.state(self.project, self.helper)
        if found is None:
            return ''
        if found['stage'] == 'test' and (self.merge_view is not None or not self.merge_seen):
            return 'merge'
        return found['stage']

    def open_run_bar(self):
        """The window itself (tests replace this)."""
        bar = RunBar(core.helper_short_name(self.name_label.text()), core.chat_color(self.project, self.helper), self)
        bar.set_history(core.launch_params(self.project, self.helper))        # Z 2.19.126.8: this chatbot's last launch parameters
        return bar

    def test_run_pressed(self):
        """Run builds what it needs every time: the review area must be clear (an old one is deleted only after a question; No stops the run), the merge is built, unpacked, and the merged copy starts as one
        process. Refused while the last one still runs. A run that cannot start says so in a dialog (the facts are in the run log) and Send log turns yellow."""
        texts = core.chatbot_texts()
        if self.test_run.running():
            self.run_bar.say(core.chatbot_texts()['run_bar_running'])
            return
        found = rebase.state(self.project, self.helper)
        if found is None:
            return
        if merge_test.exists(self.project, self.helper) and not self.review_unpacked:
            if not self.ask_clear_review():
                self.run_bar.say(texts['run_bar_clear_stopped'])
                return
        typed = self.run_bar.launch_text()
        try:
            extra = core.split_launch_words(typed)
            self.build_review(found)
            words = self.test_run.start(self.project, self.helper, str(bootstrap.ENV), self.test_title(), core.chat_color(self.project, self.helper) or core.CHATBAR_GREY, self.test_version(), extra)
        except core.ZygoteError as problem:
            self.run_failed(str(problem))
            return
        self.run_bar.set_history(core.remember_launch_param(self.project, self.helper, typed))      # Z 2.19.126.8: kept per chatbot, only after the launch started
        self.note_event('test_run')
        self.run_bar.say(texts['run_bar_running'])
        self.say(texts['run_bar_started'].format(words=' '.join(words)))

    def build_review(self, found):
        """The merged ZIP (built once per request) is unpacked into the review folder: the one place the review files are made."""
        self.build_merge(found)
        if not self.review_unpacked or not merge_test.exists(self.project, self.helper):
            merge_test.unpack(self.project, self.helper, rebase.merged_zip(self.project, self.helper))
            self.review_unpacked = True

    def test_title(self):
        return core.chatbot_texts()['title_of_test'].format(name=core.helper_short_name(self.name_label.text()))

    def test_version(self):
        """The version of the merged copy (the helper-tagged one the merge wrote), read from the unpacked copy."""
        root = merge_test.tree_root(self.project, self.helper)
        return (core.read_version(root) or '') if root is not None else ''

    def run_failed(self, why):
        """A run that did not start: a dialog, the words in the Log, and Send log yellow until it is pressed."""
        texts = core.chatbot_texts()
        name = core.helper_short_name(self.name_label.text())
        self.run_bar.say(why)
        self.run_bar.set_log_ready(True)
        self.say(why)
        self.tell_run_failed(texts['run_failed_title'], texts['run_failed_text'].format(why=why, name=name))

    def tell_run_failed(self, title, text):
        """The dialog of a failed run (tests replace this): belongs to the bar, so the main window stays usable."""
        box = QMessageBox(self.run_bar)
        box.setWindowTitle(title)
        box.setText(text)
        box.setWindowModality(Qt.WindowModal)
        box.exec()

    def ask_clear_review(self):
        """True = the old review files are deleted now. No stops the run. Belongs to the bar (modal to it only). Tests replace this."""
        texts = core.chatbot_texts()
        box = QMessageBox(self.run_bar)
        box.setWindowTitle(texts['rebase_title'])
        box.setText(texts['run_bar_clear_ask'])
        yes = box.addButton(texts['run_bar_clear_yes'], QMessageBox.AcceptRole)
        box.addButton(texts['run_bar_clear_no'], QMessageBox.RejectRole)
        box.setWindowModality(Qt.WindowModal)
        box.exec()
        if box.clickedButton() is not yes:
            return False
        try:
            merge_test.remove(self.project, self.helper)
        except core.ZygoteError as problem:
            self.say(str(problem))
            return False
        return True

    def test_stop_pressed(self):
        texts = core.chatbot_texts()
        if self.test_run.stop():
            self.run_bar.say(texts['run_bar_stopped'])
        else:
            code = self.test_run.exit_code()
            self.run_bar.say(texts['run_bar_ended'].format(code=code, name=core.helper_short_name(self.name_label.text())) if code is not None else texts['run_bar_ready'].format(name=core.helper_short_name(self.name_label.text())))
            if code not in (None, 0):
                self.run_bar.set_log_ready(True)

    def review_log_text(self):
        """Z 2.19.126.8: what Send log carries, in ONE file with three headed parts: the run log (the program's output), the merged copy's crash log and its Zygote log. A part that is not there says so. '' when all three are empty."""
        texts = core.chatbot_texts()
        root = merge_test.tree_root(self.project, self.helper)
        parts = [(texts['run_bar_log_head_run'], merge_test.log_path(self.project, self.helper))]
        if root is not None:
            parts += [(texts['run_bar_log_head_crash'], root / '.zygote' / 'logs' / 'zygote_error.log'), (texts['run_bar_log_head_zygote'], root / '.zygote' / 'logs' / 'zygote.log')]
        blocks, anything = [], False
        for head, path in parts:
            body = path.read_text(encoding='utf-8', errors='replace').strip() if path.is_file() else ''
            anything = anything or bool(body)
            blocks.append(f'{head}\n{body or texts["run_bar_log_empty"]}')
        return '\n\n'.join(blocks) + '\n' if anything else ''

    def test_log_pressed(self):
        """Send log to <helper>: the run log, the crash log and the Zygote log of the merged copy (program output, never chat text) go to the chat as one attached file, with one short line. Your press is the deliberate act."""
        texts = core.chatbot_texts()
        text = self.review_log_text()
        if not text:
            self.run_bar.say(texts['run_bar_no_log'])
            return
        folder = core.downloads_folder(self.project)
        folder.mkdir(parents=True, exist_ok=True)
        carrier = folder / 'merge_run.log.txt'
        carrier.write_text(text, encoding='utf-8')
        self.attach_file(carrier, texts['run_bar_log_line'], False)
        self.run_bar.set_log_ready(False)

    def test_approve_pressed(self):
        """Approve (Z 2.19.126.30): a real Yes / No. Yes: the review ends (the process is stopped), the review files are removed, both panels close and the push goes on with the SAME merged ZIP.
        No (also Esc or the X): back to reviewing, nothing stopped, nothing removed, nothing pushed. Every answer is a Log line."""
        texts = core.chatbot_texts()
        if not self.ask_approve_remove():
            self.say(texts['run_bar_approve_said_no'])
            return
        self.say(texts['run_bar_approve_said_yes'])
        self.test_run.stop()
        try:
            merge_test.remove(self.project, self.helper)
            self.say(texts['run_bar_cleanup_done'])
        except core.ZygoteError as problem:
            self.say(str(problem))
        found = rebase.state(self.project, self.helper)
        self.close_run_bar()
        self.close_merge_view()
        self.review_unpacked = False
        if found is None:
            return
        self.save_stage('push', found['conflicts'], found['choices'], found.get('take'), found.get('keep'), found.get('cluster'))
        self.rebase_push()

    def ask_approve_remove(self):
        """True = Yes (approve: push and remove the review files), False = No, Esc or the X (keep reviewing). Two buttons only. The pop-up belongs to the run bar. Tests replace this."""
        texts = core.chatbot_texts()
        box = QMessageBox(self.run_bar)
        box.setWindowTitle(texts['rebase_title'])
        box.setText(texts['run_bar_approve_ask'])
        yes = box.addButton(texts['run_bar_approve_yes'], QMessageBox.AcceptRole)
        no = box.addButton(texts['run_bar_approve_no'], QMessageBox.RejectRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.setWindowModality(Qt.WindowModal)
        box.exec()
        return box.clickedButton() is yes

    def test_bar_closed(self):
        """The bar was closed (X): the process is stopped (nothing is left running), the request stays saved at the test stage."""
        self.test_run.stop()
        self.run_bar = None
        self.refresh_send_light()

    def close_run_bar(self):
        bar, self.run_bar = self.run_bar, None
        if bar is not None:
            bar.closed.disconnect(self.test_bar_closed)
            bar.close()

    def journal_merge(self, report, choices):
        """Z 2.19.126: the helper's journal: one line per merged file in the chat's event log (who changed it, which side won). File names and words only: never the chat's text."""
        for rel in report['taken']:
            self.note_event('merge_file', file=rel, changed_by='branch', won='branch')
        for rel in report['kept']:
            self.note_event('merge_file', file=rel, changed_by='main', won='main')
        for rel in report['conflicts']:
            self.note_event('merge_file', file=rel, changed_by='both', won=choices.get(rel))

    sent_path = None
    pull_told = None                                    # Z 2.19.126.30: the last yellow Pull line told (told again only when it changes)
    held_source = ''                                    # Z 2.19.126.29: which copy the last compare used
    grey_told = None                                    # Z 2.19.126.28: the last grey-Pull line told (memory only)
    pulled_ok = False                                   # Z 2.19.126.27: the last pull installed its ZIP: the newest card is outlined in green

    last = None                                         # Z 2.19.126.34: the LastSent of the send in progress (Main and every helper: one class)
    base_pulled = False                                 # Z 2.19.126.34: the chat was pulled since its LAST_SENT.zip went missing (memory only): the lit Pull of a missing copy is then done

    def keep_sent(self):
        """Z 2.19.126.27, changed Z 2.19.126.34: next to every record of a send (Main and every helper), the proven copy made before the send becomes the chat's ONE LAST_SENT.zip (it replaces the one
        before it). Only now, when the send is confirmed. A failure is loud (the old copy is removed so it is never a base)."""
        if self.last is None:
            return
        try:
            version = self.last.promote()
        except core.ZygoteError as problem:
            self.say(str(problem))
            return
        finally:
            self.last = None
        self.base_pulled = False
        self.log_line.emit(core.chatbot_texts()['sent_copy_kept'].format(name=self.bubble_name(), zip=core.chatbot_texts()['last_sent_name'] + (f' ({version})' if version else '')))
        self.buttons.show()

    def rebase_finished(self):
        """The page took the merged ZIP: the push request is over."""
        report, self.merge_report, self.rebase_sending = self.merge_report, None, False
        rebase.clear_state(self.project, self.helper)
        self.record_when_seen = ''                                             # Z 2.19.126.7: the merged ZIP is something the person sends, never a card the chat made: the page cannot show it back, so the record is written HERE
        core.record_sent(self.project, self.helper, self.page_address())
        self.keep_sent()                                                      # the old saved ZIP is replaced by a copy of the merged ZIP just given
        self.say(core.chatbot_texts()['rebase_recorded'].format(name=core.helper_short_name(self.name_label.text())))
        self.refresh_send_light()
        self.say(core.chatbot_texts()['rebase_done'].format(taken=len(report['taken']), kept=len(report['kept']), conflicts=len(report['conflicts']), binned=len(report['binned']), name=self.name_label.text()))

    def rebase_abort(self):
        """Right-click > Abort: after a question, the saved state goes and nothing is sent. The branch ZIP stays."""
        if rebase.state(self.project, self.helper) is None:
            return
        if not self.ask_abort():
            return
        self.test_run.stop()
        self.close_run_bar()
        self.close_merge_view()
        self.merge_report = None
        self.review_unpacked = False
        try:
            merge_test.remove(self.project, self.helper)
        except core.ZygoteError as problem:
            self.say(str(problem))
        rebase.clear_state(self.project, self.helper)
        core.decline_request(self.project, self.helper, self.page_cards or self.journal_versions)      # Z 2.19.126.11: this pair (Main's version, what the chat shows) was declined: the request does not come back by itself
        self.say(core.chatbot_texts()['rebase_aborted'])
        self.refresh_send_light()

    def ask_abort(self):
        """True = abort. Z 2.19.126.7: a tick 'Don't ask again' is kept for this Zygote session only (in memory, never saved). Tests replace this."""
        if ChatbotPanel.abort_quiet:
            return True
        texts = core.chatbot_texts()
        box = QMessageBox(self)
        box.setWindowTitle(texts['rebase_title'])
        box.setText(texts['rebase_abort_ask'].format(name=self.name_label.text()))
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        tick = QCheckBox(texts['abort_quiet_label'])
        box.setCheckBox(tick)
        answer = box.exec()
        if answer == QMessageBox.Yes and tick.isChecked():
            ChatbotPanel.abort_quiet = True
        return answer == QMessageBox.Yes

    def request_menu(self):
        """[(label, method, enabled)] of the right-click menu on a helper's yellow Push request (Z 2.19.126.5): View files, Continue, Abort. Abort is shown but off while nothing is saved (there is nothing to abort).
        Continue with nothing saved starts a new push request (the same path as the button)."""
        saved = rebase.state(self.project, self.helper) is not None
        texts = core.chatbot_texts()
        return [(texts['rebase_view_files'], self.view_changed_files, True),
                (texts['rebase_continue'], self.push_request_pressed, True),
                (texts['rebase_abort'], self.rebase_abort, saved)]

    def rebase_actions(self):
        """[(label, method)] of the right-click menu while a push request is saved (Z 2.19.126.1): Continue and Abort. Continue always resumes from the saved stage (at the resolve stage it opens the resolver);
        the bubble says which stage that is."""
        found = rebase.state(self.project, self.helper)
        if found is None:
            return []
        texts = core.chatbot_texts()
        return [(texts['rebase_continue'], self.rebase_continue), (texts['rebase_abort'], self.rebase_abort)]

    def zip_permitted(self):
        """Z 2.19.108: Send ZIP asks before the first ZIP goes to a chatbot site (off until allowed): This time only (one ZIP, the tick stays off, and Return is pressed for it), Always (the site is
        allowed; the Auto send question follows on the main chat, ticked and recommended) or Cancel (nothing is sent). A site that takes no ZIP is never asked: it says so."""
        texts = core.chatbot_texts()
        if core.site_takes_zip(self.url) is False:
            self.say(texts['zip_not_taken_tip'])
            return False
        if self.page_signed_out:                                  # Z 2.20.25.5 (Luis): not signed in: the yellow PLEASE LOG IN bubble is the one message; no permission question comes before sign-in
            self.say('The page is not signed in: nothing is sent. Sign in on the page first.')
            return False
        if core.zip_allowed(self.project, self.url):
            return True
        choice = self.ask_send_zip()
        if choice == 'once':
            self.once_send = True
            return True
        if choice == 'always':
            core.set_zip_allowed(self.project, urlparse(self.url).netloc, True)
            self.show_zip_state()
            self.permission_changed.emit()
            if not self.helper:
                self.auto_install_picked = None
                core.set_auto_send_for(self.project, self.url, self.ask_auto_send())          # the company's tick takes the answer (Chatbot settings shows it)
                if self.auto_install_picked is not None:                                       # Z 2.20.25.26 (Luis, a repeat): the same question holds the Auto install tick, so it is set with Always and Chatbot settings shows it
                    core.set_chatbot_auto_install(self.project, self.auto_install_picked)
                self.permission_changed.emit()
            return True
        self.say(texts['zip_send_cancelled'])
        return False

    def ask_send_zip(self):
        """'once', 'always' or 'cancel'. Tests replace this."""
        texts = core.chatbot_texts()
        box = QMessageBox(self)
        box.setWindowTitle(texts['zip_send_title'].replace('{chatbot}', core.chatbot_name(self.url)))
        box.setText(texts['zip_send_ask'].replace('{chatbot}', core.chatbot_name(self.url)))
        once = box.addButton(texts['zip_send_once'], QMessageBox.AcceptRole)
        always = box.addButton(texts['zip_send_always'], QMessageBox.AcceptRole)
        box.addButton(texts['zip_send_cancel'], QMessageBox.RejectRole)
        box.exec()
        return {once: 'once', always: 'always'}.get(box.clickedButton(), 'cancel')

    def ask_auto_send(self):
        """After Always: ONE window with the ticks Auto send and Auto install, both ticked and marked recommended (Z 2.20.25.27: a custom window; the QMessageBox layout hack never drew the second tick).
        True = Auto send on; the Auto install answer goes to auto_install_picked. Tests replace this."""
        texts = core.chatbot_texts()
        box = AutoSendDialog(texts['zip_auto_title'], texts['zip_auto_ask'].replace('{chatbot}', self.bubble_name()), texts['zip_auto_label'], texts['zip_auto_install_label'], texts['zip_auto_footer'], self)
        box.exec()
        self.auto_install_picked = box.install
        return box.send

    def find_chat(self):
        """Right-click > Ctrl+K: find chat: a real Ctrl+K press for the page (key down, key up), where the chatbot opens its own chat finder."""
        self.view.setFocus()
        target = self.view.focusProxy() or self.view
        for kind in (QEvent.KeyPress, QEvent.KeyRelease):
            QApplication.sendEvent(target, QKeyEvent(kind, Qt.Key_K, Qt.ControlModifier, 'k'))

    def bootstrap_typed(self, typed):
        """The Send ZIP line is in the page's box. Next the ZIP goes into the page. No box = the chat is not signed in."""
        if not typed:
            self.typing_failed()                              # Z 2.19.102.1: `sending` stays while the words wait for a busy box; the final failure clears it (say_typing_failure)
            return
        if self.sending is None:
            return                                            # Z 2.19.112: nothing is being sent (the send ended): the typed words are all there is to do
        self.attach_zip(self.sending)

    def encoded(self, path):
        """The file as base64 text for the page. Z 2.20.25.27 (Luis): a big ZIP took seconds on the window's thread and froze it; the reading and encoding run on the busy splash's one thread."""
        return busy_create.run_busy(core.ui_texts()['sending_busy'], lambda: base64.b64encode(path.read_bytes()).decode('ascii'))

    def attach_zip(self, path):
        """Give the page the ZIP (base64 into the attach script), under `name` when given (the sent ZIP carries its code in the name, Z 2.19.117). The answer comes as attach_done."""
        kind = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        script = ATTACH_SCRIPT.replace('__TYPE__', json.dumps(kind)).replace('__NAME__', json.dumps((self.sending_name if path == self.sending and self.sending_name else path.name))).replace('__DATA__', json.dumps(self.encoded(path)))
        self.page.runJavaScript(script)

    def remove_log_leftovers(self):
        for name in SEND_LOG_NAMES:
            leftover = core.downloads_folder(self.project) / name
            if leftover.is_file():
                leftover.unlink()

    def attach_text(self, name, text):
        """Send log: the text goes into ONE temporary file (the name is the log's: zygote.log.txt or project.log.txt, never a version or a time) in the project's downloads folder, and that
        file is attached to the chat. No line is typed and Enter is not pressed. The file is deleted when the page has answered."""
        folder = core.downloads_folder(self.project)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_text(text, encoding='utf-8')
        self.attach_file(path, 'Project log attached' if name.startswith('project') else 'Zygote log attached', False)

    def attach_file(self, path, line, keep):
        """A file goes into the page with ONE short line and Enter (Z 2.19.92: the log and a helper's handoff). keep = the file is not deleted afterwards (a handoff stays)."""
        self.sending_log = path
        self.sending_line = line
        self.sending_keep = keep
        self.file_seen = False                                # Z 2.19.105: set when the page shows the file's name; Enter waits for it
        self.seen_waiting = None
        self.attach_zip(path)

    def log_attached(self, result):
        """The page answered the attach of a log: the temporary file goes (it was only the carrier), and one line says what happened."""
        path, self.sending_log = self.sending_log, None
        if not self.sending_keep and isinstance(path, Path):
            try:
                path.unlink()
            except OSError as error:
                self.say(f'ERROR: the temporary file {path.name} could not be deleted ({error}).')
        if result.get('attached') and isinstance(path, Path) and path.name == Path(core.PREEXISTING_REL).name:
            core.mark_incoming_sent(self.project)
        if result.get('attached') and not self.sending_line:
            self.say(f'{path.name} was attached to your chat.' + ('' if getattr(self, 'paste_enter', False) else ' Add your words and press Enter.'))
            if getattr(self, 'paste_enter', False):
                self.when_seen(self.paste_next)              # Z 2.19.111: Enter only once the page shows the file or picture (it pressed Enter at once, before the page had taken it)
            else:
                self.paste_next()
        elif result.get('attached'):
            line = self.sending_line
            self.type_words(line, lambda typed, name=path.name: self.log_line_typed(typed, name), wait=True)       # Z 2.19.91: the log goes by itself: one short line, then Enter
        else:
            self.say(f'{path.name} could not be put into the page: {result.get("inputs", 0)} file inputs found {result.get("accepts", [])}, attach-like buttons {result.get("buttons", [])}.')

    def log_line_typed(self, typed, name):
        """The short line is in the box (or not): Enter sends it with the attached log. Not typed = nothing is sent, and it is said."""
        if typed:
            self.when_seen(functools.partial(self.send_attached, name))
        else:
            self.say(f'{name} was attached to your chat but the page has no box for the line: press Enter in the chat to send it.')

    def when_seen(self, then):
        """Z 2.19.105: `then` runs once the page shows the attached file's name (an event of the page, no pause): at once when it already does, else when ZYGOTE_SEEN comes."""
        if self.file_seen:
            then()
        else:
            self.seen_waiting = then

    def send_attached(self, name):
        """The file's name shows in the page and the short line is in the box: Enter sends both."""
        self.view.setFocus()
        self.press_enter()
        self.say(f'{name} was attached to your chat and sent.')

    def attach_done(self, result):
        """The page said what it found. Attached: Enter waits for the page to show the ZIP (attach_seen) when Auto send is on. Not attached: loud, nothing is pressed, the line stays in the box."""
        if self.sending_log is not None:
            self.log_attached(result)
            return
        self.close_send_splash()                                           # Z 2.20.25.29: the page has answered: the busy box is over
        if self.sending is None:
            return                                                         # Z 2.19.126.69: the page answers once per ask; an answer nobody asked for (the picture or file it already gave) has nothing waiting for it
        self.zip_given = True
        if not result.get('attached'):
            self.page.arm(self.sending)
            self.sending = None
            self.once_send = False
            self.rebase_sending = False                                   # Z 2.19.116: a push request stays saved at its push stage: Continue tries again
            self.say(f'The ZIP could not be put into the page: {result.get("inputs", 0)} file inputs found {result.get("accepts", [])}, attach-like buttons {result.get("buttons", [])}. '
                     'The Send ZIP line is in the chat\'s box and was NOT sent: no ZIP is attached.')
            return
        self.zip_given = True
        self.page.arm(None)
        self.write_clue('send_zip', ['found the message box', 'focused it', 'typed the Send ZIP line', 'gave the ZIP to the page\'s file input'])
        self.note_event('zip_given')
        self.record_when_seen = 'sent'                                         # Z 2.19.124.3: pasted, not yet sent: the record is written when a card with this send's code shows in the conversation (card_seen), Auto send or not
        if self.rebase_sending:
            self.rebase_finished()                                            # Z 2.19.116: the merged ZIP is in the page: the push request is over
        self.refresh_send_light()
        if self.auto_send_on():
            self.say(f'The ZIP {self.sending.name} was given to the page. Waiting for the page to show it, then Enter is pressed.')
        else:
            self.say(f"The ZIP {self.sending.name} was given to the page and the Send ZIP line is in the chat's box: read it and press Enter.")
            self.sending = None

    def send_incoming(self):
        """Z 2.20.25.27 (Luis: two bundles, sent separately): after the project ZIP is sent, INCOMING_SOURCE.zip goes as its OWN attachment with one short line, once. It is marked sent when the page took it (log_attached)."""
        if self.helper or not getattr(self, 'incoming_after', False) or not core.incoming_pending(self.project):
            return
        self.incoming_after = False
        self.attach_file(core.clean_path(self.project) / core.PREEXISTING_REL, core.chatbot_texts()['incoming_line'], True)

    def attach_seen(self, result):
        """The page shows the ZIP's name: Enter is pressed now (Auto send), never before."""
        self.file_seen = True
        waiting, self.seen_waiting = self.seen_waiting, None
        if waiting is not None:
            waiting()                                         # a handoff or log file with its short line (Z 2.19.105): Enter only now
        if self.sending is None or not self.auto_send_on():
            return
        self.sending = None
        self.once_send = False                                # Z 2.19.108: "This time only" lasts for this one ZIP
        self.view.setFocus()
        self.press_enter()
        self.say('The Send ZIP line and the ZIP were sent to your chatbot.')
        self.send_incoming()

    # ---- words typed into the page's box ----------------------------------------------------------------------------------
    def type_words(self, text, then, host='', wait=False):
        """Type words into the box the page has in front (Enter is never pressed here). `then(bool)` is told whether it worked.
        Z 2.19.102: a press while the words still wait for a busy box (your dictation holds it) is answered, not queued: one request at a time."""
        if self.waiting_for_box and not wait:
            self.say(core.chatbot_texts()['box_waiting'])
            self.main.show_toast(core.chatbot_texts()['box_waiting'])
            return
        self.last_typing = (text, then, host)
        if not wait:
            self.box_retried = False                 # a new request may wait once for the box
        self.after_typing = then
        script = TYPE_SCRIPT.replace('__TEXT__', json.dumps(text)).replace('__HOST__', json.dumps(host)).replace('__WAIT__', 'true' if wait else 'false')
        self.view.setFocus()
        self.page.runJavaScript(script)

    def typed(self, result):
        then, self.after_typing = self.after_typing, None
        self.waiting_for_box = False
        self.typing_why = (result or {}).get('why', '')
        if then is not None:
            then(bool((result or {}).get('typed')))

    def read_page(self, then):
        """The page's HTML goes to the page parser (functional/page_parser.py); then(summary) is told what it sees."""
        self.page.toHtml(functools.partial(self.page_read_answer, then))

    def page_read_answer(self, then, html):
        """Z 2.19.126.55 (pin 1695): the page's HTML arrives later; when the page is gone by then (shutdown, restart, a closed panel) nothing is called on it. Before this the Pull light drew on a deleted page and raised 'ChatbotPage already deleted'."""
        if self.shut or not shiboken6.isValid(self.page):
            return
        then(page_parser.read_page(html))

    def send_page(self):
        """Right-click > Send page to Main (Z 2.19.107). The page script reads what the person SEES (no scripts, no hidden parts, a short list of attributes); Python removes secrets and keeps the last
        lines; a box says what is sent (OK / Cancel); OK keeps a dated copy under .zygote/user/chatbot_captures/<chatbot>/captures and attaches it to the main chat. The raw page is never written."""
        self.page.runJavaScript(PAGE_SCRUB_SCRIPT.replace('__SETTINGS__', json.dumps(page_scrub.settings())), self.page_scrubbed)

    def page_scrubbed(self, answer):
        texts = core.chatbot_texts()
        try:
            lines = json.loads(answer) if answer else []
        except ValueError:
            lines = []
        if not lines:
            self.say(texts['send_page_empty'])
            return
        chatbot = core.chatbot_name(self.url)
        text, kept, total = page_scrub.scrub(lines, chatbot, last=core.send_page_lines(self.project))
        folder = core.chatbot_captures_folder(self.project, chatbot)
        main = core.helper_short_name(core.primary_name(self.project))
        choice = self.ask_send_page(texts['send_page_ask'].format(main=main, lines=kept, folder=folder))
        if choice == 'cancel':
            self.say('Send page cancelled: nothing was sent or saved.')
            return
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / page_scrub.capture_name()
        target.write_text(text, encoding='utf-8')
        if choice == 'download':                                           # Z 2.19.109: saved only (nothing is attached to any chat), and the folder is shown in the workbench
            self.say(f"{texts['send_page_downloaded']}{target} ({kept} of {total} lines)")
            self.main.show_folder_in_workbench(folder)
            return
        self.say(f"{texts['send_page_saved'].format(main=main)} {target} ({kept} of {total} lines)")
        self.main.send_page_to_primary(self, target, texts['send_page_line'].format(chatbot=chatbot, name=target.name))

    def ask_send_page(self, words):
        """'send', 'download' or 'cancel'. Tests replace this."""
        texts = core.chatbot_texts()
        box = QMessageBox(self)
        box.setWindowTitle('Zygote \u2014 send page')
        box.setText(words)
        go = box.addButton(texts['send_page_go'], QMessageBox.AcceptRole)
        download = box.addButton(texts['send_page_download'], QMessageBox.ActionRole)
        cancel = box.addButton(texts['send_page_cancel'], QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        return {go: 'send', download: 'download'}.get(box.clickedButton(), 'cancel')

    def typing_failed(self):
        """Nothing could be typed. One message, for the one cause: the page shows a sign-in (not signed in), or there is no chat box to type in (click into it). The Log also says why the page refused."""
        if not (self.typing_why == 'no_box' and self.last_typing is not None and not self.waiting_for_box and not self.box_retried):         # Z 2.19.126.31: a box that is only busy is waited for: no 'failed' line
            self.log_line.emit(f'Typing into the page failed: {self.typing_why or "no answer from the page"}')
        self.read_page(self.say_typing_failure)

    def say_typing_failure(self, summary):
        """Not signed in: said. A box that is not there for another reason (Z 2.19.102: your dictation was found to hold the box while it writes into it, and the box is back when it lets go): the page is
        watched (an event, no timer) and the words go in the moment a box is there, once; the person is told what is happening."""
        texts = core.chatbot_texts()
        if summary['signed_out']:
            self.sending = None
            text = texts['not_signed_in']
        elif self.typing_why == 'no_box' and self.last_typing is not None and not self.waiting_for_box and not self.box_retried:
            self.waiting_for_box = True
            self.box_retried = True
            self.say(texts['box_waiting'])                                 # Z 2.19.126.31: nothing failed: the words wait for the box, so the message says that (no 'failed', no 'Try again')
            self.main.show_toast(texts['box_waiting'])
            words, then, host = self.last_typing
            self.type_words(words, then, host=host, wait=True)
            return
        else:
            self.sending = None
            text = texts['no_box']
        self.say(text)
        self.main.show_toast(text)

    def write_clue(self, action, steps):
        """A button that worked writes what it did for this chatbot (functional/clues.py, one way: nothing reads it yet)."""
        clues.write_clue(self.project, self.url, action, steps)

    def introduce(self):
        """The hello and the introduction go into the page's box, to be read (right-click: Introduce Zygote)."""
        texts = core.chatbot_texts()
        self.type_words(f'{texts["hello"]} {self.introduction_words(texts)}', self.introduced_typed)

    def introduction_words(self, texts):
        """Z 2.19.126.50: the words of the introduction: the new-project one in a blank session (nothing is sent yet, no project exists), else the project's."""
        if not self.new_project:
            return texts['introduction']
        offered = languages.offered()                           # Z 2.19.126.88: only the languages with a runner are offered
        return texts['new_project_introduction'] + (' ' + texts['languages_offered_line'].format(names=', '.join(offered)) if offered else '')

    def introduced_typed(self, typed):
        self.say('The hello and the introduction are in the page\'s box: read them and press Send.' if typed else f'The page has no box for the introduction. {NO_BOX_HINT}')

    def check_before_hello(self):
        """Z 2.19.97: the hello waits for a page that is signed in and shows a chat box. The page is told to say when its box shows (an event), then the page parser reads it."""
        self.page.runJavaScript(BOX_WAIT_SCRIPT.replace('__HOST__', json.dumps(QUrl(self.url).host())))

    def box_ready(self, _result):
        if self.hello_due:
            self.read_page(self.hello_page_read)

    def hello_page_read(self, summary):
        if not self.hello_due:
            return
        if summary['signed_out'] or not summary['readable']:
            self.say('The page is not signed in yet: nothing is typed. The hello comes when a chat page shows.')
            return
        self.hello_due = False
        self.first_connection()

    def first_connection(self):
        """A chatbot new to the project was connected (see connect_address): after its page has loaded, the hello and the introduction wait in its box. Nothing is kept
        about it: the project's saved chat address is what says it is connected."""
        host = QUrl(self.url).host()
        if not host:
            return
        texts = core.chatbot_texts()
        self.type_words(f'{texts["hello"]} {self.introduction_words(texts)}', self.first_typed, host=host, wait=True)

    def first_typed(self, typed):
        if typed:
            self.say('First connection: the hello and the introduction are in the page\'s box. Read them and press Send.')

    def toggle_follow(self):
        """Right-click > Auto-scroll: follow the newest text or not (the choice is kept for the project; on by default). Scrolling up pauses it until the bottom is reached."""
        on = not self.following
        core.set_chatbot_follow(self.project, on)
        self.following = on
        self.page.runJavaScript(FOLLOW_SET_SCRIPT.replace('__ON__', 'true' if on else 'false'))
        self.say(f'Auto-scroll: {"ON" if on else "OFF"}')

    def follow_changed(self, state):
        """The page says Auto-scroll is following, or paused because the reader scrolled up."""
        self.following = bool((state or {}).get('on'))

    def go_bottom(self):
        self.page.runJavaScript(GO_BOTTOM_SCRIPT)

    def go_top(self):
        self.page.runJavaScript(GO_TOP_SCRIPT)

    # ---- Paste email -------------------------------------------------------------------------------------
    def ask_email(self):
        """The one-time box when this computer has no email yet. The text typed, or '' when it was cancelled. Tests replace this."""
        text, ok = QInputDialog.getText(self, 'Chatbot: email', 'There is no email in Settings.\nType your email here.\nTo change it later, go to Settings > Developer settings.')
        return text.strip() if ok else ''

    def copy_chat(self):
        """Copy chat (Z 2.19.94): the chat page's text (the newest COPY_CHAT_LIMIT characters) goes to the clipboard, so Paste clipboard can put it in a box or file. What the page holds besides text (its
        controls, hidden ones, download links) is counted in the log, to show where a button lives."""
        self.page.runJavaScript(PAGE_READER_SCRIPT.replace('__LIMIT__', str(COPY_CHAT_LIMIT)), self.chat_copied)

    def chat_copied(self, answer):
        found = json.loads(answer) if answer else {}
        text = found.get('text', '')
        if not text.strip():
            self.say('Copy chat: the page has no text to copy.')
            return
        QApplication.clipboard().setText(text)
        ChatbotPanel.copied_chat = text
        kinds = found.get('kinds', {})
        self.say('Chat copied.')                                  # Z 2.19.113: a short toast; the numbers go to the Log only
        self.log_line.emit(f'Chat copied: {len(text)} characters' + (f' (only the newest {COPY_CHAT_LIMIT}: the page holds more)' if found.get('cut') else '') + '.')
        self.log_line.emit(f'Page read: {kinds.get("controls", 0)} controls ({kinds.get("hidden", 0)} hidden), {kinds.get("menuitems", 0)} menu items, {kinds.get("blobs", 0)} blob links; download controls: {json.dumps(kinds.get("downloads", []))[:900]}')

    def paste_email(self):
        """Paste email: the email of this computer's settings, read now, typed into the box the page has in front. None saved: the box asks, saves it, then types it."""
        email = core.email_for_chat(self.project, self.url)           # Z 2.19.100: the email of THIS window's AI (User settings), else the primary email, read now
        if not email:
            email = self.ask_email()
            if not email:
                self.say('No email typed: nothing pasted.')
                return
            try:
                core.set_chatbot_email(self.project, email)
            except core.ZygoteError as error:
                self.say(str(error))
                return
        self.view.setFocus()
        self.page.runJavaScript(f'document.execCommand("insertText", false, {json.dumps(email)});')
        self.say('Email pasted')            # Z 2.20.25.23 (Luis): the Log names the action, never the address

    # ---- Paste and send / Paste clipboard (Z 2.19.89) ----------------------------------------------------------------------
    def paste_clipboard(self):
        """Paste clipboard: the text on the clipboard goes into the box the page has in front, with no click into it and no Enter."""
        self.paste_text(self.clipboard_pasted)

    def paste_and_send(self):
        """Paste and send: the same, then Enter (one step, like Build ZIP)."""
        self.paste_text(self.clipboard_sent)

    def type_and_send(self, text):
        """Z 2.19.126.67: words from Zygote itself (the MCP token) are typed into the page's box and sent with Enter: the same typing path as Paste, with no clipboard."""
        self.paste_enter = True
        self.type_words(text, self.words_sent)

    def watch_revised(self):
        """Z 2.20.25.2 (Luis): after Revise using AI sent its words, the page tells (once, by an event of its own) when the chatbot's revised block is in the chat."""
        self.page.runJavaScript(REVISED_WATCH_SCRIPT)

    def words_sent(self, typed):
        if not typed:
            self.say(f"Could not type into the page's box. Nothing was sent. {NO_BOX_HINT}")
            return
        self.view.setFocus()
        self.press_enter()
        self.say('Typed and sent.')

    def paste_text(self, done):
        """The one path of both: the clipboard's text is typed into the page's box; the page answers (typed or not) to `done`. A picture or copied files are attached instead."""
        self.paste_enter = done == self.clipboard_sent        # Paste clipboard and send presses Enter after a picture or files too (Z 2.19.94)
        data = QApplication.clipboard().mimeData()
        if data.hasImage() or any(url.isLocalFile() for url in data.urls()) or self.picture_format(data) is not None:
            self.paste_files(data)                           # Z 2.19.92: a picture or copied files go into the chat as attachments
            return
        text = QApplication.clipboard().text()
        if not text.strip():
            formats = ', '.join(data.formats()) or 'none'
            self.say(f'The clipboard has no text, picture or files: nothing was pasted. It holds these formats: {formats}.')       # Z 2.19.94: so a picture the program cannot read can be named
            return
        if text == ChatbotPanel.copied_chat:             # Z 2.19.111: what Copy chat put on the clipboard goes in as a text file held in memory (a long chat did not go into the box)
            self.paste_queue = [(MemoryFile(COPIED_CHAT_NAME, text.encode('utf-8')), True)]
            self.paste_next()
            return
        if text.count('\n') + 1 >= core.paste_file_lines():   # Z 2.19.112: a long paste goes in as a text file held in memory (typing it froze the window); the limit is in chatbot_texts.json
            self.paste_queue = [(MemoryFile(PASTED_TEXT_NAME, text.encode('utf-8')), True)]
            self.paste_next()
            return
        self.type_words(text, done)                      # Z 2.19.111: the one typing path (it finds the page's box and puts the cursor there: no click into it, and the same answer for every paste)

    @staticmethod
    def picture_format(data):
        """A picture on the clipboard in a form Qt's own hasImage does not report (the Snipping Tool puts it in more than one form): the name of the format that holds readable bytes, or None."""
        for name in data.formats():
            low = name.lower()
            if low.startswith('image/') or 'png' in low or 'bitmap' in low or low in ('application/x-qt-image', 'dib', 'cf_dib', 'cf_dibv5'):
                picture = QImage.fromData(bytes(data.data(name)))
                if not picture.isNull():
                    return name
        return None

    def paste_files(self, data):
        """A picture on the clipboard (saved as pasted-picture.png in the project's downloads, deleted once given) or copied files (given from where they are, never deleted)."""
        self.paste_queue = []
        picture = QApplication.clipboard().image() if data.hasImage() else QImage()
        if picture.isNull():
            name = self.picture_format(data)
            picture = QImage.fromData(bytes(data.data(name))) if name else QImage()
        if not picture.isNull():
            folder = core.downloads_folder(self.project)
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / 'pasted-picture.png'
            if not picture.save(str(path), 'PNG'):
                self.say('The picture on the clipboard could not be saved: nothing was pasted.')
                return
            self.paste_queue.append((path, False))
        elif data.hasImage():
            self.say('The picture on the clipboard could not be read: nothing was pasted.')
            return
        for url in data.urls():
            if url.isLocalFile() and Path(url.toLocalFile()).is_file():
                self.paste_queue.append((Path(url.toLocalFile()), True))
        self.paste_next()

    def paste_next(self):
        if not getattr(self, 'paste_queue', None):
            if getattr(self, 'paste_enter', False):
                self.paste_enter = False
                self.view.setFocus()
                self.press_enter()                           # the last file is in the chat: Paste clipboard and send sends it
                self.say('Clipboard pasted and sent.')
            return
        path, keep = self.paste_queue.pop(0)
        self.attach_file(path, '', keep)

    def clipboard_pasted(self, typed):
        self.say('Clipboard pasted.' if typed else f"Could not type into the page's box. Nothing was pasted. {NO_BOX_HINT}")

    def clipboard_sent(self, typed):
        if not typed:
            self.say(f"Could not type into the page's box. Nothing was sent. {NO_BOX_HINT}")
            return
        self.view.setFocus()                                     # the keyboard goes to the page, where the box has the cursor: Enter lands in it
        self.press_enter()
        self.say('Clipboard pasted and sent.')

    # ---- Build ZIP ----------------------------------------------------------------------------------------------------------
    def build_mode(self):
        """Build ZIP: one press stops the voice conversation (when the page's stop control is found), types the words into the page's box and presses Enter.
        Z 2.19.126.57: with a Push ZIP, a Push request or a Pull ZIP waiting it first says so and lets you continue (nothing is restricted)."""
        waiting = self.buttons.pending_words()
        if waiting and not self.ask_pending(core.chatbot_texts()['pending_build_ask'].format(what=waiting)):
            self.say('Build ZIP cancelled: ' + waiting + '.')
            return
        self.view.setFocus()
        self.working.emit(f'{BUILD_MODE_LABEL}: working ... (the page is being told to stop and send)')
        script = BUILD_MODE_SCRIPT.replace('__CONFIG__', json.dumps(self.finder_config('stop', 'press'))).replace('__TEXT__', json.dumps(BUILD_MODE_TEXT))
        self.page.runJavaScript(script)                      # the page answers with its console message (an event of the page: no waiting here)

    def finder_config(self, kind, act):
        """What the page's finder gets: the clues of data\\chat_clues.json for this kind of control, and what to do with the match (highlight or press)."""
        clues = core.chat_clues()
        return {'kind': kind, 'act': act, 'spec': clues['kinds'].get(kind), 'press_at': clues['press_at']}

    def unpushed_words(self):
        """Z 2.20.9 (Luis): the pull guard names the files that were not pushed (changed, new, deleted): a warning never comes with no list."""
        found = self.buttons.behind()
        names = list(found['files']) + [f'{name} (deleted)' for name in found.get('gone') or []]
        return core.chatbot_texts()['pending_pull_ask'].format(files=core.files_phrase(names) or '?')

    def ask_pending(self, words):
        """The warning before an action that could leave pending changes behind: True = continue. Tests replace this."""
        texts = core.chatbot_texts()
        box = QMessageBox(self)
        box.setWindowTitle(texts['pending_title'])
        box.setText(words)
        go = box.addButton(texts['pending_continue'], QMessageBox.AcceptRole)
        box.addButton(texts['pending_cancel'], QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is go

    def build_mode_done(self, found):
        """The page's answer: ONE toast tells the whole result (it replaces the held "working" toast). A stop control that was not found is said in the same toast."""
        found = found or {}
        notes = []
        if not found.get('stopped'):
            if found.get('found'):
                notes.append(f'the stop control is not a sure match (score {found.get("score")}): it is highlighted, press it yourself')
            else:
                notes.append(BUILD_MODE_STOP_NOT_FOUND)
        if not found.get('typed'):
            self.say(" ".join(notes + ["Could not type into the page's box. Nothing was sent.", NO_BOX_HINT]))
            return
        self.view.setFocus()                                     # the keyboard goes to the page, where the box has the cursor: Enter lands in it
        self.press_enter()
        self.write_clue('build_zip', ['pressed the stop control' if found.get('stopped') else 'found no sure stop control', 'found the message box', 'focused it', 'typed the build words', 'pressed Enter'])
        extra = f' ({"; ".join(notes)})' if notes else ''
        self.say(f'{BUILD_MODE_LABEL}: done. "{BUILD_MODE_TEXT}" was sent{extra}')

    def press_enter(self):
        """A real Enter key press for the page (key down, key up), sent to the widget that has the keyboard."""
        target = self.view.focusProxy() or self.view
        for kind in (QEvent.KeyPress, QEvent.KeyRelease):
            QApplication.sendEvent(target, QKeyEvent(kind, Qt.Key_Return, Qt.NoModifier, '\r'))

    # ---- downloads --------------------------------------------------------------------------------------------------------
    def download_requested(self, request):
        """The page offers a download: it goes to the chatbot folder (the old file of the same name is replaced), and the web view's own messages tell when it is done."""
        if pages_using(self.profile) > 1:
            owner = request.page()
            if owner is not None and owner is not self.page:        # the company's profile is shared by several chats: only the page that asked is answered here
                return
        self.pull_started()                                      # Z 2.19.123.3: the page's own message says the download began: the waiting is over (no re-reading, no clock)
        name = request.downloadFileName() or 'download'
        given = core.is_handoff_name(name) or Path(name).suffix.lower() == '.zip' or self.fetch_waits()
        folder = core.chat_folder(self.project, self.helper) if given else core.downloads_folder(self.project)      # Z 2.19.115: a ZIP or a handoff the chat gives waits in the chat's own folder (downloads\\<company>\\<chat id>); any other file goes to the project's downloads folder
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).unlink(missing_ok=True)
        request.setDownloadDirectory(str(folder))
        request.setDownloadFileName(name)
        request.isFinishedChanged.connect(lambda request=request: self.download_finished(request))
        self.say(f'Download started: {name}')
        request.accept()

    def download_finished(self, request):
        if not request.isFinished():
            return
        name = request.downloadFileName()
        path = Path(request.downloadDirectory()) / name
        if request.state() != QWebEngineDownloadRequest.DownloadCompleted:
            self.say(f'Download did not finish: {name}')
            self.fetch_end(f'The download of {name} did not finish.', True)
            return
        self.say(f'Download finished: {name}')
        if self.fetch_waits():
            self.fetch_arrived(path)
            return
        code = core.sent_code(self.project, self.helper)
        if core.strip_code(name, code) != name and path.suffix.lower() == '.zip':           # Z 2.19.117: the ZIP that came back carries the code Zygote sent: the code is used up (the page stops reading it as "ours")
            core.set_sent_code(self.project, '', self.helper)                              # Z 2.20.25.39 (Luis, the stamp rule): the NAME keeps the four letters (it used to be renamed without them); the kept copy in the zip folder carries them too
            self.say(f'The code is used up; the ZIP keeps its stamp in the name: {name}')
        if core.is_handoff_name(name) and path.parent == core.handoffs_folder(self.project, self.helper):
            self.handoff_arrived(path)
            return
        if path.suffix.lower() != '.zip':
            self.say(f'{name} saved in downloads')
            return
        try:
            core.inspect_zip(path)                                             # Z 2.19.115.1: only a ZIP that is a project is ever kept or offered (an empty or foreign ZIP stays in its folder, untouched, and nothing is offered)
        except core.ZygoteError as problem:
            self.say(core.chatbot_texts()['zip_not_project'].format(name=name, reason=problem))
            return
        if self.helper:                                                        # Z 2.19.115: what a helper's chatbot gave is also kept as that helper's ONE live branch copy (a new pull replaces it, and the log says so)
            before, now = core.keep_branch_zip(self.project, self.helper, path)
            texts = core.chatbot_texts()
            self.log_line.emit((texts['branch_replaced'] if before else texts['branch_kept']).format(name=self.name_label.text(), old=before or '', new=now or '?'))
        if not self.helper and self.main.is_blank_session():                   # Z 2.19.126.50: the first ZIP of a blank session: it becomes the project (the person is asked where; nothing is made before)
            self.main.promote_blank_session(path)
            return
        self.waiting = path
        self.base_pulled = True                                                # Z 2.19.126.34: the chat's ZIP arrived: the lit Pull of a missing LAST_SENT.zip is done
        if self.helper:
            self.show_card_state()                                             # Z 2.19.123.3: the pull is in the downloads (its branch copy): the light clears
        if self.helper:
            self.say(core.chatbot_texts()['helper_zip_kept'].format(name=name))      # Z 2.19.115.1: a helper never installs: its ZIP is its branch copy; the push request brings it to Main
            found = rebase.state(self.project, self.helper)
            if found is not None and found['stage'] == 'pull':                      # Z 2.19.116: the pull a push request waited for has arrived: the merge goes on
                self.save_stage('merge')
                self.rebase_step()
            return
        if self.auto_install_on():
            self.get_pressed(True)
        else:
            self.say(f'{name} arrived: press {GET_ZIP_LABEL}.')

    # ---- the MCP download command (Z 2.19.126.71) -------------------------------------------------------------------------
    def fetch_file(self, name, done):
        """A chatbot asked, through the MCP bridge, for the file it made in this chat: the page's finder takes the card whose title or file name is `name` and presses its download (the same way the Handoff
        button does). The file lands in this chat's own downloads folder and a copy goes to temp; `done(text, failed)` is called once, by the page's answer or by the download's own messages."""
        self.fetch_end('A newer download_file call replaced this one.', True)
        self.fetching = {'done': done, 'pressed': False}
        self.page.runJavaScript(FETCH_SCRIPT.replace('__NAME__', json.dumps(name)), functools.partial(self.fetch_looked, name))

    def fetch_waits(self):
        """True while a download_file call waits for the download its press started."""
        return self.fetching is not None and self.fetching['pressed']

    def fetch_looked(self, name, answer):
        found = json.loads(answer) if answer else {}
        if self.fetching is None:
            return
        if found.get('pressed') or found.get('rightclick'):
            self.fetching['pressed'] = True
            self.say(f'MCP: the Download of the chat file {found.get("name") or name} was pressed; it is saved in this chat\'s downloads folder.')
            return
        if found.get('found'):
            self.fetch_end(f'The card of "{name}" is on the chat page, but its Download control could not be pressed.', True)
        else:
            self.fetch_end(f'No file card named "{name}" is on the chat page. Make the file in the chat first, and give its name as the chat shows it.', True)

    def fetch_arrived(self, path):
        """The file the call asked for is in this chat's downloads folder: a copy goes to temp, and the call is answered."""
        try:
            copy = core.copy_to_temp(self.project, path)
        except (core.ZygoteError, OSError) as problem:
            self.fetch_end(str(problem), True)
            return
        self.say(f'MCP: {path.name} copied to {copy}')
        self.fetch_end(f'Downloaded {path.name} into this chat\'s downloads folder (downloads/{path.parent.name}/{path.name}) and copied it to {copy}. Run a command on it with execute_command (file: "{copy}"). The copy is removed when MCP goes off.', False, copy)

    def fetch_end(self, text, failed, copy=''):
        """Answer the waiting download_file call (if any) once; `copy` is the temp file made, so the bridge removes it when MCP goes off."""
        waiting, self.fetching = self.fetching, None
        if waiting is not None:
            waiting['done'](text, failed, copy)

    # ---- the Handoff button (Z 2.19.90) ------------------------------------------------------------------------------------
    def handoff_seen(self, state):
        """The page tells the file name on its newest handoff card (or none): the button follows."""
        before = core.handoff_state(self.project, self.handoff_name, self.helper)
        self.handoff_name = (state or {}).get('name')
        self.show_handoff_state()
        if core.handoff_state(self.project, self.handoff_name, self.helper) == 'yellow' and before != 'yellow':
            self.say(f'Your chatbot offers a handoff: {self.handoff_name}. Press {self.lit_label()}.')
            self.handoff_forget.emit()                                    # a newer handoff overrides a waiting one: its old reminder and bubble go

    def lit_label(self):
        """The lit HANDOFF button's words: a helper transmits to Main; the main chat sends on to another project."""
        return TRANSMIT_LABEL if self.helper else MAIN_SEND_LABEL

    def show_handoff_state(self):
        """The ONE HANDOFF button (Z 2.19.103), the same on the main bar and on a helper's: grey 'Get HANDOFF' (press = ask the chat for a file); yellow 'Transmit HANDOFF' when the chat
        offers one or a taken one waits (it stays yellow until the file is dragged out or dismissed). Only the yellow state has a bubble; the grey one has a short tooltip."""
        state = core.handoff_state(self.project, self.handoff_name, self.helper)
        lit = state != 'none'
        self.handoff_button.setText(self.lit_label() if lit else ASK_HANDOFF_LABEL)
        ToolRow.keep_text_whole(self.handoff_button)                 # Z 2.19.112: the width follows the words now on it (Get HANDOFF kept the width of Transmit HANDOFF: too much space left and right)
        tip = '' if lit else ASK_HANDOFF_TIP
        if self.handoff_button in self.kept_tips:
            self.kept_tips[self.handoff_button] = tip
        else:
            self.handoff_button.setToolTip(tip)
        self.handoff_button.setProperty('ready', 'true' if lit else 'false')
        self.handoff_button.setProperty('held', 'false')
        self.handoff_button.style().unpolish(self.handoff_button)
        self.handoff_button.style().polish(self.handoff_button)
        self.handoff_button.updateGeometry()
        self.handoff_hint.set_reason(self.handoff_bubble(state) if lit else '')
        self.handoff_button.setVisible(True)                       # never hidden (a control the person may need)
        return state

    def handoff_bubble(self, state):
        """The yellow bubble. A helper: its envelope, 'Helper 1 sending to Main' and the file's name under it (both names as the tabs show them, 'Chatbot' left off). The main chat: the old words."""
        waiting = core.handoff_pending(self.project, self.helper)
        name = waiting.name if (state == 'gray' and waiting is not None) else self.handoff_name
        if self.helper:
            return HANDOFF_BUTTON_BUBBLE.format(origin=core.helper_short_name(self.helper_name()), target=core.helper_short_name(core.primary_name(self.project)))
        return HANDOFF_BUTTON_BUBBLE.format(origin=core.helper_short_name(core.primary_name(self.project)), target='another project')

    def helper_picked(self, helper_id, checked=False):
        """A helper picked in the Helpers menu: an open one is the same as pressing its tab; a closed one opens its tab quietly (no jump, no toast)."""
        if helper_id in self.main.helper_panels:
            self.main.show_helper(self.main.helper_panels[helper_id])      # Z 2.19.123.3: the tab is shown, or its own window is restored, raised and given focus (one path for every pick)
        else:
            self.helper_quiet.emit(helper_id)

    def helpers_pressed(self):
        """The Helpers list (Z 2.19.105): lines painted in their tabs' colors, the window you are in left out. On a helper the first line is Main (grey, as its tab is).
        Each saved helper (a green dot when open), then New helper at the bottom, grey at the limit. A click goes where the tab goes."""
        menu = QMenu(self)
        if self.helper:
            add_colored_line(menu, core.primary_name(self.project), (core.CHATBAR_GREY, core.CHATBAR_TEXT), self.main_picked)
        for one in core.helpers(self.project):
            if one['id'] == self.helper:
                continue
            colors = core.TAB_COLORS[one['color']] if isinstance(one.get('color'), int) and 0 <= one['color'] < len(core.TAB_COLORS) else (core.CHATBAR_GREY, core.CHATBAR_TEXT)
            add_colored_line(menu, core.helper_menu_label(self.project, one), colors, functools.partial(self.helper_picked, one['id']), one['id'] in self.main.helper_panels)
        left = core.HELPER_LIMIT - len(core.helpers(self.project))            # Z 2.19.106: the helpers that EXIST are counted (no windows, no numbers)
        if left > 0:
            if not menu.isEmpty():
                menu.addSeparator()
            menu.addAction(f'{NEW_HELPER_LABEL} ({left} left)').triggered.connect(self.helper_stay.emit)      # at the limit the line is removed, never greyed
        menu.exec(self.helpers_button.mapToGlobal(self.helpers_button.rect().bottomLeft()))

    def main_picked(self, checked=False):
        """Main picked in a helper's Helpers list: the same as pressing Main's tab."""
        self.main.bottom_tabs.setCurrentWidget(self.main.chatbot_panel)

    def handoff_pressed(self):
        """Yellow: the card is read NOW and its download pressed. Grey: the request for a file goes into the chat box (Enter is never pressed; pressing again just asks again)."""
        state = self.show_handoff_state()
        if state == 'none' or state == 'yellow':
            self.page.runJavaScript(HANDOFF_LOOK_SCRIPT, self.handoff_looked)    # read the page NOW: a card that scrolled away or was drawn late is found here
        elif self.helper:
            self.send_handoff()
        else:
            self.show_waiting_handoff()

    def ask_for_handoff(self):
        """Grey HANDOFF button: a Continue / Cancel box says what will happen (it guards a stray press); Continue types the request and presses Enter (Z 2.19.104)."""
        texts = core.chatbot_texts()
        if not self.confirm_handoff_request(texts):
            self.say('Get HANDOFF cancelled: nothing was typed.')
            return
        self.type_words(texts['handoff_request_helper'] if self.helper else texts['handoff_request_main'], self.ask_handoff_typed)

    def confirm_handoff_request(self, texts):
        """The guard box. Tests replace this."""
        main = core.helper_short_name(core.primary_name(self.project))
        words = texts['handoff_guard_helper'].format(main=main) if self.helper else texts['handoff_guard_main']
        return QMessageBox.question(self, 'Zygote - HANDOFF', words) == QMessageBox.Yes

    def ask_handoff_typed(self, typed):
        if not typed:
            self.typing_failed()
            return
        self.view.setFocus()
        self.press_enter()
        self.say('The request for a HANDOFF was sent to the chat.')

    def show_waiting_handoff(self):
        if self.helper:
            self.say('A handoff from this helper waits: press Transmit HANDOFF to give it to the main chat.')
        else:
            self.handoff_show.emit(str(core.handoff_pending(self.project, self.helper)))

    def handoff_looked(self, answer):
        """The fresh read of the page at press time: the button follows it, then yellow presses the download and dark says there is none."""
        found = json.loads(answer) if answer else {}
        if found.get('name') and found.get('name') != self.handoff_name:
            self.handoff_seen(found)
        state = self.show_handoff_state()
        if state == 'yellow':
            self.page.runJavaScript(HANDOFF_GO_SCRIPT, self.handoff_taken)
        elif state == 'gray':
            self.send_handoff() if self.helper else self.show_waiting_handoff()
        else:
            self.ask_for_handoff()

    def handoff_taken(self, answer):
        found = json.loads(answer) if answer else {}
        if found.get('probe') is not None:
            self.say(f'Handoff card read ({found.get("how")}): the controls near the title are ' + json.dumps(found['probe'])[:1500])         # Z 2.19.92: the log shows what the card holds when the finder could not see its download
        if found.get('rightclick'):
            self.say(f'The handoff card ({found.get("name")}) has no Download button: its right-click menu was opened and its Download is pressed as soon as the menu shows.')
            self.say('Handoff card before the right-click: ' + str(found.get('before', ''))[:900])
        elif found.get('pressed'):
            self.say(f'Pressed the Download button of the handoff card ({found.get("name")}). It is shown in the workbench when it arrives.')
        elif found.get('seen'):
            self.say(f'Found the Download button of the handoff card ({found.get("name")}), label "{found.get("label")}", but it was not pressed: it is outlined in orange, press it yourself.')
        elif found.get('found'):
            self.say(f'The handoff card ({found.get("name")}) has no Download button yet. Press it yourself when it shows.')
        else:
            self.say('The handoff card is not on the page any more.')

    def handoff_menu_done(self, result):
        """The card's right-click menu showed and its Download was pressed (the file arrives as a download). Both snapshots of the card go to the log, so a page that changes shows what it holds now."""
        self.say(f'Pressed Download in the right-click menu of the handoff card ({result.get("name")}); the menu held {result.get("items")}. The file is shown in the workbench when it arrives.')
        self.say('Handoff card after the right-click: ' + str(result.get('after', ''))[:900])

    def handoff_arrived(self, path):
        """The handoff file is in downloads\\handoffs: it is the one waiting now (an older one stays in the folder, its reminder is replaced), and it is shown in the workbench."""
        core.set_handoff_record(self.project, self.handoff_name or path.name, path.name, self.helper)
        self.show_handoff_state()
        if self.helper:
            self.say(f'Handoff downloaded: {path.name}.')
            self.send_handoff()                                         # Z 2.19.104: one press on a helper downloads AND transmits it to the main chat
            return
        self.handoff_forget.emit()
        self.say(f'Handoff downloaded: {path.name}. Drag it from the workbench to the project that should get it.')
        self.handoff_show.emit(str(path))

    def handoff_given(self, paths):
        """Something was dragged out of the workbench window: when it is the waiting handoff, the reminder is over."""
        waiting = core.handoff_pending(self.project, self.helper)
        if waiting is None or not any(Path(one) == waiting for one in paths):
            return False
        self.handoff_done(f'Handoff dragged out of the workbench: {waiting.name}. The Handoff button is done with it.')
        return True

    def clear_handoff(self):
        """Right-click on the waiting handoff file: the person does not want to give it. The file stays in the handoffs folder."""
        waiting = core.handoff_pending(self.project, self.helper)
        if waiting is None:
            return False
        self.handoff_done(f'Handoff cancelled: {waiting.name}. The file stays in downloads\\handoffs.')
        return True

    def handoff_refresh(self):
        """The file a waiting handoff points at may be gone (thrown away, moved): then nothing waits, the button hides and the reminder ends."""
        record = core.handoff_record(self.project, self.helper)
        if record.get('file') and core.handoff_pending(self.project, self.helper) is None:
            core.set_handoff_record(self.project, record.get('taken'), None, self.helper)
        if self.show_handoff_state() == 'none':
            self.handoff_forget.emit()

    def dismiss_handoff(self):
        """Right-click > Dismiss: the card the chat offers is not wanted. It never lights the button again (a newer card does). The button hides."""
        if self.handoff_name:
            core.dismiss_handoff_card(self.project, self.handoff_name, self.helper)
        self.handoff_forget.emit()
        self.show_handoff_state()
        self.say(f'Handoff cancelled: {self.handoff_name}.')

    def handoff_menu(self, position):
        """The right-click menu of the HANDOFF button (Z 2.19.107): one item, 'Cancel handoff' (grey when nothing is offered or waiting). 'Show handoff' is gone: a press shows the file."""
        state = core.handoff_state(self.project, self.handoff_name, self.helper)
        menu = QMenu(self)
        dismiss = menu.addAction(core.chatbot_texts()['cancel_handoff'])
        dismiss.setEnabled(state != 'none')
        if state == 'yellow':
            dismiss.triggered.connect(self.dismiss_handoff)
        elif state == 'gray':
            dismiss.triggered.connect(self.clear_handoff)
        if not menu.isEmpty():
            menu.exec(self.handoff_button.mapToGlobal(position))

    def handoff_done(self, words):
        core.set_handoff_record(self.project, core.handoff_record(self.project, self.helper).get('taken'), None, self.helper)
        self.handoff_forget.emit()
        self.show_handoff_state()
        self.say(words)

    def card_seen(self, state):
        """The page tells what the finder sees (on every page event). It goes into the finder's list; when the list differs from before the finder sends its ONE signal (finder_changed) and the buttons follow."""
        state = state or {}
        self.finder_state = state
        if self.finder.update(state):
            return
        if self.finder.told == 1:                                                # the first tell always runs the buttons, even for an empty page
            self.finder_changed()

    def finder_changed(self):
        """The finder's list changed (its one signal): the buttons and the records read the LIST, never the page. The card is NEWER than the project's version = Pull ZIP lights up; the same, older or none = dark.
        The comparison reads the project's version now. One line of the event log for every change, with the card count and the messages the page draws (so a zero is explained)."""
        state = dict(self.finder_state)
        own = bool(state.get('own'))                                             # the newest card carries the four letters Zygote put in the name of the ZIP it SENT
        self.card_version = self.version_held(state.get('version'))              # Z 2.20.25.33 (Luis): the finder reads the version NUMBER and never the four letters. The letters in 29 to 32 kept Pull dark for every ZIP the chat named with them (root cause: the own gate of 29). The number alone decides, in the ONE compare (card_is_newer)
        if own and own != self.own_told:
            self.say(f'The newest ZIP on the page ({state.get("version")}) carries the four-letter stamp of this project. The stamp says it came from Zygote; the version number says whether it is newer: ' + ('it is newer than the project, so Pull lights.' if self.card_is_newer(raw=True) else 'it is not newer than the project, so Pull stays dark.'))
        self.own_told = own
        self.page_cards = list(state.get('versions') or [])                      # Z 2.19.124.3: this project's ZIP cards on the page are evidence for the push gate
        if self.page_cards:
            self.journal_versions = list(self.page_cards)
        at = state.get('at') or {}
        rows = state.get('rows') or {}
        self.note_event('card_scan', cards=len(self.page_cards), newest=self.card_version, versions=','.join(self.page_cards), coded=int(bool(state.get('coded'))), why=state.get('why'), drawn=rows.get('drawn'), first=rows.get('first'), last=rows.get('last'), total=rows.get('total'), chat=core.chat_event_key(self.page_address()), offset=at.get('offset'), height=at.get('height'), turn=at.get('turn'))      # Z 2.19.126.9: one line per CHANGE of the list, with the count (a zero is a line too)
        seen = (tuple(self.page_cards), bool(state.get('coded')))
        if self.page_cards and seen != self.event_told:                          # Z 2.19.124.4: the line a fresh open reads back (core.chat_card_history): only when cards were found or changed
            self.event_told = seen
            self.note_event('card_seen', newest=self.card_version, versions=','.join(self.page_cards), coded=int(bool(state.get('coded'))), chat=core.chat_event_key(self.page_address()), offset=at.get('offset'), height=at.get('height'), turn=at.get('turn'))
        self.tell_commands(state.get('commands'))
        self.tell_unoffered(state.get('unoffered'))
        self.reply_seen(state.get('reply'))
        if state.get('coded') and self.record_when_seen:                          # the ZIP we sent now shows in the conversation: it was SENT (not merely pasted): only now it is recorded
            self.record_when_seen = ''
            core.record_sent(self.project, self.helper, self.page_address())
            self.keep_sent()
            self.say('The page shows the ZIP that was sent: recorded as sent.')
        self.show_card_state(say=True)
        self.explain_grey()
        self.refresh_send_light()

    def rects_seen(self, state):
        """Z 2.19.126.1: the page told every card's rectangle: Zygote's own (orange) outline is drawn over them, and a change of the set (not a scroll) is one line of the event log: numbers only."""
        state = state or {}
        self.card_overlay.show_rects(state.get('rects') or [], state.get('w') or 1, state.get('h') or 1)
        rects = state.get('rects') or []
        shape = [one.get('v') for one in rects]                               # Z 2.19.126.49: only a change of WHICH cards are outlined is a line (a move of a few pixels was most of the project log)
        if state.get('why') != 'scroll' and shape != self.rects_told:
            self.rects_told = shape
            self.note_event('card_rects', why=state.get('why'), count=len(rects), rects=';'.join(f"{one.get('v')}@{one.get('x')},{one.get('y')},{one.get('w')}x{one.get('h')}" for one in rects), chat=core.chat_event_key(self.page_address()))

    def outline_lost_seen(self, state):
        """Z 2.19.126.1: an outline Zygote drew in the page was found gone, and this event found it (the page redrew it): one line of the event log."""
        state = state or {}
        self.note_event('outline_lost', trigger=state.get('trigger'), lost=state.get('lost'), cards=state.get('cards'), chat=core.chat_event_key(self.page_address()))

    def note_event(self, event, **details):
        """Z 2.19.124.4: one event of this chat's dealings with Zygote: kept in memory for the session and written as one line of the chat's event log. Never the chat's text. A log that cannot be written is said."""
        self.events.append((event, details))
        try:
            core.log_chat_event(self.project, self.helper, event, **details)
        except OSError as error:
            self.say(f'The chat event log could not be written: {error}')

    def reply_seen(self, answer):
        """Z 2.19.124.4: the page's script found the agreed words in the chat's answer to the Pull question (only the words are told, never the text): 'none' or 'pull'. Only a change counts."""
        if not answer or answer == self.reply_told:
            return
        self.reply_told = answer
        texts = core.chatbot_texts()
        self.note_event('reply_none' if answer == 'none' else 'reply_pull')
        words = texts['reply_none_toast'] if answer == 'none' else texts['reply_pull_line']
        if self.pull_asked:
            self.say(words)                                      # asked just now: the person is told (say is a toast and a log line)
        else:
            self.log_line.emit(words)                            # an answer found at load or later: a log line only
        self.pull_asked = False

    def copy_version(self, path):
        """The version key a saved ZIP copy reads, None when there is no copy or it cannot be read (the grey line says so)."""
        if not path.is_file():
            return None
        try:
            return core.version_key(core.inspect_zip(path)['version'])
        except core.ZygoteError:
            return None

    def held_version(self):
        """Z 2.19.126.29: the version the card is compared with. Main: the project's. A helper is compared only with ITS OWN copies, never with Main: the newer of its branch copy (what it last gave us) and the copy of what
        Main last gave it (LAST_SENT.zip). Main moving on (27 -> 28) must not make the helper's own Dude.1 look old. self.held_source says which copy decided (for the grey-Pull line)."""
        if not self.helper:
            self.held_source = 'project'
            return core.version_key(core.read_version(self.project))
        found = [(self.copy_version(core.branch_zip(self.project, self.helper)), 'branch copy'), (self.copy_version(core.last_sent(self.project, self.helper).path), 'sent copy')]
        found = [one for one in found if one[0] is not None]
        if not found:
            self.held_source = 'no saved copy'
            return ()                                                                            # nothing held yet: any numbered card is newer, the first Pull must be possible
        best = max(found, key=lambda one: one[0])
        self.held_source = best[1]
        return best[0]

    def tell_commands(self, commands):
        """Z 2.20.25.36 (Luis): the command words of data/zygote_commands.json that the page shows, each with the file card of the SAME message (a ZIP card for PULL REQUEST, a handoff card for HANDOFF): one Log line per change.
        A command with no card in its message is a MISS, said plainly (Z 2.20.25.39: that miss now also means Pull is not offered)."""
        seen = [dict(one) for one in (commands or []) if isinstance(one, dict)]
        key = json.dumps(seen, sort_keys=True)
        if key == self.commands_told:
            return
        self.commands_told = key
        for one in seen:
            words, card = one.get('words'), one.get('card')
            if one.get('kind') == 'handoff':
                self.say(f'{words} is on the page with the file card "{card}" in the same message.' if card else f'{words} is on the page but no handoff file card was found in its message.')
            elif card and one.get('coded'):
                self.say(f'{words} is on the page with ZIP card {card}: the message Zygote sent (its own words).')
            elif card:
                self.say(f'{words} is on the page with ZIP card {card} in the same message.')
            else:
                self.say(f'{words} is on the page but no ZIP card was found in its message ({one.get("names", 0)} ZIP name(s) written there): the card was missed, or the page has not drawn it. Pull is not offered for it.')

    def newer_unoffered(self, keys):
        """The ZIP cards of the page that have no PULL REQUEST in their message AND are newer than what the project (or a helper's copy) holds, oldest first: the ones whose silence matters. Older cards (the chat's history) are not told."""
        mine = self.held_version()
        newer = {one for one in (keys or []) if core.version_key(one) is not None and mine is not None and core.version_key(one) > mine}
        return sorted(newer, key=core.version_key)

    def unoffered_words(self, keys):
        if len(keys) == 1:
            return f'ZIP card {keys[0]} is on the page but its message has no PULL REQUEST'
        return f'ZIP cards {", ".join(keys)} are on the page but their messages have no PULL REQUEST'

    def tell_unoffered(self, unoffered):
        """Z 2.20.25.39 (Luis: Pull is decided by the command): a newer ZIP card whose message has no PULL REQUEST is never taken, and the Log says why, once per change."""
        newer = self.newer_unoffered(unoffered)
        key = ','.join(newer)
        if key == self.unoffered_told:
            return
        self.unoffered_told = key
        if newer:
            self.say(self.unoffered_words(newer) + ': it is not offered, so Pull stays as it is. Ask the chat to write PULL REQUEST in capital letters in the message that delivers the ZIP.')

    def version_held(self, seen):
        """Z 2.20.25.25 (Luis: a handoff after Z 2.20.25.24 put Pull out): once Pull lit for a ZIP it HOLDS that ZIP. A newest card that is not newer than the project (a handoff, no version) never clears it. Only a pull (the
        project then holds that version), a Cancel or a Reset (pass_posting) ends it; a newer matching ZIP replaces it. Returns the version the Pull light reads."""
        mine = self.held_version()
        newer = core.version_key(seen) is not None and mine is not None and core.version_key(seen) > mine
        if newer:
            self.lit_version = seen
            return seen
        if self.lit_version is not None and mine is not None and core.version_key(self.lit_version) is not None and core.version_key(self.lit_version) > mine:
            return self.lit_version
        self.lit_version = None
        return seen

    def card_is_newer(self, raw=False):
        """The ONE compare behind the Pull light: the newest card beats what the project (and a helper's branch copy) holds, and it is not the posting a Reset or a Cancel passed over (Z 2.19.126.16).
        raw=True ignores that pass (the push dialog asks whether a cancelled pull left something unpulled)."""
        theirs, mine = core.version_key(self.card_version), self.held_version()
        newer = theirs is not None and mine is not None and theirs > mine
        return newer and (raw or not self.posting_passed())

    def explain_grey(self):
        """Z 2.19.126.28: the page shows a ZIP card and Pull is grey: ONE line of the log says what was seen and why it did not light (told again only when the facts change)."""
        if not self.page_cards or self.card_is_newer():
            self.grey_told = None
            return
        texts = core.chatbot_texts()
        theirs, mine = core.version_key(self.card_version), self.held_version()
        why = texts['pull_grey_why_nokey'] if theirs is None or mine is None else (texts['pull_grey_why_same'] if theirs <= mine else texts['pull_grey_why_passed'])
        line = texts['pull_grey_line'].format(card=self.card_version, held='.'.join(str(n) for n in mine) if mine else 'nothing', source=self.held_source, why=why)
        if line != self.grey_told:
            self.grey_told = line
            self.log_line.emit(line)

    def posting_now(self):
        """Which posting the finder sees as the newest card now: its version, the turn (the place in the chat) and how many cards carry that version. Numbers and the name only."""
        at = self.finder.at or {}
        return {'version': self.card_version, 'turn': at.get('turn'), 'count': sum(1 for one in self.page_cards if one == self.card_version)}

    def posting_passed(self):
        """True while the newest card is the very posting a Reset or a Cancel passed over. A later posting is another one: another version, a later turn, or (when the page gives no turn) one card more of that version. Z 2.19.126.16."""
        if self.passed is None:
            return False
        now = self.posting_now()
        if now['version'] != self.passed['version']:
            return False
        if now['turn'] is not None and self.passed['turn'] is not None:
            return now['turn'] <= self.passed['turn']
        return now['count'] <= self.passed['count']

    def pass_posting(self, kind):
        """Reset and Cancel mark the posting that turned Pull yellow as passed (memory only: it is gone with the session). No card = nothing to mark."""
        now = self.posting_now()
        self.passed = dict(now, kind=kind) if now['version'] else None
        self.lit_version = None                                  # Z 2.20.25.25: a Cancel or a Reset ends the hold: Pull waits for the next ZIP

    def show_card_state(self, say=False):
        self.buttons.show_pull(say)

    def card_pressed(self, result):
        """The card's download button was drawn late (after the mouse-over Zygote sent) and has been pressed."""
        self.say(f'Pressed the Download button of the ZIP card ({(result or {}).get("words", "")}).')

    def zip_name(self, version):
        """The ZIP card's version as the ZIP is named: a bare number (2.0.331) gets the name this project's own VERSION.txt puts in front of its numbers (Z 2.20.25.37, Luis, DOCTRINE: no name or prefix is ever written in code); text that already carries a name stays; '?' stays."""
        text = str(version or '?')
        if text == '?' or core.card_name_of(text):
            return text
        name = core.card_name_of(core.read_version(self.project))
        return f'{name}_{text}' if name else text

    def set_get_ready(self, ready):
        self.buttons.set_pull(ready)

    def get_pressed(self, automatic=False):
        self.buttons.press_pull(automatic)

    def pull_zip(self, automatic=False):
        """Pull ZIP (never grey): a finished ZIP is installed (asked once, see ask_install); with none waiting the page is searched for the newest download button, and
        with Auto install ticked that button is pressed (the download then installs by itself: one press). A ZIP of the version the project already has is not installed."""
        path = self.waiting
        if path is None or not path.is_file():
            self.find_automatic = automatic
            if not automatic:
                self.main.show_click_toast(core.chatbot_texts()['pull_looking'], self.window())      # Z 2.19.126.92 (Luis): a Pull ZIP press is never silent, whatever it finds
            self.find_download()                                 # the page is asked now: what it told earlier may be old
            return
        if self.is_up_to_date(path):
            self.waiting = None
            self.say(core.chatbot_texts()['up_to_date'])
            self.main.show_click_toast(core.chatbot_texts()['up_to_date'], self.window())          # Z 2.19.125.1: never silent
            return
        if self.helper:                                          # Z 2.19.115.1: a helper never installs (Install is Main's, and only for a valid project ZIP)
            words = core.chatbot_texts()['helper_zip_kept'].format(name=path.name)
            self.log_line.emit(words)
            self.main.show_click_toast(words, self.window())          # Z 2.19.125.1: a press is never silent: the kept branch ZIP is said over the chat's window
            return
        if not self.helper and self.buttons.project_changes_unpushed() and not self.ask_pending(self.unpushed_words()):      # Z 2.19.126.57: the conflict check: a pull never covers unpushed project changes silently
            self.say('Pull cancelled: the project has changes the chatbot does not have yet. Push first.')
            return
        if not automatic and not self.auto_install_on() and not self.install_agreed():
            self.say('Install cancelled: the ZIP stays waiting.')
            return
        if automatic and self.main.drag_in_progress():          # Z 2.20.25.28 (Luis, SERIOUS): Auto install never takes a ZIP while a mouse button is held (his own drag of the same file met it and everything froze): the ZIP stays waiting, Pull lit
            self.say(core.chatbot_texts()['auto_install_waits'])
            return
        zip_name = path.name
        self.main.guarded(lambda: self.main.install_downloaded(path, automatic))
        if not path.is_file():                                   # taken in: the file was used up
            self.waiting = None
            self.tell_pull_received(zip_name)                    # Z 2.20.25.23 (Luis): the chat is told, so it stops asking for a pull that is done
        self.pulled_ok = not path.is_file()                      # Z 2.19.126.27: the pull took the ZIP in: the card stays outlined in green until a newer card comes
        self.show_card_state()                                   # the project's version may be another now: the light and the outline follow

    @staticmethod
    def bold_width(button, word):
        """Z 2.20.25.15 (Luis, 'Sign in firs'): the width of a word in the button's font made bold (the lit button's words are bold, so the plain font measured them too narrow)."""
        font = button.font()
        font.setBold(True)
        return QFontMetrics(font).horizontalAdvance(word)

    def auto_install_on(self):
        """Auto install belongs to the main chat only: a helper's ZIP is never installed without the question. Z 2.19.126.20: it is the stored answer of THIS project (the tick of the primary in the Chatbot settings), so VFlow can have it."""
        return False if self.helper else core.chatbot_auto_install(self.project)      # Z 2.19.125: the tick is in the Zygote menu; the saved answer is the one source

    def is_up_to_date(self, path):
        """The downloaded ZIP carries the very version the project has now."""
        try:
            return core.inspect_zip(path)['version'] == core.read_version(self.project)
        except core.ZygoteError:
            return False                                         # a ZIP that cannot be read goes to the install, which says why

    def install_agreed(self):
        """The question before an install by hand (Z 2.19.108): Install this one, Always install automatically (Auto install goes ON), Just download it (the ZIP stays waiting, nothing is
        installed) or Cancel. True = install now."""
        choice = self.ask_install_choice()
        if choice == 'always':
            self.main.set_auto_install(True)                     # the Zygote menu's tick: saved, shown, and said
        elif choice == 'keep':
            self.say(core.chatbot_texts()['zip_get_kept'])
        return choice in ('once', 'always')

    def ask_install_choice(self):
        """'once', 'always', 'keep' or 'cancel'. Tests replace this."""
        texts = core.chatbot_texts()
        box = QMessageBox(self)
        box.setWindowTitle(texts['zip_get_title'])
        box.setText(texts['zip_get_ask'].replace('{chatbot}', core.chatbot_name(self.url)).replace('{name}', self.waiting.name if self.waiting else ''))
        once = box.addButton(texts['zip_get_once'], QMessageBox.AcceptRole)
        always = box.addButton(texts['zip_get_always'], QMessageBox.AcceptRole) if not self.helper else None      # Z 2.20.25.15 (Luis): 'Always install' is in the question of every project's primary chat (Auto install is the primary's tick, in the Zygote menu and the Chatbot settings); a helper never installs
        keep = box.addButton(texts['zip_get_keep'], QMessageBox.RejectRole)
        box.addButton(texts['zip_get_cancel'], QMessageBox.RejectRole)
        box.exec()
        chosen = {once: 'once', keep: 'keep'}
        if always is not None:
            chosen[always] = 'always'
        return chosen.get(box.clickedButton(), 'cancel')

    def find_download(self):
        """No ZIP is waiting: the page is asked now what its newest ZIP card says (what it told before may be old). Python decides with the ONE compare (card_is_newer rules); the page only
        reads. A page with no such card gets a toast and nothing is touched: no other control of the page is ever outlined or pressed."""
        if not self.view.isVisible():                          # Z 2.19.92: a hidden page draws no controls and cannot be searched: its tab comes forward first (a press by the person, so this is not automatic)
            self.main.bottom_tabs.setCurrentWidget(self)
        config = self.finder_config('sidebar', 'press_only')
        config['closed_only'] = True
        self.page.runJavaScript(SIDEBAR_SCRIPT.replace('__CONFIG__', json.dumps(config)), self.sidebar_checked)

    def sidebar_checked(self, answer):
        """Z 2.19.115: the sidebar was looked at (opened only when the page says it is closed, and left open: the person sees the outlined card and clicks it). Then the cards are read."""
        if self.shut or not shiboken6.isValid(self.page):          # Z 2.19.116.1: the answer came after the page was gone (shutdown): nothing to do
            return
        found = json.loads(answer) if answer else {}
        if found.get('pressed'):
            self.log_line.emit(f'Pull ZIP opened the sidebar ("{found.get("label")}", score {found.get("score")}).')
        self.page.runJavaScript(f'window.__zygoteCode = {json.dumps(core.sent_code(self.project, self.helper))}; ' + CARDS_LOOK_SCRIPT, self.card_found)       # Z 2.19.117: the sent code is told to the page, then the cards are read

    def card_found(self, answer):
        if self.shut or not shiboken6.isValid(self.page):
            return
        found = json.loads(answer) if answer else {}
        size = self.view.size()
        self.log_line.emit(f'Get ZIP read the page: cards={found.get("versions")} (top to bottom), sent code {core.sent_code(self.project, self.helper) or "none"} {"found on the card" if found.get("coded") else "not on the card"}, page window={found.get("size")}, chat view visible={self.view.isVisible()} size={size.width()}x{size.height()}'
                           + ('' if answer else ', the page gave no answer at all'))                 # the facts, for the Zygote log: a page that cannot be seen or drawn finds no control
        if not found.get('found'):
            self.say(GET_NO_CARD)
            silent = self.newer_unoffered(found.get('unoffered'))
            if silent:
                self.say(self.unoffered_words(silent) + ': it is not offered. Ask the chat to write PULL REQUEST in capital letters in the message that delivers the ZIP.')       # Z 2.20.25.39 (Luis): a press that finds nothing says WHY when the cause is the missing command
            self.log_line.emit(f'Pull ZIP: {self.finder.describe()}')          # Z 2.19.126.9: said before the chat is asked anything
            self.pull_nothing()
            return
        self.card_version = found.get('version')
        if not self.card_is_newer():
            self.say(core.chatbot_texts()['up_to_date'])
            self.pull_nothing()                                   # Z 2.19.123.3: a press on a grey Pull ZIP answers (it stays until the next click)
            return
        self.set_get_ready(True)
        self.page.runJavaScript(CARDS_WANT_SCRIPT.replace('__HOW__', 'green'))                  # this card is the one being taken: green
        auto = self.presses_download()
        self.page.runJavaScript(CARDS_GO_SCRIPT.replace('__AUTO__', 'true' if auto else 'false'), self.card_taken)

    def presses_download(self):
        """Z 2.19.126.18: Pull ZIP presses the card's Download itself, except in Zygote's own main chat with Auto install off (there the card is only outlined, and the person presses it: the core
        is never fetched by a press that did not mean to). A helper's download is only kept as its branch copy; a project's ZIP still asks before it is installed (install_agreed)."""
        return self.auto_install_on() or bool(self.helper) or self.project != core.ZYGOTE_ROOT

    def tell_pull_received(self, zip_name):
        """Z 2.20.25.23 (Luis: the chat keeps saying "make sure you pull it" after the pull): after a pull that landed, ONE fixed sentence naming the ZIP is typed into the chat and sent; the chat needs no answer. The one
        path: pull_zip, by hand or by Auto install. A chat that cannot be told (signed out, no box, not a conversation, the box busy) is said in the Log: never silent, never retried by a timer."""
        words = core.chatbot_texts()['pull_received_line'].format(name=zip_name)
        if self.page_signed_out or not core.is_chat_address(self.page_address()):
            self.say(core.chatbot_texts()['pull_received_no_box'].format(why='the page is not a signed-in conversation'))
            return
        self.log_line.emit(f'Pull received, telling the chat: {words}')
        self.type_words(words, self.pull_received_typed)

    def pull_received_typed(self, typed):
        """The sentence is in the box: Enter sends it. Not typed = it is said, nothing is sent."""
        if not typed:
            self.say(core.chatbot_texts()['pull_received_no_box'].format(why=self.typing_why or 'no chat box to type in'))
            return
        self.view.setFocus()
        self.press_enter()
        self.note_event('pull_received')

    def pull_nothing(self):
        """Z 2.19.124.1: a press by the person on a grey Pull ZIP: the toast says what happens, and the chat is asked whether a ZIP is ready (one short line, typed and sent). A press the rebase made
        itself, a page that is not a conversation, a signed-out page, a box still busy or a question already being typed ask nothing."""
        texts = core.chatbot_texts()
        if not self.find_automatic and self.buttons.base_missing():           # Z 2.19.126.37: a lit Pull of a missing LAST_SENT.zip that finds NOTHING waiting is done by that press: Push ZIP then sends the whole project and makes the copy (no dead end)
            self.base_pulled = True
            self.buttons.show()
            self.main.show_click_toast(texts['pull_nothing_base_toast'].format(name=self.bubble_name()), self.window())
            self.say(texts['pull_nothing_base_toast'].format(name=self.bubble_name()))
        else:
            self.main.show_click_toast(texts['pull_nothing_toast'], self.window())
        if self.find_automatic or self.asking or self.waiting_for_box or self.page_signed_out or not core.is_chat_address(self.page_address()):
            return
        self.asking = True
        ask = texts['pull_ask_line'].format(version=core.read_version(self.project) or 'no version')          # Z 2.20.25.29 (Luis): the asking Zygote always names its own version; the chat answers only with a higher one
        self.log_line.emit(f'Pull ZIP asks the chat: {ask}')
        self.type_words(ask, self.pull_ask_typed)

    def pull_ask_typed(self, typed):
        """The question is in the box: Enter sends it. Not typed = nothing is sent, and it is said."""
        self.asking = False
        if not typed:
            self.say(core.chatbot_texts()['box_busy'])
            return
        self.view.setFocus()
        self.press_enter()
        self.pull_asked = True
        self.reply_told = None                                   # a new question: its answer is read afresh
        self.note_event('pull_asked')
        self.say('Pull ZIP asked the chat whether a ZIP is ready.')

    PULL_PAUSE_MS = 1500                                       # Z 2.19.123.3: the one pause (approved by the person): after the press, the page gets this long to begin the download before the toast asks for a click

    def pull_waits(self, pressed):
        """Zygote found the card: the download is expected. Pressed by Zygote: after the pause, no download yet = the toast asks the person to click Download. Not pressed: the toast at once.
        The light stays on until the file is in the downloads (download_finished), and the toast goes the moment the download starts."""
        self.pull_pending = True
        if pressed:
            QTimer.singleShot(self.PULL_PAUSE_MS, self.pull_still_waiting)
        else:
            self.pull_still_waiting()

    def pull_still_waiting(self):
        if self.shut or not shiboken6.isValid(self.page) or not self.pull_pending:
            return
        self.main.show_click_toast(core.chatbot_texts()['pull_click_toast'], self.window())      # Z 2.19.123.4: over THIS chat's window (a torn helper hid the toast behind it)

    def pull_started(self):
        if self.pull_pending:
            self.pull_pending = False
            self.main.close_toast()

    def card_taken(self, answer):
        found = json.loads(answer) if answer else {}
        if found.get('found'):
            self.pull_waits(bool(found.get('pressed')))
        if found.get('pressed'):
            self.say(f'Pressed the Download button of the newest ZIP card ({found.get("words")}). The install follows when the file arrives.')
        elif found.get('control'):
            control = found['control']
            self.say(f'Found the Download button of the newest ZIP card ({found.get("words")}), label "{control.get("label")}", score {control.get("score")}, but it was not pressed: it is outlined in orange, press it yourself.')
            self.log_line.emit(f'Download control found: label="{control.get("label")}" score={control.get("score")} sure={control.get("sure")}')
        elif found.get('waiting'):
            for line in found.get('controls') or ['(the card holds no control at all)']:
                self.log_line.emit(f'ZIP card control: {line}')                     # the Log shows what the card really holds, so the real Download can be told
            self.say(f'No Download button in the newest ZIP card ({found.get("words")}) yet. Zygote sent the mouse-over and presses the button the moment it shows. If it never shows, press it yourself: the card is outlined in green.')

    def auto_send_on(self):
        """Press Enter after the typing? This company's Auto send tick (Chatbot settings, off until ticked); a helper follows the company of its own chat. 'This time only' presses Enter once."""
        return True if self.once_send else core.auto_send_allowed(self.project, self.url)

    # ---- the page's address -----------------------------------------------------------------------------------------------
    def title_changed(self, title):
        """The page's title: a Log line, and on a conversation page the conversation's name is kept next to its address (Z 2.19.104)."""
        self.say(f'Page title: {title}')
        self.buttons.page_moved('title')
        address = self.page.url().toString()
        if self.url and core.chat_address_ok(self.url, address):
            core.set_chat_title(self.project, self.url, title)
            core.remember_chat_title(self.project, self.url, core.chat_title(self.project, self.url))

    def url_changed(self, url):
        """The page moved to another address: a chat page of the same site becomes the saved address of this project (sign-in and other pages never do)."""
        address = url.toString()
        self.buttons.page_moved('url')                                             # Z 2.19.125: the ONE entry of the buttons: the new address, the page read, both buttons
        if self.url and core.chat_address_ok(self.url, address):
            core.remember_chat(self.project, address)             # Z 2.19.107.1: the site's shared history of conversations (primary and helpers read the same list)
        if self.helper:                                          # a helper saves ITS address in its own record, never the project's chosen chat address
            if self.url and core.chat_address_ok(self.url, address):
                if address != self.url:
                    self.forget_old_conversation()               # Z 2.19.107.1: the page followed the thread: the cards of the thread it left do not count (a card named HANDOFF did not light in the new thread)
                self.url = address
                core.update_helper(self.project, self.helper, url=address)
                self.heard.emit(f'Saved chat address: {address}')
            return
        if self.url and core.chat_address_ok(self.url, address) and address != self.url:
            self.forget_old_conversation()
            if core.set_chosen_chatbot_url(self.project, address):
                self.url = address
                self.heard.emit(f'Saved chat address: {address}')

    def show_loading(self):
        """Z 2.19.126.75: the eye over the page and the toast, until the page says it has loaded (or did not load)."""
        self.loading_eye.begin('Loading the chatbot \u2026')
        self.main.show_toast('Loading chatbots \u2026', seconds=3)
        QApplication.processEvents()                              # paint the eye now: the load below may keep the window busy

    def page_loaded(self, ok):
        """The page's own scripts start (follow the bottom; the first-connection words). The saved address did not load: the front page of the same site opens instead, once, and the Log says so."""
        self.loading_eye.end()                                    # Z 2.19.126.75: loaded or not, the eye goes (ONE end point: Z 2.19.126.76)
        if not ok:
            self.say('LOADING FAILED: the chat page did not load. The cover is lifted so you can see the page; check the address and the network.')
        if ok:
            self.buttons.page_moved('loaded')
            self.page.runJavaScript(FOLLOW_SCRIPT)
            self.page.runJavaScript(cards_script(core.read_version(self.project), self.project))
            self.page.runJavaScript(FOLLOW_SET_SCRIPT.replace('__ON__', 'true' if core.chatbot_follow(self.project) else 'false'))
            self.page.runJavaScript(GO_TOP_SCRIPT)                # Z 2.19.126.83 (experiment, Luis): every page load starts at the top
            if self.hello_due:
                self.check_before_hello()
        if ok or self.fell_back:
            return
        start = QUrl(self.url).resolved(QUrl('/'))
        if start == QUrl(self.url):
            return
        self.fell_back = True
        self.say(f'The saved chat address did not load: the front page {start.toString()} opens instead.')
        self.view.load(start)

    # ---- closing ----------------------------------------------------------------------------------------------------------
    def close_for_zygote(self):
        """Zygote (or another project) ends this panel: the project's record keeps it "open", so a normal start opens it again."""
        self.shutdown(False)

    def close_by_person(self):
        """The person closed the tab: it stays closed at the next start."""
        self.shutdown(True)

    def shutdown(self, person_closed):
        if self.shut:
            return
        HOLD.release(id(self))                                 # Z 2.20.25.29: a closed window never keeps the mute
        self.shut = True
        self.fetch_end('The chat page was closed.', True)
        self.end_core_toast()                               # Z 2.19.126.48: a closed panel never leaves the toast behind
        self.closing.emit()
        self.chat_zoom.close()
        resting = ChatZoom.rest(list(ChatZoom.LIVE))
        self.destroyed.connect(functools.partial(ChatZoom.resume, resting))
        if person_closed and not self.helper:                      # a helper's tab closing says nothing about the main chat's "open" record
            core.set_chatbot_open(self.project, False)
        self.hide()                                              # nothing paints a page that has no page any more
        self.page.blockSignals(True)                             # whatever the page or the profile still says is not heard any more (a late "did not load" must not load anything)
        if pages_using(self.profile) <= 1:
            self.profile.blockSignals(True)
        self.view.setPage(None)                                  # the page first, then the profile (it follows when the page is gone, see release_profile): the web engine's helper processes end with them
        self.page.destroyed.connect(functools.partial(bury, self))
        self.page.deleteLater()
        self.closed.emit()
