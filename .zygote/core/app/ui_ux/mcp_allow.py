"""The Always allow box of the MCP controls panel (Z 2.19.126.65): a script for the chat page that presses the page's own Allow button on a permission card of the Zygote connector, as the person would.
It is a page event (a MutationObserver inside the page), never a Zygote timer. It acts only on a card whose text names Zygote, and only on the button "Allow once".
It runs only while the box is ticked and MCP is on; untick, MCP off, or a page reload ends it. Nothing here starts a process."""

START_SCRIPT = """(function () {
  if (window.__zygoteAllow) { return 'already on'; }
  function press() {
    var buttons = document.querySelectorAll('button');
    for (var i = 0; i < buttons.length; i++) {
      var button = buttons[i];
      if ((button.textContent || '').trim() !== 'Allow once' || button.dataset.zygotePressed) { continue; }
      var card = button;
      for (var up = 0; up < 8 && card.parentElement; up++) { card = card.parentElement; }
      var near = button;
      for (var step = 0; step < 6 && near.parentElement; step++) {
        near = near.parentElement;
        if ((near.innerText || '').indexOf('Zygote') >= 0) { button.dataset.zygotePressed = '1'; button.click(); break; }
      }
    }
  }
  var observer = new MutationObserver(press);
  observer.observe(document.body, {childList: true, subtree: true});
  window.__zygoteAllow = observer;
  press();
  return 'on';
})()"""

STOP_SCRIPT = """(function () {
  if (window.__zygoteAllow) { window.__zygoteAllow.disconnect(); delete window.__zygoteAllow; return 'off'; }
  return 'was off';
})()"""
