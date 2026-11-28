"""Stage a full F7 release on the Flipper SD card and invoke its stock updater."""
import asyncio
import hashlib
import io
import json
import re
import tarfile
import urllib.request
from pathlib import PurePosixPath

from bleak import BleakClient

from .firmware_rpc import FirmwareRpc, device_operation
from .paired_ble import paired_devices
from .updater import REPO, download_asset, open_release_url, release_asset

MAX_BUNDLE = 64 * 1024 * 1024
SAFE_NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,95}\Z")


def release_package():
    headers = {"User-Agent": "DedSec-Uplink", "Accept": "application/vnd.github+json"}
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                 headers=headers)
    with open_release_url(req, timeout=30) as response:
        release = json.load(response)
    tag = release["tag_name"]
    name = f"dedsec-f7-{tag[1:]}.tgz"
    asset = release_asset(REPO, release, name, MAX_BUNDLE)
    if not asset:
        raise ValueError(f"The {tag} release has no {name} package")
    return download_asset(asset)


class Package:
    def __init__(self, data):
        if not 0 < len(data) <= MAX_BUNDLE:
            raise ValueError("Unsupported firmware package size")
        self.folder = "/ext/update/dedsec-" + hashlib.sha256(data).hexdigest()[:16]
        self.files = {}
        paths = set()
        total = 0
        with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
            for member in archive:
                path = PurePosixPath(member.name)
                if path == PurePosixPath(".") and member.isdir():
                    continue
                if not 1 <= len(path.parts) <= 2 or not all(
                        SAFE_NAME.fullmatch(part) for part in path.parts):
                    raise ValueError("Invalid path inside firmware package")
                if member.isdir():
                    continue
                name = path.name.lower()
                total += member.size
                if (not member.isfile() or member.size <= 0 or total > MAX_BUNDLE or
                        name in self.files or len(self.files) >= 32):
                    raise ValueError("Invalid package member size, type or duplicate name")
                self.files[name] = archive.extractfile(member).read()
                paths.add(path.parent)
        if len(paths) != 1 or "update.fuf" not in self.files:
            raise ValueError("Expected one firmware folder containing update.fuf")
        manifest = {}
        for line in self.files["update.fuf"].decode("utf-8").splitlines():
            if line and not line.startswith("#") and ":" in line:
                key, value = line.split(":", 1)
                if key in manifest:
                    raise ValueError(f"Duplicate firmware manifest key {key}")
                manifest[key] = value.strip()
        if (manifest.get("Filetype") != "Flipper firmware upgrade configuration" or
                manifest.get("Target") != "7" or not manifest.get("Loader") or
                not manifest.get("Firmware")):
            raise ValueError("Expected a Flipper Zero F7 firmware manifest")
        names = {"update.fuf"}
        for key in ("Loader", "Firmware", "Resources", "Radio", "Splashscreen"):
            name = manifest.get(key, "").lower()
            if name:
                if name not in self.files:
                    raise ValueError(f"Missing or invalid {key} file")
                names.add(name)
        if set(self.files) != names:
            raise ValueError("Package includes files outside the firmware manifest")
        self.total = total
        self.version = manifest.get("Info", "F7")[:80]

    async def install(self, rpc, progress, before_install=None, on_prepared=None):
        await rpc.mkdir("/ext/update")
        await rpc.mkdir(self.folder)
        written = 0
        for name in sorted(self.files, key=lambda n: n == "update.fuf"):
            data = self.files[name]
            def file_progress(count):
                progress(f"{(written + count) * 100 // self.total}%   {name}")
            await rpc.write_verified(f"{self.folder}/{name}", data, file_progress)
            written += len(data)
        progress("Checking update.fuf on the Flipper…")
        if before_install is not None:
            await before_install()
        await rpc.start_update(f"{self.folder}/update.fuf", on_prepared)


def stock_profile(_device, adv):
    # The bottom nibble of the advertised service ID encodes the Flipper colour.
    return any(re.fullmatch(r"0000308[0-9a-f]-0000-1000-8000-00805f9b34fb", uuid.lower())
               for uuid in adv.service_uuids)


async def discover():
    return await paired_devices(stock_profile)


async def install(device, package, progress):
    if not device_operation.acquire(blocking=False):
        raise RuntimeError("An update or file transfer is already in progress.")
    try:
        await _install_ble(device, package, progress)
    finally:
        device_operation.release()


async def _install_ble(device, package, progress):
    async with BleakClient(device, timeout=30) as client:
        rpc = FirmwareRpc(client)
        await rpc.start()
        await package.install(rpc, progress)
        # Firmware does not reply to SYSTEM_REBOOT. Keep the BLE session up for
        # queued radio writes and only report a handoff when the Flipper leaves.
        for _ in range(100):
            if not client.is_connected:
                return
            await asyncio.sleep(0.1)
        raise TimeoutError("Reboot command sent. Check the Flipper screen for update progress.")
