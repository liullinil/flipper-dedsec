"""Schedule unattended companion and firmware updates, including the first startup check."""
import logging
import sys
import threading
import time

from .firmware_rpc import device_operation
from .frozen import apply_companion_update
from .updater import AUTO_RETRY

log = logging.getLogger("uplink.update")
UPDATE_TICK = 10


class AutomaticUpdates:
    def __init__(self, feed):
        self.updater = feed.updater
        self.firmware = feed.auto_firmware
        self.wake = threading.Event()
        self.downloading = False
        self.ready = None
        self.retry_at = 0.0

    def downloaded(self, temp_path, error):
        self.ready = temp_path
        self.downloading = False
        if error:
            self.retry_at = time.monotonic() + AUTO_RETRY
            log.warning("companion update failed: %s", error)
        self.wake.set()

    def tick(self, quit_app, transfers_busy, paused):
        self.updater.check_async()
        if transfers_busy or self.updater.busy():
            return
        if self.ready:
            if device_operation.acquire(blocking=False):
                try:
                    apply_companion_update(self.ready, quit_app)
                except Exception as exc:
                    self.downloaded(None, str(exc))
                finally:
                    device_operation.release()
            return
        if self.downloading:
            return
        # Install the newer companion before attempting its firmware format.
        if (getattr(sys, "frozen", False) and self.updater.companion_update_available()
                and time.monotonic() >= self.retry_at):
            if not self.firmware.busy:
                self.downloading = True
                log.info("installing companion %s automatically", self.updater.latest_companion["tag"])
                self.updater.install_companion_async(sys.executable, self.downloaded)
            return
        self.firmware.tick(self.updater.latest_firmware, paused=paused)

    def run(self, stopping, quit_app, transfers_busy, link):
        while not stopping.is_set():
            self.wake.clear()
            try:
                self.tick(quit_app, transfers_busy(), link.paused)
            except Exception:
                log.exception("automatic update check failed")
            if not stopping.is_set():
                self.wake.wait(UPDATE_TICK)
