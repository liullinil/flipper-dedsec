import asyncio
from contextlib import asynccontextmanager
import io
import json
import tarfile

import pytest

from uplink import auto_firmware as auto
from uplink import firmware_rpc as wire


UID = "0102030405060708"
TAG = "v1.9.0"
ASSET = {"tag": TAG, "sha256": "ab" * 32}


def bundle(version="dedsec-1.9.0"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in {
                "update.fuf": ("Filetype: Flipper firmware upgrade configuration\n"
                               f"Target: 7\nInfo: {version}\nLoader: updater.bin\n"
                               "Firmware: firmware.dfu\n").encode(),
                "updater.bin": b"updater", "firmware.dfu": b"image"}.items():
            member = tarfile.TarInfo("release/" + name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
    return buf.getvalue()


class Flipper:
    client = None

    def __init__(self):
        self.version = "dedsec-1.8.0"
        self.origin = "DedSec"
        self.busy = False
        self.charge = "99"
        self.files = {}
        self.started = False
        self.busy_after_staging = False

    async def properties(self, call, reply):
        if (call, reply) == (44, 45):
            return {"charge_level": self.charge}
        assert (call, reply) == (32, 33)
        return {"firmware_target": "7", "firmware_version": self.version,
                "firmware_origin_fork": self.origin, "hardware_uid": UID}

    async def loader_busy(self):
        return self.busy

    async def mkdir(self, path):
        assert path.startswith("/ext/update")

    async def write_verified(self, path, data, progress):
        self.files[path] = data
        if self.busy_after_staging:
            self.busy = True
        progress(len(data))

    async def start_update(self, path, on_prepared):
        assert path in self.files and self.files[path].startswith(b"Filetype:")
        on_prepared()
        self.started = True


def run(fw, rpc):
    asyncio.run(fw.update_device(rpc, ASSET))


def test_release_installs_without_user_input_and_verifies_real_version(tmp_path, monkeypatch):
    monkeypatch.setattr(auto, "download_asset", lambda asset: bundle())
    fw = auto.AutoFirmware(state_file=tmp_path / "state.json")
    rpc = Flipper()
    run(fw, rpc)
    assert rpc.started
    assert json.loads(fw.state_file.read_text())[UID]["attempts"] == 1
    rpc.started = False
    with pytest.raises(auto.Deferred, match="awaiting"):
        run(auto.AutoFirmware(state_file=fw.state_file), rpc)
    assert not rpc.started
    rpc.version = "dedsec-1.9.0"
    run(fw, rpc)
    assert not rpc.started and "is current" in fw.status
    assert json.loads(fw.state_file.read_text()) == {}
    rpc.version = "dedsec-1.10.0"
    run(fw, rpc)
    assert not rpc.started


def test_failed_release_retries_after_capped_backoff(tmp_path, monkeypatch):
    fw = auto.AutoFirmware(state_file=tmp_path / "state.json")
    now = auto.time.time()
    fw.state_file.write_text(json.dumps({UID: {"tag": TAG, "time": now, "attempts": 9}}))
    with pytest.raises(auto.Deferred, match="retry in"):
        run(fw, Flipper())
    monkeypatch.setattr(auto.time, "time", lambda: now+auto.MAX_BACKOFF+1)
    monkeypatch.setattr(auto, "download_asset", lambda _: bundle())
    rpc=Flipper()
    run(fw,rpc)
    assert rpc.started


def test_manual_install_other_firmware_and_defer_busy_low_battery(tmp_path, monkeypatch):
    def no_download(_):
        pytest.fail("download should not start")
    monkeypatch.setattr(auto, "download_asset", no_download)
    fw = auto.AutoFirmware(state_file=tmp_path / "state.json")
    rpc = Flipper()
    rpc.origin = "Other"
    with pytest.raises(auto.Deferred, match="require"):
        run(fw, rpc)
    rpc.origin = "DedSec"
    rpc.charge = "15"
    with pytest.raises(auto.Deferred, match="battery 15%"):
        run(fw, rpc)
    rpc.charge = "90"
    rpc.busy = True
    with pytest.raises(auto.Deferred, match="home screen"):
        run(fw, rpc)
    monkeypatch.setattr(auto, "download_asset", lambda _: bundle())
    fw.report(["V","1.9.0",rpc.version,UID,"00:11:22:33:44:55"])
    with pytest.raises(auto.Deferred, match="returning Uplink"):
        run(fw, rpc)
    assert fw.handoff_line() == "FW_HOME|v1.9.0"
    fw.disconnect()
    assert fw.handoff_line() is None


def test_interrupted_staging_and_mislabeled_bundle_do_not_reboot(tmp_path, monkeypatch):
    fw = auto.AutoFirmware(state_file=tmp_path / "state.json")
    rpc = Flipper()
    monkeypatch.setattr(auto, "download_asset", lambda _: bundle("dedsec-1.8.8"))
    with pytest.raises(ValueError, match="manifest version"):
        run(fw, rpc)
    monkeypatch.setattr(auto, "download_asset", lambda _: bundle())
    rpc.busy_after_staging = True
    with pytest.raises(auto.Deferred, match="home screen"):
        run(fw, rpc)
    assert rpc.files and not rpc.started and not fw.state_file.exists()


def test_two_usb_flippers_are_not_chosen_arbitrarily(tmp_path, monkeypatch):
    fw = auto.AutoFirmware(state_file=tmp_path / "state.json")
    monkeypatch.setattr(auto, "usb_devices", lambda: [object(), object()])
    with pytest.raises(auto.Deferred, match="multiple USB"):
        asyncio.run(fw._discover_and_install(ASSET))


@pytest.mark.parametrize("over_usb", [True, False], ids=["usb", "paired-ble"])
def test_default_poll_installs_without_ui(over_usb, tmp_path, monkeypatch):
    fw = auto.AutoFirmware(state_file=tmp_path / "state.json")
    calls = []
    rpc = Flipper()
    @asynccontextmanager
    async def session(device):
        calls.append(device)
        yield rpc
    async def discovered():
        assert not over_usb
        return ["trusted stock profile"]
    port = type("Port", (), {"device": "test USB"})()
    monkeypatch.setattr(auto, "usb_devices", lambda: [port] if over_usb else [])
    monkeypatch.setattr(auto, "usb_session", session)
    monkeypatch.setattr(auto, "ble_session", session)
    monkeypatch.setattr(auto.firmware_ota, "discover", discovered)
    monkeypatch.setattr(auto, "download_asset", lambda _: bundle())
    fw.tick(ASSET)
    fw.worker.join(3)
    assert calls == ["test USB" if over_usb else "trusted stock profile"]
    assert rpc.started and "next connection" in fw.status and not fw.busy


def test_multiframe_rpc_only_uses_matching_command_id_and_last_marker():
    rpc = wire.FirmwareRpc(None)
    def feed(command, more, key, value):
        body = wire.blob(1, key.encode()) + wire.blob(2, value.encode())
        frame = wire.request_frame(command, 33, body, more)
        for i in range(0,len(frame),3):
            rpc._received(None, frame[i:i+3])
    async def send(kind, payload):
        assert kind == 32 and not payload
        feed(123, False, "stray", "no")
        feed(rpc.command_id, True, "firmware_version", "dedsec-1.8.0")
        feed(rpc.command_id, False, "hardware_uid", UID)
    rpc._send=send
    assert asyncio.run(rpc.properties(32,33)) == {"hardware_uid": UID, "firmware_version": "dedsec-1.8.0"}
