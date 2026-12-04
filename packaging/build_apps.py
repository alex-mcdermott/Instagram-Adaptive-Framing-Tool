#!/usr/bin/env python3
"""Build native 'Add White Frame' and 'Add Black Frame' apps with PyInstaller.

* macOS: builds native Apple Silicon .app bundles ('Add White Frame.app' and
  'Add Black Frame.app') with CFBundleDocumentTypes so Capture One ('Open With'
  / 'Edit With') and Finder ('Open With' / drag-onto-app) work natively.
* Windows: builds standalone single-file windowed executables ('Add White
  Frame.exe' and 'Add Black Frame.exe') so Capture One and File Explorer run
  them without flashing console windows.
"""

from __future__ import annotations

import pprint
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
import adaptive_frame as af  # noqa: E402

MACOS_SPEC_TEMPLATE = """# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = collect_all('pillow_heif')

a = Analysis(
    [{entry_script!r}],
    pathex=[{repo_root!r}],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={{}},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name={app_name!r},
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    # Off: Open With events are handled by Tk (::tk::mac::OpenDocument) for as
    # long as the app runs. With argv emulation only events that arrive during
    # startup are seen, so files sent while it is busy or quitting were lost.
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name={app_name!r},
)

app = BUNDLE(
    coll,
    name='{app_name}.app',
    bundle_identifier={bundle_id!r},
    version={version!r},
    info_plist={info_plist},
)
"""


def build_macos_app(colour: str, dist_dir: Path, build_dir: Path) -> None:
    title = f"Add {colour.title()} Frame"
    entry_script = str(REPO_ROOT / f"frame_{colour}.py")
    info_plist = {
        "CFBundleName": title,
        "CFBundleDisplayName": title,
        "CFBundleShortVersionString": af.__version__,
        "CFBundleVersion": af.__version__,
        "LSUIElement": True,
        "NSHighResolutionCapable": True,
        "CFBundleDocumentTypes": [
            {
                "CFBundleTypeName": "Image",
                "CFBundleTypeRole": "Editor",
                "LSHandlerRank": "Alternate",
                "LSItemContentTypes": ["public.image", "public.folder"],
                "CFBundleTypeExtensions": [
                    "jpg", "jpeg", "png", "tif", "tiff",
                    "webp", "heic", "heif", "avif",
                ],
            }
        ],
    }
    spec_text = MACOS_SPEC_TEMPLATE.format(
        entry_script=entry_script,
        repo_root=str(REPO_ROOT),
        app_name=title,
        bundle_id=f"com.alexmcdermott.instagram-adaptive-frame.{colour}",
        version=af.__version__,
        info_plist=pprint.pformat(info_plist),
    )
    spec_path = build_dir / f"{title}.spec"
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(spec_text, encoding="utf-8")

    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller",
            "--noconfirm",
            "--distpath", str(dist_dir),
            "--workpath", str(build_dir / f"work-{colour}"),
            str(spec_path),
        ],
        check=True,
    )
    # Remove intermediate onedir folder; keep only the .app bundle in dist_dir
    onedir = dist_dir / title
    if onedir.is_dir() and not onedir.name.endswith(".app"):
        shutil.rmtree(onedir)


def build_windows_exe(colour: str, dist_dir: Path, build_dir: Path) -> None:
    title = f"Add {colour.title()} Frame"
    entry_script = str(REPO_ROOT / f"frame_{colour}.py")
    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller",
            "--noconfirm",
            "--onefile",
            "--windowed",
            "--name", title,
            "--collect-all", "pillow_heif",
            "--distpath", str(dist_dir),
            "--workpath", str(build_dir / f"work-{colour}"),
            "--specpath", str(build_dir),
            entry_script,
        ],
        check=True,
    )


def main() -> None:
    dist_dir = REPO_ROOT / "dist"
    build_dir = REPO_ROOT / "build"
    if dist_dir.exists():
        shutil.rmtree(dist_dir)
    dist_dir.mkdir(parents=True, exist_ok=True)

    for colour in ("white", "black"):
        if sys.platform == "darwin":
            build_macos_app(colour, dist_dir, build_dir)
        else:
            build_windows_exe(colour, dist_dir, build_dir)


if __name__ == "__main__":
    main()
