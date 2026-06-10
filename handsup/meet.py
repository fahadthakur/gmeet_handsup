"""Google Meet tab detection and raise-hand triggering via AppleScript.

Works with any Chromium browser that ships Chrome's AppleScript dictionary
(Google Chrome, Brave Browser, Microsoft Edge, Chromium, Arc).
"""

import re
import subprocess
from dataclasses import dataclass

# Real meetings look like meet.google.com/abc-defg-hij; this filters out the
# landing page, /new, calendar redirects, etc.
MEETING_URL = re.compile(r"https://meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}")

_FIND_TAB = """
if application "{browser}" is not running then return ""
tell application "{browser}"
  set winIdx to 0
  repeat with w in windows
    set winIdx to winIdx + 1
    set tabIdx to 0
    repeat with t in tabs of w
      set tabIdx to tabIdx + 1
      set u to URL of t
      if u starts with "https://meet.google.com/" then
        set isActive to "0"
        if (winIdx is 1) and (active tab index of window 1 is tabIdx) then set isActive to "1"
        return (winIdx as text) & "|" & (tabIdx as text) & "|" & isActive & "|" & u
      end if
    end repeat
  end repeat
end tell
return ""
"""

# ⌃⌘H is Google Meet's raise/lower hand shortcut on macOS. System Events can
# only type into the frontmost app, so the Meet tab must be focused — but when
# it already is (the common case mid-meeting), the focus dance and its settle
# delay are skipped, saving ~200 ms.
_KEYSTROKE = """
set needFocus to true
tell application "{browser}"
  if frontmost then
    if (index of front window is {win}) and (active tab index of window {win} is {tab}) then
      set needFocus to false
    end if
  end if
  if needFocus then
    set active tab index of window {win} to {tab}
    set index of window {win} to 1
    activate
  end if
end tell
if needFocus then delay 0.08
tell application "System Events" to keystroke "h" using {{command down, control down}}
"""

_RAISE_HAND_JS = (
    "(function(){var bs=document.querySelectorAll('button[aria-label]');"
    "for(var i=0;i<bs.length;i++){var l=bs[i].getAttribute('aria-label');"
    "if(/raise hand/i.test(l)&&!/lower/i.test(l)){bs[i].click();return 'ok';}}"
    "return 'notfound';})()"
)

_EXEC_JS = """
tell application "{browser}"
  execute tab {tab} of window {win} javascript "{js}"
end tell
"""


@dataclass
class MeetTab:
    window: int
    tab: int
    url: str
    is_active: bool = False  # the active tab of the front browser window


# AppleScript application name -> bundle id, for the instant frontmost check.
_BUNDLE_IDS = {
    "Google Chrome": "com.google.Chrome",
    "Brave Browser": "com.brave.Browser",
    "Microsoft Edge": "com.microsoft.edgemac",
    "Chromium": "org.chromium.Chromium",
    "Arc": "company.thebrowser.Browser",
}


def _osascript(script: str, timeout: float = 5.0) -> str:
    proc = subprocess.run(
        ["osascript", "-"],
        input=script,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"osascript failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def find_meet_tab(browser: str) -> MeetTab | None:
    """Return the first tab that is inside an actual Meet meeting, else None."""
    out = _osascript(_FIND_TAB.format(browser=browser))
    if not out or "|" not in out:
        return None
    win, tab, active, url = out.split("|", 3)
    if not MEETING_URL.match(url):
        return None
    return MeetTab(window=int(win), tab=int(tab), url=url, is_active=active == "1")


def _browser_is_frontmost(browser: str) -> bool:
    from AppKit import NSWorkspace

    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is None:
        return False
    bundle = _BUNDLE_IDS.get(browser)
    return app.bundleIdentifier() == bundle if bundle else app.localizedName() == browser


def _post_keystroke_cgevent() -> None:
    """Post ⌃⌘H directly to the HID event tap. ~5 ms vs ~100 ms for osascript."""
    import Quartz

    KEY_H = 4  # kVK_ANSI_H
    flags = Quartz.kCGEventFlagMaskControl | Quartz.kCGEventFlagMaskCommand
    for down in (True, False):
        ev = Quartz.CGEventCreateKeyboardEvent(None, KEY_H, down)
        Quartz.CGEventSetFlags(ev, flags)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)


def raise_hand(browser: str, meet_tab: MeetTab, method: str = "keystroke") -> None:
    """Toggle Meet's raise-hand state on the given tab.

    Note: ⌃⌘H and the button click both *toggle* — calling this twice in
    quick succession lowers the hand again. The service's cooldown guards this.
    """
    if method == "keystroke" and meet_tab.is_active and _browser_is_frontmost(browser):
        # Meet tab already focused (cached state, <= one poll interval old):
        # skip AppleScript entirely and post the keystroke directly.
        try:
            _post_keystroke_cgevent()
            return
        except Exception:
            pass  # fall through to the AppleScript path
    if method == "javascript":
        result = _osascript(
            _EXEC_JS.format(browser=browser, win=meet_tab.window,
                            tab=meet_tab.tab, js=_RAISE_HAND_JS.replace('"', '\\"'))
        )
        if result != "ok":
            raise RuntimeError(
                "Raise-hand button not found via JavaScript; falling back to "
                "keystroke requires trigger_method='keystroke'"
            )
    else:
        _osascript(
            _KEYSTROKE.format(browser=browser, win=meet_tab.window, tab=meet_tab.tab)
        )
