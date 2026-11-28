import asyncio
import hashlib

import pytest

from uplink import script_library as library


def test_local_documents_persist_and_seed_without_overwriting(tmp_path, monkeypatch):
    monkeypatch.setattr(library.config, "APP_DIR", str(tmp_path))
    folder = library.library_dir()
    assert (folder / "Hello DedSec.txt").exists()
    local = library.save_script(folder, "Hello DedSec.txt", "REM edited\r\nSTRING Hello\r\n")
    assert (library.library_dir() / local.name).read_bytes() == b"REM edited\nSTRING Hello\n"
    assert library.save_script(folder, "Демо", "REM test").name == "Демо.txt"
    for invalid in ("../file", "NUL.txt", "bad:filename", ".txt"):
        with pytest.raises(ValueError):
            library.save_script(folder, invalid, "REM test")


class Storage:
    def __init__(self):
        self.files = {}
        self.fail = False

    async def mkdir(self, path):
        assert path in ("/ext/badusb", library.REMOTE_DIR)

    async def md5(self, path):
        if path in self.files:
            return hashlib.md5(self.files[path]).hexdigest()

    async def write_verified(self, path, data, progress):
        assert path.endswith(".part")
        if self.fail:
            self.files[path] = data[:3]
            raise OSError("unplugged")
        self.files[path] = data
        progress(len(data))

    async def move(self, old, new):
        self.files[new] = self.files.pop(old)


def test_revisions_survive_disconnect_and_retry():
    rpc = Storage()
    def send(data):
        return asyncio.run(library.upload_script(rpc, "Показ.txt", data))
    first = send(b"STRING Hi")
    rpc.fail = True
    assert send(b"STRING Hi") == first
    with pytest.raises(OSError):
        send(b"STRING Hello")
    assert [p for p in rpc.files if p.endswith(".txt")] == [first]
    rpc.fail = False
    second = send(b"STRING Hello")
    assert second != first and rpc.files[second] == b"STRING Hello"
