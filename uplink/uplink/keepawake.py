"""Keep Windows awake and unlocked while the Flipper (the key) is connected.

The owner wanted the PC to stay awake and never slip to the lock screen while their Flipper -- the
key -- is linked over Bluetooth: you are sitting at the desk with the key in reach, so the machine
should not doze off or auto-lock under you.  The moment the key goes away the request is dropped and
the PC sleeps and locks on its own schedule again (which is also what lets an auto-blackout, and
Windows' own lock, take over once you have actually walked off).

The mechanism is ``SetThreadExecutionState`` with ``ES_CONTINUOUS | ES_SYSTEM_REQUIRED |
ES_DISPLAY_REQUIRED``.  It is a transient request, not a persistent system setting: nothing is
written to the registry or power plan, so there is nothing to restore and nothing left behind if the
companion ever crashes -- the flag is dropped automatically when the process exits.  It marks the
system and the display as in use, so Windows holds off sleep, display-off and the screensaver, and
therefore the inactivity lock that rides on them.  On a default Windows 11 the only automatic lock is
"require sign-in when the PC wakes from sleep", so keeping it from sleeping keeps it from locking.

Note on threads: the flag lives on the thread that set it and is released when that thread changes it
or exits.  :meth:`set_linked` is therefore always driven from the one long-lived BLE link thread (via
``Feed.on_link``), so the request persists across reconnects and is cleared on the same thread when
the link drops.
"""
import ctypes
import logging
import os

log = logging.getLogger("uplink.keepawake")

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

AWAKE = ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
RELEASE = ES_CONTINUOUS


def _os_apply(flags):
    """Ask Windows to enter ``flags``; returns the previous state (0 on failure), None off-Windows."""
    if os.name != "nt":
        return None
    from ctypes import wintypes
    return ctypes.windll.kernel32.SetThreadExecutionState(wintypes.DWORD(flags))


class KeepAwake:
    """Hold the PC awake while the key is connected.

    ``enabled`` comes from config (``keep_awake``, on by default); set it False to let the PC sleep
    and lock as usual even with the Flipper linked.  ``apply_state`` is injectable for tests."""

    def __init__(self, enabled=True, apply_state=_os_apply):
        self.enabled = bool(enabled)
        self._apply = apply_state
        self.active = False

    def set_linked(self, up):
        """``up`` is True while the key is connected.  Idempotent; safe to call on every status."""
        want = bool(up) and self.enabled
        if want == self.active:
            return
        try:
            self._apply(AWAKE if want else RELEASE)
        except Exception:
            log.debug("keep-awake toggle failed", exc_info=True)
            return
        self.active = want
        log.info("keep-awake %s (key %s)", "on" if want else "off",
                 "connected" if up else "gone")

    def release(self):
        """The companion is quitting or the link is down: let the PC sleep and lock on its own."""
        self.set_linked(False)
