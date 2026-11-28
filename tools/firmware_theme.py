"""Stage the DedSec desktop in a checkout of the pinned Flipper firmware."""

from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
INTERNAL_SCENE = "WD_Operator_128x64"


def _write_if_changed(target: Path, data: bytes) -> None:
    if not target.is_file() or target.read_bytes() != data:
        target.write_bytes(data)


def apply_theme(base: Path) -> None:
    """Set up fbt's flash and SD animation sources and quick-access defaults."""
    base = Path(base).resolve()
    patch = str(ROOT / "firmware" / "desktop.patch")
    git_apply = ["git", "-C", str(base), "apply"]
    already_applied = subprocess.run(
        [*git_apply, "--reverse", "--check", patch], capture_output=True
    ).returncode == 0
    if not already_applied:
        clean_apply = subprocess.run([*git_apply, "--check", patch], capture_output=True)
        if clean_apply.returncode and base == (ROOT / "build/firmware-base").resolve():
            # An earlier release staged its desktop in this managed build cache.
            # Restore only files supplied by this overlay; other staging steps own
            # their own inputs (apps, version, IR and SD resources).
            stats = subprocess.check_output([*git_apply, "--numstat", "-z", patch])
            files = [row.split(b"\t", 2)[2].decode() for row in stats.split(b"\0") if row]
            subprocess.run(["git", "-C", str(base), "restore", "--source=HEAD",
                            "--worktree", "--", *files], check=True)
        subprocess.run([*git_apply, patch], check=True)

    dolphin = base / "assets" / "dolphin"
    external_manifest = ["Filetype: Flipper Animation Manifest\nVersion: 1\n"]
    for source in sorted((ASSETS / "frames").glob("WD*_128x64")):
        name = source.name
        if name == INTERNAL_SCENE:
            destination = dolphin / "internal" / name
        else:
            destination = dolphin / "external" / name
            external_manifest.append(
                f"\nName: {name}\nMin butthurt: 0\nMax butthurt: 14\n"
                "Min level: 1\nMax level: 3\nWeight: 3\n"
            )
        destination.mkdir(exist_ok=True)
        # fbt compiles editable PNG sources to flash or SD format as needed.
        for frame in source.glob("frame_*.png"):
            _write_if_changed(destination / frame.name, frame.read_bytes())
        meta = (ASSETS / "dolphin" / name / "meta.txt").read_text(encoding="ascii")
        _write_if_changed(destination / "meta.txt", meta.encode("ascii"))

    manifest = dolphin / "external" / "manifest.txt"
    _write_if_changed(manifest, "".join(external_manifest).encode("ascii"))
