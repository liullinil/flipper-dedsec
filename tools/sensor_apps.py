"""Stage the two pinned Flipper catalog receivers for an fbt build."""
from io import BytesIO
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "firmware/sensors"
SENSOR_APPS = {"weather_station": "Sub-GHz", "tpms_bridge": "Sub-GHz"}
SOURCES = {
    "weather_station": ("flipperdevices/flipperzero-good-faps",
                        "e1311a6da20491b20c32bfc7c00c6b6da5c7a9a7", "weather_station"),
    "tpms_bridge": ("VishovVladimir/flipper-zero-tpms",
                    "f4064c1f5331c7a58b1783edeae0fe76ddc92816", "flipper/tpms_bridge"),
}


def stage_sensor_apps(base: Path) -> None:
    for app, (repo, commit, folder) in SOURCES.items():
        cache = ROOT / "build/sensor-sources" / (app + ".git")
        if not cache.exists():
            cache.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "init", "--bare", "-q", str(cache)], check=True)
        git = ["git", f"--git-dir={cache}"]
        if subprocess.run([*git, "cat-file", "-e", commit + "^{commit}"], capture_output=True).returncode:
            subprocess.run([*git, "fetch", "--depth=1", "--no-tags",
                            f"https://github.com/{repo}.git", commit], check=True)
        archive = subprocess.check_output([*git, "archive", commit, folder])
        with tempfile.TemporaryDirectory() as staging:
            stage = Path(staging)
            with tarfile.open(fileobj=BytesIO(archive)) as tar:
                for member in tar:
                    if not member.isfile():
                        continue
                    relative = PurePosixPath(member.name).relative_to(folder)
                    if relative.suffix not in {".c", ".h", ".fam", ".png"}:
                        continue
                    if ".." in relative.parts or any(p in {".catalog", "catalog", "screenshots"}
                                                     for p in relative.parts):
                        continue
                    if app == "tpms_bridge" and relative.stem in {
                        "tpms_lf", "tpms_cli", "tpms_bridge", "tpms_view"
                    }:
                        continue
                    target = stage / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(tar.extractfile(member).read())
            subprocess.run(["git", "apply", "--ignore-space-change",
                            str(OVERLAY / (app + ".patch"))], cwd=stage, check=True)
            if app == "tpms_bridge":
                shutil.copy2(OVERLAY / "tire_pressure.c", stage)
            destination = base / "applications_user" / app
            if destination.exists():
                if destination.resolve().parent != (base / "applications_user").resolve():
                    raise RuntimeError(f"Unexpected app staging path: {destination}")
                shutil.rmtree(destination)
            shutil.copytree(stage, destination)
