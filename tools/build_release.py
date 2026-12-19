"""Build the portable Windows x64 demo into dist/ without modifying a published release."""

import hashlib
import os
import platform
import subprocess
import sys
from importlib import metadata
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
DIST = ROOT / "dist"


def notices():
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    bootloader_license = next(p.locate() for p in metadata.files("pyinstaller")
                              if p.name == "COPYING.txt")
    notices_path = BUILD / "licenses.txt"
    notices_path.write_text(
        f"Python {platform.python_version()} and its bundled components\n\n"
        + python_license.read_text(encoding="utf-8")
        + f"\n\nPyInstaller {metadata.version('pyinstaller')} bootloader\n\n"
        + bootloader_license.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    return notices_path


def version_file(version):
    # Windows stores a numeric version alongside the human-readable prerelease label.
    base, demo = version.split("-demo.")
    numbers = (*map(int, base.split(".")), int(demo))
    fields = {
        "FileDescription": f"PenPals · Demo {demo}",
        "ProductName": "PenPals",
        "ProductVersion": version,
        "FileVersion": version,
        "InternalName": "PenPals",
        "OriginalFilename": "PenPals.exe",
    }
    strings = ",\n".join(f"StringStruct({key!r}, {value!r})" for key, value in fields.items())
    target = BUILD / "version.txt"
    target.write_text(f"""VSVersionInfo(
        ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=63, flags=2,
                          OS=0x40004, fileType=1, subtype=0, date=(0,0)),
        kids=[StringFileInfo([StringTable('040904B0', [{strings}])]),
              VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""", encoding="utf-8")
    return target


def main():
    if sys.platform != "win32" or platform.machine().upper() != "AMD64" or sys.maxsize < 2**32:
        raise SystemExit("Build this demo with 64-bit Python on Windows x64.")
    sys.path.insert(0, str(ROOT))
    from app import STATIC, VERSION

    BUILD.mkdir(exist_ok=True)
    resources = []
    # Only the explicit UI files and notices may be shipped as application data.
    for filename, _ in STATIC.values():
        resources.extend(["--add-data", f"{ROOT / 'ui' / filename}{os.pathsep}ui"])
    resources.extend(["--add-data", f"{notices()}{os.pathsep}."])
    subprocess.run([
        sys.executable, "-B", "-m", "PyInstaller", "--onefile", "--console", "--noupx",
        "--noconfirm", "--name", "PenPals", "--workpath", str(BUILD / "work"),
        "--specpath", str(BUILD), "--distpath", str(DIST),
        "--icon", str(ROOT / "tools" / "penpals.ico"), "--version-file", str(version_file(VERSION)),
        *resources, str(ROOT / "app.py"),
    ], check=True, cwd=ROOT, env={**os.environ, "PYINSTALLER_CONFIG_DIR": str(BUILD / "cache")})
    exe = DIST / "PenPals.exe"
    print(exe, hashlib.sha256(exe.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
