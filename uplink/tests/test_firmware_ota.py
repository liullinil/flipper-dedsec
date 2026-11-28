import asyncio
import hashlib
import io
import tarfile
from types import SimpleNamespace

import pytest

from uplink import firmware_ota as ota
from uplink import firmware_rpc as wire
from uplink import updater


MANIFEST = (b"Filetype: Flipper firmware upgrade configuration\nVersion: 2\nInfo: DedSec\n"
            b"Target: 7\nLoader: updater.bin\nFirmware: firmware.dfu\n")


def package(manifest=MANIFEST, extra=None):
    files = {"update.fuf": manifest, "updater.bin": b"loader", "firmware.dfu": b"x" * 1600}
    files.update(extra or {})
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as tar:
        for name, data in files.items():
            meta = tarfile.TarInfo("bundle/" + name)
            meta.size = len(data)
            tar.addfile(meta, io.BytesIO(data))
    return output.getvalue()


@pytest.mark.parametrize("manifest, extra", [
    (MANIFEST.replace(b"Target: 7", b"Target: 42"), {}),
    (MANIFEST.replace(b"Firmware: firmware.dfu", b"Firmware: ../outside"), {}),
    (MANIFEST, {"../outside": b"data"}),
    (MANIFEST, {"UPDATE.FUF": b"duplicate"}),
    (MANIFEST, {"misc.bin": b"extra"}),
])
def test_package_rejects_incomplete_or_ambiguous_archives(manifest, extra):
    with pytest.raises(ValueError):
        ota.Package(package(manifest, extra))


class Flipper:
    """Stock RPC peer with a small ATT MTU, short receive credit and fragmented indications."""
    def __init__(self, expected_manifest=MANIFEST):
        self.expected_manifest = expected_manifest
        self.callbacks, self.files = {}, {}
        self.buffer = bytearray()
        self.prepared = self.rebooted = self.bad_md5 = False
        self.remaining = 37
        self.writes = []

    async def start_notify(self, characteristic, callback):
        self.callbacks[characteristic.uuid] = callback

    async def read_gatt_char(self, characteristic, **kwargs):
        assert characteristic.uuid == wire.FLOW
        return self.remaining.to_bytes(4, "big")

    async def write_gatt_char(self, characteristic, data, **kwargs):
        assert characteristic.uuid == wire.RX
        assert 0 < len(data) <= min(20, self.remaining)
        self.remaining -= len(data)
        self.buffer.extend(data)
        if not self.remaining:
            self.remaining = 37
            self.callbacks[wire.FLOW](None, self.remaining.to_bytes(4, "big"))
        try:
            length, offset = wire.read_number(self.buffer)
        except IndexError:
            return
        if len(self.buffer) < length + offset:
            return
        message = wire.fields(self.buffer[offset:offset + length])
        del self.buffer[:offset + length]
        command_id = message.pop(1)
        more = message.pop(3, 0)
        (kind, payload), = message.items()
        request = wire.fields(payload)
        body = wire.blob(4, b"")
        if kind == 11:
            path = request[1].decode()
            self.files[path] = self.files.get(path, b"") + wire.fields(request[2])[4]
            self.writes.append(path)
            if more:
                return
        elif kind == 14:
            path = request[1].decode()
            if path in self.files:
                checksum = hashlib.md5(self.files[path]).hexdigest().encode()
                body = wire.blob(15, wire.blob(1, b"bad" if self.bad_md5 else checksum))
            else:
                body += wire.number(2, 7)  # ERROR_STORAGE_NOT_EXIST
        elif kind == 41:
            assert self.files[request[1].decode()] == self.expected_manifest
            self.prepared = True
            body = wire.blob(46, b"")  # proto3 omits default UpdateResponse.code = OK
        elif kind == 31:
            assert self.prepared and request == {1: 2}
            self.rebooted = True
            return
        else:
            assert kind == 13
        body = wire.number(1, command_id) + body
        response = wire.varint(len(body)) + body
        for i in range(0, len(response), 3):
            self.callbacks[wire.TX](None, response[i:i + 3])


def test_paired_rpc_upload_resume_and_integrity(monkeypatch):
    monkeypatch.setattr(wire, "protected_characteristic", lambda _c, uuid:
                        SimpleNamespace(uuid=uuid, max_write_without_response_size=20))
    bundle = ota.Package(package())
    device = Flipper()
    device.files[bundle.folder + "/firmware.dfu"] = b"x" * 1600
    async def run():
        rpc = wire.FirmwareRpc(device)
        await rpc.start()
        await bundle.install(rpc, lambda _msg: None)
    asyncio.run(run())
    assert device.prepared and device.rebooted
    assert device.writes == [bundle.folder + "/updater.bin", bundle.folder + "/update.fuf"]
    device = Flipper()
    device.bad_md5 = True
    with pytest.raises(ValueError, match="checksum mismatch"):
        asyncio.run(run())
    assert not device.prepared and not device.rebooted


def test_rpc_size_prefix_can_be_fragmented():
    rpc = wire.FirmwareRpc(None)
    body = wire.number(1, 1) + wire.blob(15, wire.blob(1, b"a" * 155))
    frame = wire.varint(len(body)) + body
    rpc.command_id = 1
    for byte in frame:
        rpc._received(None, bytes([byte]))
    assert wire.fields(rpc.responses.get_nowait()[15])[1] == b"a" * 155


def test_stock_update_error_preserves_device_reason():
    rpc = wire.FirmwareRpc(None)
    rpc.responses.put_nowait({1: 1, 2: 15, 46: wire.number(1, 5)})
    with pytest.raises(ValueError, match="updater CRC mismatch"):
        asyncio.run(rpc._response(wire.UPDATE_RESPONSE))


def test_release_requires_repository_asset_and_valid_digest(monkeypatch):
    data = b"firmware"
    name = "dedsec-f7-1.6.0.tgz"
    release = {"tag_name": "v1.6.0", "assets": [{
        "name": name, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
        "browser_download_url": f"https://github.com/owner/repo/releases/download/v1.6.0/{name}"}]}
    asset = updater.release_asset("owner/repo", release, name, ota.MAX_BUNDLE)
    monkeypatch.setattr(updater.urllib.request, "urlopen", lambda *_a, **_k: io.BytesIO(b"badbytes"))
    with pytest.raises(ValueError, match="SHA-256"):
        updater.download_asset(asset)
    release["assets"][0]["browser_download_url"] = "https://example.invalid/file"
    with pytest.raises(ValueError, match="metadata"):
        updater.release_asset("owner/repo", release, name, ota.MAX_BUNDLE)
