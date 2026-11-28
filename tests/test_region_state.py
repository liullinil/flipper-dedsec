"""Exercise the production service against torn writes without transmitting RF."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_region_service_recovery_and_snapshot_lifetime(tmp_path):
    base = ROOT / "build/firmware-base"
    if not (base / ".git").exists():
        pytest.skip("requires the pinned firmware checkout prepared by build_firmware.py")
    hal = "targets/f7/furi_hal/furi_hal_region.c"
    source = tmp_path / hal
    source.parent.mkdir(parents=True)
    source.write_bytes(subprocess.check_output(["git", "show", f"HEAD:{hal}"], cwd=base))
    overlay = ROOT / "firmware/region"
    subprocess.run(["git", "apply", f"--include={hal}", str(overlay / "region-service.patch")],
                   cwd=tmp_path, check=True)
    shutil.copyfile(source, tmp_path / source.name)
    for name in ("region_profiles.c", "region_profiles.h", "profile_catalog.inc"):
        shutil.copyfile(overlay / name, tmp_path / name)
    (tmp_path / "region").mkdir()
    shutil.copyfile(overlay / "region_profile_hal.h", tmp_path / "region/region_profile_hal.h")
    shutil.copyfile(base / "targets/furi_hal_include/furi_hal_region.h", tmp_path / "furi_hal_region.h")
    for header in ("furi.h", "furi_hal_version.h", "storage/storage.h", "toolbox/crc32_calc.h"):
        target = tmp_path / header
        target.parent.mkdir(exist_ok=True)
        target.touch()
    shutil.copyfile(ROOT / "tests/region_state_harness.c", tmp_path / "test.c")
    exe = tmp_path / ("test.exe" if os.name == "nt" else "test")
    if cc := shutil.which("cc"):
        command = [cc, "-std=gnu11", "-I.", "test.c", "-o", str(exe)]
    elif os.name == "nt":
        locator = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
        if not locator.exists():
            pytest.skip("requires a host C compiler")
        vs = subprocess.check_output([str(locator), "-latest", "-products", "*", "-requires",
                                      "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                                      "-property", "installationPath"], text=True).strip()
        if not vs:
            pytest.skip("requires Microsoft C/C++ Build Tools")
        batch = tmp_path / "compile.cmd"
        batch.write_text(f'@call "{vs}\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul || exit /b 1\n'
                         'cl /nologo /std:c11 /I. /TC test.c /Fe:test.exe\n')
        command = [os.environ["COMSPEC"], "/d", "/c", "compile.cmd"]
    else:
        pytest.skip("requires a host C compiler")
    subprocess.run(command, cwd=tmp_path, check=True)
    subprocess.run([str(exe)], cwd=tmp_path, check=True)
