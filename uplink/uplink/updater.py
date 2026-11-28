"""Self-update of the Flipper app over BLE.

Checks the latest GitHub release of liullinil/flipper-dedsec. When the Flipper reports an older
version (V|x.y.z) we advertise it (N|tag|size); when the Flipper asks (U|tag) we download the
.fap and stream it as base64 chunks inside a small ack window:

    UB|tag|size|crc32   -> Flipper opens <its path>.new, answers UA|0
    UD|offset|base64    -> Flipper writes, answers UA|<bytes written>
    UE|tag              -> Flipper checks size + CRC-32, swaps the file in and relaunches

Lost chunks are re-sent (go-back-N) after a short silence; a long stall aborts the transfer.
"""
import base64
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import ssl
import sys
import threading
import time
import urllib.request
import zlib

REPO = "liullinil/flipper-dedsec"
ASSET = "dedsec_uplink.fap"
COMPANION_ASSET = "DedSecUplink.exe"
COMPANION_VERSION = "1.9.0"
CHECK_EVERY = 5 * 60       # seconds between successful release checks
CHECK_RETRY = 60           # retry sooner when the PC started offline
CHUNK = 192                # raw bytes per chunk (256 base64 chars, fits the Flipper's line buffer)
WINDOW = 4                 # chunks in flight for apps from 1.2.0 on
OLD_APP_WINDOW = 1         # before 1.2.0 the app's BLE thread blocks when it gets data too fast
RETRANSMIT_AFTER = 2.0     # seconds without ack progress -> resend from the last ack
GIVE_UP_AFTER = 30.0       # seconds without the ack count growing -> abort
AUTO_RETRY = 10 * 60       # seconds before pushing the same update again after a failed attempt

log = logging.getLogger("uplink.update")


def parse_version(text):
    nums = [int(x) for x in re.findall(r"\d+", text or "")[:3]]
    return tuple(nums + [0] * (3 - len(nums)))


def open_release_url(request, timeout):
    if sys.version_info >= (3, 10):
        import truststore
        context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    else:
        # Python 3.9 lacks the chain APIs used by truststore. Keep the system
        # roots and supplement its OpenSSL verifier with Mozilla's root store.
        import certifi
        context = ssl.create_default_context()
        context.load_verify_locations(cafile=certifi.where())
    return urllib.request.urlopen(request, timeout=timeout, context=context)


def release_asset(repo, release, name, max_size):
    tag = release["tag_name"]
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError("Unexpected release tag")
    asset = next((a for a in release["assets"] if a.get("name") == name), None)
    if not asset:
        return None
    url = f"https://github.com/{repo}/releases/download/{tag}/{name}"
    digest = asset.get("digest") or ""
    if (asset.get("browser_download_url") != url or
            not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest) or
            not 0 < asset["size"] <= max_size):
        raise ValueError(f"Invalid GitHub release metadata for {name}")
    return {"tag": tag, "url": url, "size": asset["size"], "sha256": digest[7:].lower()}


def download_asset(asset):
    req = urllib.request.Request(asset["url"], headers={"User-Agent": "dedsec-uplink"})
    with open_release_url(req, timeout=120) as response:
        data = response.read(asset["size"] + 1)
    if len(data) != asset["size"] or hashlib.sha256(data).hexdigest() != asset["sha256"]:
        raise ValueError("Release asset size or SHA-256 mismatch")
    return data


class Updater:
    def __init__(self, repo=REPO):
        self.repo = repo
        self.lock = threading.Lock()
        self.flipper_version = None
        self.latest = None          # {"tag", "url", "size"}
        self.latest_companion = None
        self.latest_firmware = None
        self.next_check = 0.0
        self.checking = False
        self.on_change = None
        self.auto_retry_at = 0.0    # next automatic push to an older Flipper app
        self.requesting = False     # a download for the Flipper is running
        self._reset()

    def _reset(self):
        self.active = False
        self.data = b""
        self.tag = ""
        self.began = self.ready = self.ended = False
        self.sent = self.acked = 0
        self.began_t = self.progress_t = self.stall_t = 0.0
        self.window = WINDOW
        self.logged_pct = 0
        self.ub_sent = 0

    # ------------------------------------------------------------------ release check
    def check_async(self, force=False):
        with self.lock:
            if self.checking or (not force and time.monotonic() < self.next_check):
                return
            self.checking = True
        threading.Thread(target=self._check, name="release-check", daemon=True).start()

    def _check(self):
        delay = CHECK_RETRY
        try:
            req = urllib.request.Request(
                f"https://api.github.com/repos/{self.repo}/releases/latest",
                headers={"User-Agent": "dedsec-uplink", "Accept": "application/vnd.github+json"})
            with open_release_url(req, timeout=15) as resp:
                rel = json.load(resp)
            asset = release_asset(self.repo, rel, ASSET, 512 * 1024)
            companion = release_asset(self.repo, rel, COMPANION_ASSET, 128 * 1024 * 1024)
            bundle_name = f"dedsec-f7-{rel['tag_name'][1:]}.tgz"
            firmware = release_asset(self.repo, rel, bundle_name, 64 * 1024 * 1024)
            with self.lock:
                changed = (asset, companion, firmware) != (self.latest, self.latest_companion, self.latest_firmware)
                self.latest, self.latest_companion = asset, companion
                self.latest_firmware = firmware
            if changed:
                log.info("update feed: %s", rel["tag_name"])
            delay = CHECK_EVERY
        except Exception as exc:
            log.warning("release check failed: %s", exc)
        finally:
            with self.lock:
                self.next_check = time.monotonic() + delay
                self.checking = False
            if self.on_change:
                try:
                    self.on_change()
                except Exception:
                    log.debug("update menu refresh failed", exc_info=True)

    def set_flipper_version(self, version):
        if version != self.flipper_version:
            log.info("flipper app version %s", version)
        self.flipper_version = version

    def advert(self):
        """N|tag|size while the Flipper runs an older version."""
        with self.lock:
            latest = self.latest
            if self.active or not latest or not self.flipper_version:
                return []
            if parse_version(latest["tag"]) <= parse_version(self.flipper_version):
                return []
            return [f"N|{latest['tag']}|{latest['size']}"]

    def auto_flipper(self):
        """Push the latest release to an older Flipper app on our own (called once a second
        while linked). A failed or cancelled attempt is retried after AUTO_RETRY."""
        with self.lock:
            if self.active or not self.latest or not self.flipper_version:
                return False
            tag = self.latest["tag"]
            if parse_version(tag) <= parse_version(self.flipper_version):
                return False
            now = time.time()
            if now < self.auto_retry_at:
                return False
            self.auto_retry_at = now + AUTO_RETRY
        log.info("flipper runs %s, installing %s automatically", self.flipper_version, tag)
        threading.Thread(target=self.request, args=(tag,), name="flipper-update",
                         daemon=True).start()
        return True

    def flipper_update_available(self):
        with self.lock:
            return bool(self.latest and self.flipper_version and
                        parse_version(self.latest["tag"]) > parse_version(self.flipper_version))

    def companion_update_available(self):
        with self.lock:
            return bool(self.latest_companion and
                        parse_version(self.latest_companion["tag"]) > parse_version(COMPANION_VERSION))

    def version_status(self):
        with self.lock:
            flipper = self.flipper_version or "?"
            latest = self.latest["tag"] if self.latest else "?"
            companion_latest = self.latest_companion["tag"] if self.latest_companion else latest
            return f"Companion v{COMPANION_VERSION} · Flipper v{flipper} · latest {companion_latest}"

    def request_flipper_update(self):
        with self.lock:
            latest = self.latest
            version = self.flipper_version
            if not latest or not version or parse_version(latest["tag"]) <= parse_version(version):
                return False
        threading.Thread(target=self.request, args=(latest["tag"],), daemon=True).start()
        return True

    def install_companion_async(self, target_path, callback):
        """Download the release EXE and call callback(temp_path, error)."""
        with self.lock:
            latest = dict(self.latest_companion or {})
        if not latest:
            callback(None, "no companion release is known")
            return

        def worker():
            temp_path = target_path + ".new"
            try:
                failed = Path(target_path + ".failed-update")
                if (failed.is_file() and time.time() - failed.stat().st_mtime < AUTO_RETRY
                        and failed.read_text(encoding="ascii").strip().lower() == latest["sha256"]):
                    raise RuntimeError("Previous launch failed; retrying after cooldown")
                data = download_asset(latest)
                with open(temp_path, "wb") as fh:
                    fh.write(data)
                    fh.flush()
                    os.fsync(fh.fileno())
            except Exception as exc:
                log.warning("companion update download failed: %s", exc)
                callback(None, str(exc))
            else:
                callback(temp_path, None)

        threading.Thread(target=worker, name="companion-update", daemon=True).start()

    # ------------------------------------------------------------------ transfer
    def request(self, tag):
        """Start a transfer of the latest release (runs in a worker thread: it downloads). Both the
        Flipper (U|tag) and auto_flipper() call it; only one transfer runs at a time."""
        with self.lock:
            latest = self.latest
            if self.active or self.requesting:
                return
            self.requesting = True
        try:
            if not latest or tag != latest["tag"] or not self.flipper_update_available():
                log.warning("no matching Flipper update for %s", tag)
                return
            try:
                data = download_asset(latest)
            except Exception as exc:
                log.warning("download failed: %s", exc)
                return
            self._start(latest, data)
        finally:
            with self.lock:
                self.requesting = False

    def _start(self, latest, data):
        with self.lock:
            self._reset()
            self.active = True
            self.data = data
            self.tag = latest["tag"]
            old_app = parse_version(self.flipper_version) < (1, 2, 0)
            self.window = OLD_APP_WINDOW if old_app else WINDOW
            self.stall_t = time.time()
        log.info("sending %s to the flipper: %d bytes, crc %08x, window %d",
                 self.tag, len(data), zlib.crc32(data) & 0xFFFFFFFF, self.window)

    def on_ack(self, written):
        with self.lock:
            if not self.active:
                return
            if written < 0:
                log.warning("flipper rejected the update")
                self._reset()
                return
            now = time.time()
            if not self.ready:
                log.info("flipper accepted %s, sending (ack %d)", self.tag, written)
            self.ready = True
            if written > self.acked:
                self.acked = written
                self.progress_t = self.stall_t = now
                pct = written * 100 // max(1, len(self.data))
                if pct >= self.logged_pct + 10:
                    self.logged_pct = pct - pct % 10
                    log.info("update %s: %d%% (%d/%d)", self.tag, pct, written, len(self.data))
            if not self.progress_t:
                self.progress_t = now

    def urgent(self):
        """Lines to send right now (called every ~20-50 ms by the link)."""
        out = []
        with self.lock:
            if not self.active:
                return out
            now = time.time()
            size = len(self.data)
            if not self.began:
                out.append(f"UB|{self.tag}|{size}|{zlib.crc32(self.data) & 0xFFFFFFFF}")
                self.began, self.began_t = True, now
                self.ub_sent += 1
                if self.ub_sent > 1:
                    log.info("no answer to the update start, asking again (%d)", self.ub_sent)
                return out
            if not self.ready:
                if now - self.stall_t > GIVE_UP_AFTER:
                    log.warning("the flipper never answered the update start, giving up")
                    self._reset()
                elif now - self.began_t > 5:          # no answer to UB: try again
                    self.began = False
                return out
            if now - self.stall_t > GIVE_UP_AFTER:
                # stall_t moves only when the Flipper acknowledges new bytes: retransmissions
                # must not keep a dead transfer alive forever
                log.warning("update stalled at %d/%d, giving up", self.acked, size)
                self._reset()
                return out
            if self.sent > self.acked and now - self.progress_t > RETRANSMIT_AFTER:
                self.sent = self.acked               # go-back-N
                self.progress_t = now
            while self.sent < size and self.sent - self.acked < self.window * CHUNK:
                chunk = self.data[self.sent:self.sent + CHUNK]
                out.append(f"UD|{self.sent}|{base64.b64encode(chunk).decode('ascii')}")
                self.sent += len(chunk)
            if self.acked >= size and not self.ended:
                out.append(f"UE|{self.tag}")
                self.ended = True
                log.info("update %s delivered", self.tag)
                self._reset()
        return out

    def busy(self):
        """True while a transfer runs (the regular frame pauses so the Flipper keeps up)."""
        return self.active

    def progress(self):
        """(tag, percent) of the running transfer, or None."""
        with self.lock:
            if self.active and self.data:
                return self.tag, self.acked * 100 // len(self.data)
            return None

    def status(self):
        with self.lock:
            if self.active and self.data:
                return f"updating {self.tag} {self.acked * 100 // len(self.data)}%"
            if self.latest:
                return f"latest {self.latest['tag']}"
            return ""
