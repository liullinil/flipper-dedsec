"""Local DuckyScript documents and verified file transfer over the Flipper USB cable."""
import asyncio
import hashlib
from pathlib import Path, PureWindowsPath
import re
import tempfile
import time

from serial import Serial
from serial.tools.list_ports import comports

from . import config, files
from .firmware_rpc import EMPTY, FirmwareRpc, blob, device_operation, request_frame


DEMO_DIR = Path(__file__).with_name("demos")
REMOTE_DIR = "/ext/badusb/Uplink"


def library_dir():
    folder = Path(config.APP_DIR) / "Scripts"
    folder.mkdir(parents=True, exist_ok=True)
    for source in DEMO_DIR.glob("*.txt"):
        data = source.read_bytes()
        try:
            with (folder / source.name).open("xb") as target:
                target.write(data)
        except FileExistsError:
            pass
    return folder


def script_name(name):
    name = name.strip()
    if name.casefold().endswith(".txt"):
        name = name[:-4]
    if (not name or name.endswith((" ", ".")) or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or PureWindowsPath(name).is_reserved() or len((name + ".txt").encode("utf-16-le")) > 510):
        raise ValueError("Choose a valid Windows filename.")
    return name + ".txt"


def save_script(folder, name, text):
    path = folder / script_name(name)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=folder, delete=False) as handle:
            temp = Path(handle.name)
            handle.write(text.replace("\r\n", "\n").replace("\r", "\n"))
        files.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return path


def usb_devices():
    return [p for p in comports() if p.vid == 0x0483 and p.pid == 0x5740
            and (p.serial_number or "").upper().startswith("FLIP_")]


class UsbStorageRpc(FirmwareRpc):
    """Use the same storage messages as OTA over a USB CLI RPC session."""
    def __init__(self, serial):
        super().__init__(None)
        self.serial = serial

    def start_serial(self):
        self.serial.reset_input_buffer()
        self.serial.write(b"\r")
        self._read_until(b">: ", 4)
        self.serial.write(b"start_rpc_session\r")
        self._read_until(b"start_rpc_session\r\n", 4)

    def _read_until(self, suffix, timeout):
        deadline = time.monotonic() + timeout
        received = bytearray()
        while time.monotonic() < deadline:
            received.extend(self.serial.read(1))
            if received.endswith(suffix):
                return
        raise TimeoutError("No Flipper CLI response. Return to the home screen and close qFlipper.")

    async def _send(self, kind, payload, more=False):
        self.serial.write(request_frame(self.command_id, kind, payload, more))
        if self.serial.in_waiting:
            self._received(None, self.serial.read(self.serial.in_waiting))

    async def _next_response(self):
        deadline = time.monotonic() + 25
        while self.responses.empty():
            if time.monotonic() >= deadline:
                raise TimeoutError("No USB response from the Flipper.")
            packet = self.serial.read(self.serial.in_waiting or 1)
            if packet:
                self._received(None, packet)
        return self.responses.get_nowait()

    async def move(self, old, new):
        self.command_id += 1
        await self._send(30, blob(1, old.encode()) + blob(2, new.encode()))
        await self._response(EMPTY)

    def stop_serial(self):
        self.serial.write(request_frame(self.command_id + 1, 19, b""))


async def upload_script(rpc, name, data):
    if not data or not data.strip():
        raise ValueError("The script is empty.")
    stem = Path(script_name(name)).stem
    # Stock storage RPC accepts ASCII filenames. Keep local Unicode names intact.
    readable = re.sub(r"[^a-zA-Z0-9_-]+", "-", stem).strip("-")[:42] or "Script"
    revision = hashlib.sha256(stem.encode() + b"\0" + data).hexdigest()[:12]
    destination = f"{REMOTE_DIR}/{readable}-{revision}.txt"
    expected = hashlib.md5(data).hexdigest()
    await rpc.mkdir("/ext/badusb")
    await rpc.mkdir(REMOTE_DIR)
    if await rpc.md5(destination) == expected:
        return destination
    # A disconnected upload never overwrites the previous working revision.
    staging = f"{REMOTE_DIR}/.{revision}.part"
    await rpc.write_verified(staging, data, lambda _: None)
    await rpc.move(staging, destination)
    if await rpc.md5(destination) != expected:
        raise ValueError("USB transfer incomplete. Reconnect the Flipper and send again.")
    return destination


def send_script(port, name, data):
    if not device_operation.acquire(blocking=False):
        raise RuntimeError("An update or file transfer is in progress. Try again shortly.")
    try:
        return _send_script(port, name, data)
    finally:
        device_operation.release()


def _send_script(port, name, data):
    if port not in {device.device for device in usb_devices()}:
        raise ValueError("The selected Flipper is no longer connected.")
    with Serial(port, baudrate=230400, timeout=0.15, write_timeout=4) as serial:
        rpc = UsbStorageRpc(serial)
        rpc.start_serial()
        try:
            return asyncio.run(upload_script(rpc, name, data))
        finally:
            if serial.is_open:
                try:
                    rpc.stop_serial()
                except OSError:
                    pass  # the device was unplugged
