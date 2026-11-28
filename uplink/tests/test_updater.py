"""Flipper app updates: automatic push, pacing for old apps, giving up on a dead transfer."""
import base64
import hashlib
import io
import json
import ssl
from types import SimpleNamespace

import pytest

from uplink import updater as up
from uplink import auto_updates


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_release_discovery_retries_after_offline_start_and_refreshes_all_assets(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(up.time, "monotonic", clock)
    tag = "v20.0.0"
    names = (up.ASSET, up.COMPANION_ASSET, "dedsec-f7-20.0.0.tgz")
    assets = [{"name": n, "size": 1, "digest": "sha256:" + "a"*64,
               "browser_download_url": f"https://github.com/{up.REPO}/releases/download/{tag}/{n}"}
              for n in names]
    attempts = []
    def connect(req, timeout):
        attempts.append(req.full_url)
        if len(attempts) == 1:
            raise OSError("offline")
        return io.BytesIO(json.dumps({"tag_name": tag, "assets": assets}).encode())
    monkeypatch.setattr(up, "open_release_url", connect)
    monkeypatch.setattr(up.threading, "Thread",
                        lambda target, **_kw: type("T", (), {"start": lambda _: target()})())
    manager = up.Updater()
    manager.check_async()
    manager.check_async()
    assert len(attempts) == 1 and manager.latest_firmware is None
    clock.now += up.CHECK_RETRY
    manager.check_async()
    assert len(attempts) == 2
    assert all(a["tag"] == tag for a in (manager.latest, manager.latest_companion, manager.latest_firmware))
    assert manager.companion_update_available()
    clock.now += up.CHECK_EVERY - 1
    manager.check_async()
    assert len(attempts) == 2


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(up.time, "time", c)
    return c


def make(version, data=b"x" * 2000):
    u = up.Updater()
    u.latest = {"tag": "v1.2.1", "url": "https://example.invalid/dedsec_uplink.fap",
                "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    u.set_flipper_version(version)
    return u, data


def chunks(lines):
    return [line for line in lines if line.startswith("UD|")]


def test_automatic_exe_has_priority_and_waits_for_device_transfers(monkeypatch):
    feed = SimpleNamespace(updater=up.Updater(), auto_firmware=SimpleNamespace(busy=False))
    u = feed.updater
    u.latest_companion = {"tag": "v21.0.0"}
    u.latest_firmware = {"tag": "v21.0.0"}
    monkeypatch.setattr(auto_updates.sys, "frozen", True, raising=False)
    monkeypatch.setattr(u, "check_async", lambda: None)
    calls = []
    feed.auto_firmware.tick = lambda asset, paused: calls.append(("firmware", asset, paused))
    def download(target, callback):
        calls.append(("download", target))
        callback("verified.exe", None)
    monkeypatch.setattr(u, "install_companion_async", download)
    monkeypatch.setattr(auto_updates, "apply_companion_update",
                        lambda path, quit_app: (calls.append(("apply", path)), quit_app()))
    loop = auto_updates.AutomaticUpdates(feed)
    quit_app = lambda: calls.append(("quit",))
    loop.tick(quit_app, True, False)
    assert calls == []
    loop.tick(quit_app, False, False)
    assert calls == [("download", auto_updates.sys.executable)]
    # A manual firmware install can start while the EXE is downloading.
    with auto_updates.device_operation:
        loop.tick(quit_app, False, False)
    assert len(calls) == 1
    loop.tick(quit_app, False, False)
    assert calls[-2:] == [("apply", "verified.exe"), ("quit",)]
    loop = auto_updates.AutomaticUpdates(feed)    # the new companion starts
    monkeypatch.setattr(up, "COMPANION_VERSION", "21.0.0")
    loop.tick(quit_app, False, False)
    assert calls[-1] == ("firmware", u.latest_firmware, False)


def test_rolled_back_exe_waits_before_retrying_the_same_release(tmp_path, monkeypatch):
    u = up.Updater()
    u.latest_companion = {"tag": "v21.0.0", "sha256": "a" * 64}
    target = str(tmp_path / "companion.exe")
    (tmp_path / "companion.exe.failed-update").write_text("A" * 64, encoding="ascii")
    monkeypatch.setattr(up.threading, "Thread",
                        lambda target, **_kw: type("T", (), {"start": lambda _: target()})())
    monkeypatch.setattr(up, "download_asset", lambda _: pytest.fail("download despite recent rollback"))
    results = []
    u.install_companion_async(target, lambda path, error: results.append((path,error)))
    assert results[0][0] is None and "cooldown" in results[0][1]
    monkeypatch.setattr(up, "download_asset", lambda _: b"new version")
    u.latest_companion["sha256"] = "b" * 64    # fixed upstream artifact can install immediately
    u.install_companion_async(target, lambda path, error: results.append((path,error)))
    assert results[-1] == (target + ".new", None)


def test_release_https_checks_certificate_and_hostname(monkeypatch):
    captured = {}
    def open_url(request, **options):
        captured.update(options)
        return object()
    monkeypatch.setattr(up.urllib.request, "urlopen", open_url)
    up.open_release_url("https://api.github.com/", 15)
    assert captured["context"].check_hostname
    assert captured["context"].verify_mode == ssl.CERT_REQUIRED


def test_old_apps_get_one_chunk_at_a_time(clock):
    u, data = make("1.1.0")
    u._start(u.latest, data)
    assert u.urgent()[0].startswith("UB|v1.2.1|2000|")
    u.on_ack(0)
    sent = chunks(u.urgent())
    assert len(sent) == 1                       # the 1.1 app blocks its BLE thread otherwise
    assert len(base64.b64decode(sent[0].split("|")[2])) == up.CHUNK
    assert chunks(u.urgent()) == []             # nothing more until the ack
    u.on_ack(up.CHUNK)
    assert len(chunks(u.urgent())) == 1


def test_new_apps_get_a_window(clock):
    u, data = make("1.2.0")
    u._start(u.latest, data)
    u.urgent()
    u.on_ack(0)
    assert len(chunks(u.urgent())) == up.WINDOW


def test_lines_fit_the_flipper_buffer(clock):
    u, data = make("1.2.0")
    u._start(u.latest, data)
    u.urgent()
    u.on_ack(0)
    for line in u.urgent():
        assert len(line) + 1 < 600                # the Flipper's LINE_MAX


def test_retransmissions_do_not_keep_a_dead_transfer_alive(clock):
    u, data = make("1.2.0")
    u._start(u.latest, data)
    u.urgent()
    u.on_ack(0)
    u.urgent()
    for _ in range(40):                          # the Flipper stops answering
        clock.now += 1.0
        u.urgent()
        if not u.busy():
            break
    assert not u.busy()
    assert clock.now - 1000.0 <= up.GIVE_UP_AFTER + 2


def test_unanswered_start_gives_up(clock):
    u, data = make("1.1.0")
    u._start(u.latest, data)
    starts = 0
    for _ in range(60):
        starts += sum(line.startswith("UB|") for line in u.urgent())
        clock.now += 1.0
        if not u.busy():
            break
    assert not u.busy() and starts >= 2


def test_finished_transfer_ends_with_ue(clock):
    u, data = make("1.2.0", b"y" * 500)
    u._start(u.latest, data)
    u.urgent()
    u.on_ack(0)
    u.urgent()
    u.on_ack(500)
    assert u.urgent()[-1] == "UE|v1.2.1"
    assert not u.busy()


def test_auto_push_waits_after_an_attempt(clock, monkeypatch):
    started = []
    monkeypatch.setattr(up.Updater, "request", lambda self, tag: started.append(tag))
    monkeypatch.setattr(up.threading, "Thread",
                        lambda target, args, **_kw: type("T", (), {"start": lambda s: target(*args)})())
    u, _ = make("1.2.0")
    assert u.auto_flipper() is True and started == ["v1.2.1"]
    assert u.auto_flipper() is False                  # not again right away
    clock.now += up.AUTO_RETRY + 1
    assert u.auto_flipper() is True
    u.set_flipper_version("1.2.1")
    clock.now += up.AUTO_RETRY + 1
    assert u.auto_flipper() is False                  # up to date


def test_one_download_at_a_time(clock, monkeypatch):
    u, data = make("1.2.0")
    calls = []

    class Response:
        def __enter__(self):
            calls.append(1)
            u.request("v1.2.1")                      # a second request while downloading
            return self

        def __exit__(self, *a):
            return False

        def read(self, size):
            return data

    monkeypatch.setattr(up.urllib.request, "urlopen", lambda *a, **k: Response())
    u.request("v1.2.1")
    assert calls == [1] and u.busy()
