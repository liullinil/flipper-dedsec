"""Automatically install verified releases on an idle Flipper running DedSec firmware."""
import asyncio
from contextlib import asynccontextmanager
import json
import logging
from pathlib import Path
import re
import tempfile
import threading
import time

from bleak import BleakClient
from serial import Serial

from . import config, files, firmware_ota
from .firmware_rpc import FirmwareRpc, device_operation
from .paired_ble import authenticated_bond
from .script_library import UsbStorageRpc, usb_devices
from .updater import download_asset, parse_version


log = logging.getLogger("uplink.firmware")
MIN_CHARGE = 20
# A bumped release or a different physical Flipper is immediately eligible.
POLL_SECONDS = 60
CURRENT_POLL = 5 * 60
REBOOT_GRACE = 10 * 60
MAX_BACKOFF = 24 * 60 * 60


class Deferred(Exception):
    """A normal device condition which should be checked again later."""


async def check_idle(rpc):
    if await rpc.loader_busy():
        raise Deferred("Firmware: waiting for the Flipper home screen")
    await check_charge(rpc)


async def check_charge(rpc):
    power = await rpc.properties(44, 45)
    try:
        charge = int(power["charge_level"])
    except (KeyError, TypeError, ValueError):
        raise Deferred("Firmware: waiting for battery information")
    if charge < MIN_CHARGE:
        raise Deferred(f"Firmware: battery {charge}%, waiting for {MIN_CHARGE}%")


@asynccontextmanager
async def usb_session(port):
    with Serial(port, baudrate=230400, timeout=0.15, write_timeout=5) as serial:
        rpc = UsbStorageRpc(serial)
        rpc.start_serial()
        try:
            yield rpc
        finally:
            try:
                rpc.stop_serial()
            except OSError:
                pass  # the updater may already have rebooted the USB peripheral


@asynccontextmanager
async def ble_session(device):
    async with BleakClient(device, timeout=30) as client:
        rpc = FirmwareRpc(client)
        await rpc.start()
        yield rpc


class AutoFirmware:
    def __init__(self, enabled=True, state_file=None):
        self.enabled = enabled
        self.state_file = Path(state_file or Path(config.APP_DIR) / "firmware-installs.json")
        self.status = ""
        self.worker = None
        self.stopped = threading.Event()
        self.next_check = 0
        self.tag = None
        self.peer = None   # firmware, hardware UID, stock BLE address (from bonded Uplink FAP)
        self.handoff = None  # uid, release, expiry; survives the change of BLE profile
        self.package = None

    @property
    def busy(self):
        return self.worker is not None and self.worker.is_alive()

    def stop(self):
        self.stopped.set()

    def report(self, parts):
        if (len(parts) == 5 and re.fullmatch(r"dedsec-\d+\.\d+\.\d+", parts[2]) and
                re.fullmatch(r"[0-9A-F]{16}", parts[3]) and
                re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", parts[4])):
            self.peer = tuple(parts[2:])

    def disconnect(self):
        if self.peer:
            self.next_check = 0
        self.peer = None

    def handoff_line(self):
        if (self.enabled and not self.stopped.is_set() and self.peer and self.handoff and
                self.peer[1] == self.handoff[0] and self.handoff[2] > time.monotonic()):
            return "FW_HOME|" + self.handoff[1]
        return None

    def _status(self, text):
        if self.status != text:
            self.status = text
            log.info("%s", text)

    def tick(self, asset, paused=False):
        if not self.enabled or self.stopped.is_set() or not asset or self.busy:
            return
        if paused:
            self.handoff = None
            return
        if asset["tag"] != self.tag:
            self.tag = asset["tag"]
            self.next_check = 0
            self.package = None
            self.handoff = None
        if time.monotonic() < self.next_check:
            return
        self.next_check = time.monotonic() + POLL_SECONDS
        self.worker = threading.Thread(target=self._run, args=(dict(asset),),
                                       name="firmware-auto", daemon=True)
        self.worker.start()

    def _run(self, asset):
        if not device_operation.acquire(blocking=False):
            self.next_check = 0
            return
        try:
            asyncio.run(self._discover_and_install(asset))
        except Deferred as exc:
            self._status(str(exc))
        except Exception as exc:
            self._status(f"Firmware: will retry ({str(exc) or type(exc).__name__})")
        finally:
            device_operation.release()

    def _request_home(self, peer, tag):
        self.handoff = (peer[1], tag, time.monotonic() + 45)
        self.next_check = time.monotonic() + 10
        raise Deferred("Firmware: returning Uplink to the stock update service")

    def _package(self, asset):
        if self.stopped.is_set():
            raise Deferred("Firmware: stopped before installation")
        if self.package is None or self.package[0] != asset["sha256"]:
            self._status(f"Firmware: downloading {asset['tag']}")
            package = firmware_ota.Package(download_asset(asset))
            if package.version != "dedsec-" + asset["tag"][1:]:
                raise ValueError("Firmware manifest version differs from the GitHub release")
            self.package = (asset["sha256"], package)
        return self.package[1]

    @staticmethod
    def _attempts(entries, uid, tag):
        last = entries.get(uid, {})
        if last.get("tag") != tag:
            return 0
        attempts = last["attempts"]
        delay = min(MAX_BACKOFF, REBOOT_GRACE * 2 ** min(attempts - 1, 8))
        elapsed = time.time() - last["time"]
        if 0 <= elapsed < delay:
            raise Deferred(f"Firmware: awaiting {tag} after reboot; retry in {int(delay-elapsed)}s")
        return attempts

    async def _discover_and_install(self, asset):
        ports = usb_devices()
        if len(ports) > 1:
            raise Deferred("Firmware: multiple USB Flippers; choose one for a manual update")
        if ports:
            async with usb_session(ports[0].device) as rpc:
                await self.update_device(rpc, asset)
            return

        peer = self.peer
        if peer:
            if parse_version(peer[0]) >= parse_version(asset["tag"]):
                self.next_check = time.monotonic() + CURRENT_POLL
                self._status(f"Firmware: {peer[0]} is current")
                return
            if not await authenticated_bond(peer[2]):
                raise Deferred("Firmware: pair the stock Flipper Bluetooth profile, or connect USB")
            self._attempts(self._ledger(), peer[1], asset["tag"])
            self._package(asset)
            self._request_home(peer, asset["tag"])

        devices = await firmware_ota.discover()
        if len(devices) != 1:
            message = ("multiple paired Flippers; choose one for a manual update" if devices else
                       "waiting for a USB or paired Bluetooth Flipper")
            raise Deferred("Firmware: " + message)
        async with ble_session(devices[0]) as rpc:
            await self.update_device(rpc, asset)

    def _ledger(self):
        try:
            entries = json.loads(self.state_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (UnicodeError, ValueError):
            entries = None
        if isinstance(entries, dict):
            return {uid: entry for uid, entry in entries.items() if isinstance(entry, dict)
                    and isinstance(entry.get("tag"), str) and isinstance(entry.get("time"), (int,float))
                    and isinstance(entry.get("attempts"), int) and entry["attempts"] >= 1}
        log.warning("Preserving unreadable firmware update history and starting a new history")
        self.state_file.replace(self.state_file.with_suffix(".corrupt"))
        return {}

    def _save_ledger(self, entries):
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        path = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.state_file.parent,
                                             delete=False) as out:
                path = Path(out.name)
                json.dump(entries, out)
            files.replace(path, self.state_file)
        finally:
            if path is not None:
                path.unlink(missing_ok=True)

    async def update_device(self, rpc, asset):
        info = await rpc.properties(32, 33)
        tag = asset["tag"]
        installed = info.get("firmware_version", "")
        uid = info.get("hardware_uid", "")
        if (not re.fullmatch(r"[0-9a-fA-F]{16}", uid) or info.get("firmware_target") != "7" or
                info.get("firmware_origin_fork") != "DedSec" or
                not re.fullmatch(r"dedsec-\d+\.\d+\.\d+", installed)):
            raise Deferred("Firmware: automatic updates require a Flipper running DedSec F7")
        uid = uid.upper()
        if self.handoff and self.handoff[2] > time.monotonic() and self.handoff[0] != uid:
            raise Deferred("Firmware: waiting for the Flipper that requested the update")
        entries = self._ledger()
        if parse_version(installed) >= parse_version(tag):
            self.handoff = None
            if uid in entries:
                del entries[uid]
                self._save_ledger(entries)
            self.next_check = time.monotonic() + CURRENT_POLL
            self._status(f"Firmware: {installed} is current")
            return

        attempts = self._attempts(entries, uid, tag)

        if await rpc.loader_busy():
            peer = self.peer
            if peer and peer[1] == uid and peer[0] == installed:
                await check_charge(rpc)
                self._package(asset)
                self._request_home(peer, tag)
            raise Deferred("Firmware: waiting for the Flipper home screen")
        await check_charge(rpc)
        package = self._package(asset)

        def progress(message):
            if self.stopped.is_set():
                raise Deferred("Firmware: stopped before installation")
            self._status(f"Firmware {tag}: {message}")

        def prepared():
            entries[uid] = {"tag": tag, "time": time.time(), "attempts": attempts + 1}
            self._save_ledger(entries)

        await package.install(rpc, progress, lambda: check_idle(rpc), prepared)
        # Queued BLE WriteWithoutResponse must leave Windows before the connection closes.
        if rpc.client is not None:
            for _ in range(100):
                if not rpc.client.is_connected:
                    break
                await asyncio.sleep(0.1)
        self.handoff = None
        self._status(f"Firmware: verifying {tag} on the next connection")
