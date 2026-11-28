"""Build the DedSec F7 update and the companion-compatible Flipper app."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

from firmware_theme import apply_theme


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "build" / "firmware-base"
RELEASE = ROOT / "dist"
UPSTREAM = "https://github.com/flipperdevices/flipperzero-firmware.git"
TAG = "1.5.1"
COMMIT = "9e810dc399e027e48ce07751df72168abbb19065"
APPS = {"dedsec_uplink": "Bluetooth", "nfc_eink": "NFC", "phone_tap": "NFC", "amiibo_library": "NFC"}


def stage_apps():
    for app in APPS:
        source = ROOT / "apps" / app
        target = BASE / "applications_user" / app
        # Only this script's copies live in applications_user inside our managed checkout.
        if target.exists():
            if target.resolve().parent != (BASE / "applications_user").resolve():
                raise RuntimeError(f"Unexpected staging path: {target}")
            shutil.rmtree(target)
        shutil.copytree(source, target, ignore=shutil.ignore_patterns(
            "dist", "build", ".vscode", ".git", "__pycache__", "*.pyc"
        ))


def main():
    version = re.search(r'^#define UPLINK_VERSION "([0-9.]+)"$',
                        (ROOT / "apps/dedsec_uplink/uplink_ota.h").read_text(),
                        re.MULTILINE).group(1)
    if not BASE.exists():
        BASE.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "-c", "core.longpaths=true", "clone", "--branch", TAG,
                        "--depth", "1", UPSTREAM, str(BASE)], check=True)
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=BASE, text=True).strip() != COMMIT:
        raise RuntimeError(f"Expected Flipper {TAG} ({COMMIT}) in {BASE}")
    subprocess.run(["git", "submodule", "update", "--init", "--recursive", "--depth", "1",
                    "--jobs", "6"], cwd=BASE, check=True)
    apply_theme(BASE)
    stage_apps()
    catalog = BASE / "applications/main/nfc/resources/apps_assets/amiibo_library"
    catalog.mkdir(parents=True, exist_ok=True)
    for filename in ("catalog.tsv", "games.tsv", "LICENSE.txt"):
        shutil.copy2(ROOT / "firmware/amiibo" / filename, catalog / filename)
    demos = BASE / "applications/main/bad_usb/resources/badusb/DedSec"
    shutil.copytree(ROOT / "uplink/uplink/demos", demos, dirs_exist_ok=True)
    infrared = BASE / "applications/main/infrared/resources/infrared/DedSec"
    if infrared.exists():
        if not infrared.resolve().is_relative_to(BASE.resolve()):
            raise RuntimeError(f"Unexpected IR staging path: {infrared}")
        shutil.rmtree(infrared)
    shutil.copytree(ROOT / "firmware/ir", infrared)

    env = os.environ.copy()
    env.update(FBT_NO_SYNC="1", WORKFLOW_BRANCH_OR_TAG=f"dedsec-{version}")
    # fbt's version generator uses the exact upstream git tag even for a fork.
    generator = BASE / "scripts/version.py"
    original = subprocess.check_output(["git", "show", "HEAD:scripts/version.py"], cwd=BASE)
    generator.write_bytes(original.replace(b'"VERSION": version,',
                                          f'"VERSION": "dedsec-{version}",'.encode()))
    fbt = BASE / ("fbt.cmd" if os.name == "nt" else "fbt")
    subprocess.run([str(fbt), "updater_package", *("fap_" + app for app in APPS),
                    f"-j{min(12, os.cpu_count() or 1)}",
                    "COMPACT=1", "DEBUG=0", "FIRMWARE_ORIGIN=DedSec",
                    f"DIST_SUFFIX=dedsec-{version}"], cwd=BASE, env=env, check=True)

    suffix = f"f7-update-dedsec-{version}"
    package, = (BASE / "dist").glob(f"*/flipper-z-{suffix}.tgz")
    with tarfile.open(package) as archive:
        manifest = archive.extractfile(f"{suffix}/update.fuf").read().decode()
        if "Target: 7" not in manifest or f"dedsec-{version}" not in manifest:
            raise ValueError("Firmware manifest does not match the release")
    # Verify all public entry points exist in the staged SD tree before publishing.
    resources, = (BASE / "build").glob("f7-firmware-C/resources")
    for app, category in APPS.items():
        if not (resources / "apps" / category / (app + ".fap")).is_file():
            raise RuntimeError(f"Missing app in firmware resources: {app}")
    RELEASE.mkdir(exist_ok=True)
    output = RELEASE / f"dedsec-f7-{version}.tgz"
    shutil.copy2(package, output)
    shutil.copy2(resources / "apps/Bluetooth/dedsec_uplink.fap", RELEASE)
    print(output)


if __name__ == "__main__":
    sys.exit(main())
