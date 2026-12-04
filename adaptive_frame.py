#!/usr/bin/env python3
"""
Instagram Adaptive Framing Tool

Adds an even white or black border around photos so that any shape of image
can be posted to Instagram without being cropped.

  * Landscape, square and portrait photos up to 3:4 get an even border on
    every side. The border is 8% of the photo's shorter side.
  * Photos taller and thinner than 3:4 (for example 2:3 portraits straight
    from the camera, 9:16 phone shots or vertical panoramas) keep that border
    on the top and bottom, and extra width is added so the whole frame is
    exactly 3:4.

Run it with no arguments for a guided, step-by-step mode, drag files onto the
app, or use it from the command line (see --help).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

# Windowed builds on Windows set sys.stdout / sys.stderr to None; redirect to
# devnull so print() and argparse (--help / --version) never fail.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

__version__ = "1.2.1"

APP_NAME = "Instagram Adaptive Framing Tool"
DEFAULT_BORDER_PERCENT = 8.0
TARGET_RATIO = 3 / 4  # width / height of the thinnest frame allowed (3:4 portrait)
MAX_WORKERS = 4

# macOS "Open With" (AppleEvent) timing. Capture One export recipes fire one
# event per exported file. macOS takes up to ~0.6 s to deliver each event and
# drops it if this process exits in the meantime (it is not re-sent to a new
# instance), so stay alive a while after the last photo and keep listening
# while quitting. Exports with gaps shorter than ~3.5 s between files always
# land in the running instance.
GUI_SHOW_DELAY_MS = 600       # wait this long for an Open With event before showing the window
HEADLESS_IDLE_MS = 3000       # quit this long after the last photo is framed
QUIT_DRAIN_S = 1.0            # keep handling events this long while quitting
LATE_OPEN_GRACE_S = 5.0       # an untouched window this new is closed if photos arrive

# Optional timing log for the macOS Open With handling. Apps started by Finder
# or Capture One inherit launchd's environment, so enable it with:
#   launchctl setenv IAF_DEBUG_LOG /tmp/iaf-debug.log
DEBUG_LOG = os.environ.get("IAF_DEBUG_LOG")


def _debug(message: str) -> None:
    if not DEBUG_LOG:
        return
    try:
        with open(DEBUG_LOG, "a", encoding="utf-8") as log:
            log.write(f"{time.time():.3f} pid={os.getpid()} {message}\n")
    except OSError:
        pass

FILL_COLOURS = {
    "white": {"RGB": (255, 255, 255), "L": 255, "CMYK": (0, 0, 0, 0)},
    "black": {"RGB": (0, 0, 0), "L": 0, "CMYK": (0, 0, 0, 255)},
}

# Input extension -> (Pillow save format, output extension)
OUTPUT_FORMATS = {
    ".jpg": ("JPEG", ".jpg"),
    ".jpeg": ("JPEG", ".jpg"),
    ".png": ("PNG", ".png"),
    ".tif": ("TIFF", ".tif"),
    ".tiff": ("TIFF", ".tif"),
    ".webp": ("WEBP", ".webp"),
    # Formats Instagram does not accept directly are saved as JPEG.
    ".heic": ("JPEG", ".jpg"),
    ".heif": ("JPEG", ".jpg"),
    ".avif": ("JPEG", ".jpg"),
}

OUTPUT_SUFFIX = "_framed"
OUTPUT_FOLDER_PREFIX = "Framed - "

RAW_EXTENSIONS = {
    ".cr2", ".cr3", ".nef", ".nrw", ".arw", ".srf", ".raf",
    ".dng", ".orf", ".rw2", ".pef", ".iiq", ".3fr",
}


def _has_tty() -> bool:
    try:
        return bool(sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty())
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# Dependencies
# --------------------------------------------------------------------------- #

def pause(message: str = "Press Enter to close...") -> None:
    try:
        input(message)
    except (EOFError, KeyboardInterrupt):
        pass


try:
    from PIL import Image, ImageOps
except ImportError:  # pragma: no cover - only hit when running from source
    print("This tool needs the Pillow image library, which isn't installed.")
    print("Install it with:")
    print("    python3 -m pip install -r requirements.txt")
    pause()
    sys.exit(1)

try:  # Optional: lets the tool read iPhone HEIC/HEIF photos.
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:
    pass

# Allow large print-resolution files (the default limit is ~89 megapixels).
Image.MAX_IMAGE_PIXELS = 400_000_000


def supported_extensions() -> set[str]:
    readable = set(Image.registered_extensions())
    return {ext for ext in OUTPUT_FORMATS if ext in readable}


# --------------------------------------------------------------------------- #
# Geometry
# --------------------------------------------------------------------------- #

def compute_frame(width: int, height: int, border_percent: float):
    """Return (frame_width, frame_height, x_offset, y_offset) for a photo."""
    border = round(min(width, height) * border_percent / 100)
    frame_w = width + 2 * border
    frame_h = height + 2 * border

    if frame_w / frame_h < TARGET_RATIO:
        # Thinner than 3:4: widen the frame until it is exactly 3:4.
        frame_w = round(frame_h * TARGET_RATIO)

    x = (frame_w - width) // 2
    y = (frame_h - height) // 2
    return frame_w, frame_h, x, y


# --------------------------------------------------------------------------- #
# File dates
# --------------------------------------------------------------------------- #

def exif_date_taken(exif) -> datetime | None:
    """Read DateTimeOriginal (falling back to DateTime) from EXIF data."""
    candidates = []
    try:
        candidates.append(exif.get_ifd(0x8769).get(36867))  # DateTimeOriginal
    except Exception:
        pass
    candidates.append(exif.get(306))  # DateTime
    for value in candidates:
        if not value:
            continue
        if isinstance(value, bytes):
            value = value.decode(errors="ignore")
        try:
            return datetime.strptime(str(value).strip()[:19], "%Y:%m:%d %H:%M:%S")
        except ValueError:
            continue
    return None


def _set_windows_creation_time(path: Path, timestamp: float) -> None:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    kernel32.SetFileTime.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME),
    ]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    FILE_WRITE_ATTRIBUTES = 0x100
    SHARE_ALL = 0x7
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x80
    INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

    handle = kernel32.CreateFileW(
        str(path), FILE_WRITE_ATTRIBUTES, SHARE_ALL, None,
        OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, None,
    )
    if handle == INVALID_HANDLE_VALUE:
        return
    try:
        ticks = int((timestamp + 11644473600) * 10_000_000)  # since 1601-01-01
        created = wintypes.FILETIME(ticks & 0xFFFFFFFF, ticks >> 32)
        kernel32.SetFileTime(handle, ctypes.byref(created), None, None)
    finally:
        kernel32.CloseHandle(handle)


def set_file_dates(path: Path, taken: datetime) -> None:
    """Set the file's modified (and created) date to when the photo was taken.

    On macOS, moving the modified date earlier also moves the created date.
    """
    timestamp = taken.timestamp()
    os.utime(path, (timestamp, timestamp))
    if sys.platform == "win32":
        try:
            _set_windows_creation_time(path, timestamp)
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# Image processing
# --------------------------------------------------------------------------- #

# TIFF tags that describe how the pixels are stored rather than the photo. They
# appear in getexif() for TIFF sources and must not be copied to the new file.
_IMAGE_STRUCTURE_TAGS = {
    254, 255, 256, 257, 258, 259, 262, 263, 266, 273, 277, 278, 279, 284,
    317, 318, 319, 320, 322, 323, 324, 325, 338, 339, 513, 514, 529, 530,
    531, 532, 700, 33723, 34377, 34675,
}
_RESOLUTION_TAGS = {282, 283, 296}
_ORIENTATION_TAG = 0x0112


def _portable_exif(exif: "Image.Exif", drop_resolution: bool) -> "Image.Exif":
    """Return EXIF safe to write to the framed copy.

    Loads the Exif and GPS sub-IFDs (so they are kept), drops the rotation flag
    (the pixels are rotated instead) and drops TIFF image-structure tags.
    """
    for ifd in (0x8769, 0x8825):
        if ifd in exif:
            try:
                exif.get_ifd(ifd)
            except Exception:
                pass
    drop = _IMAGE_STRUCTURE_TAGS | {_ORIENTATION_TAG}
    if drop_resolution:
        drop |= _RESOLUTION_TAGS
    for tag in [t for t in exif if t in drop]:
        del exif[tag]
    return exif


def _exif_for_tiff(exif: "Image.Exif") -> "Image.Exif":
    """Pillow writes ComponentsConfiguration with the wrong type in TIFFs."""
    try:
        exif.get_ifd(0x8769).pop(0x9101, None)
    except Exception:
        pass
    return exif


def _normalise_mode(image: "Image.Image") -> "Image.Image":
    """Convert to a mode we can pad: RGB, L, CMYK, or RGBA (to be flattened)."""
    if image.mode in ("RGB", "L", "CMYK"):
        return image
    if image.mode in ("RGBA", "LA", "PA") or (
        image.mode == "P" and "transparency" in image.info
    ):
        return image.convert("RGBA")
    if image.mode.startswith("I;16") or image.mode == "I":
        # 16-bit greyscale: scale down to 8-bit instead of clipping.
        return image.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    return image.convert("RGB")


def _output_stem(source: Path) -> str:
    """Return the stem to use for a framed copy of ``source``.

    Photos that share a name but not an extension (e.g. IMG_0001.jpg and
    IMG_0001.heic, or IMG_0001.tif and IMG_0001.tiff) would otherwise both be
    saved as IMG_0001_framed.jpg and overwrite each other. The file whose
    extension ranks first in OUTPUT_FORMATS keeps the plain name; the others
    get their extension added (IMG_0001_heic_framed.jpg).
    """
    ext = source.suffix.lower()
    out_ext = OUTPUT_FORMATS[ext][1]
    order = list(OUTPUT_FORMATS)
    for rival_ext in order:
        if rival_ext == ext or OUTPUT_FORMATS[rival_ext][1] != out_ext:
            continue
        for candidate in (source.with_suffix(rival_ext), source.with_suffix(rival_ext.upper())):
            try:
                if candidate.is_file() and not os.path.samefile(candidate, source):
                    if order.index(rival_ext) < order.index(ext):
                        return f"{source.stem}_{ext.lstrip('.')}"
            except OSError:
                continue
    return source.stem


def output_path_for(source: Path, colour: str, output_dir: Path | None) -> Path:
    _, extension = OUTPUT_FORMATS[source.suffix.lower()]
    folder = output_dir or source.parent / f"{OUTPUT_FOLDER_PREFIX}{colour.title()}"
    return folder / f"{_output_stem(source)}{OUTPUT_SUFFIX}{extension}"


def frame_image(source: Path, colour: str, border_percent: float,
                output_dir: Path | None) -> tuple[Path, tuple[int, int], tuple[int, int], list[str]]:
    notes: list[str] = []
    save_format, _ = OUTPUT_FORMATS[source.suffix.lower()]
    destination = output_path_for(source, colour, output_dir)
    destination.parent.mkdir(parents=True, exist_ok=True)

    # Retry briefly in case an external editor (e.g. Capture One Export Recipe)
    # is still releasing its file handle right as "Open With" fires.
    for attempt in range(4):
        try:
            with Image.open(source) as original:
                original.load()
                icc_profile = original.info.get("icc_profile")
                dpi = original.info.get("dpi")
                is_tiff = original.format == "TIFF"
                bits = original.tag_v2.get(258) if is_tiff else None
                # Apply the camera's rotation flag so portraits are treated as portraits.
                photo = ImageOps.exif_transpose(original)
                # Read EXIF from the original: for TIFFs, exif_transpose() returns
                # a copy without any of it. Load the sub-IFDs while the file is
                # still open so they are written back out.
                exif = _portable_exif(original.getexif(), drop_resolution=is_tiff)
            break
        except (PermissionError, OSError):
            if attempt == 3:
                raise
            time.sleep(0.15)

    taken = exif_date_taken(exif)
    if bits and max(bits if isinstance(bits, tuple) else (bits,)) > 8:
        notes.append("16-bit TIFF saved as 8-bit")
    photo = _normalise_mode(photo)

    width, height = photo.size
    frame_w, frame_h, x, y = compute_frame(width, height, border_percent)

    canvas_mode = "RGB" if photo.mode == "RGBA" else photo.mode
    canvas = Image.new(canvas_mode, (frame_w, frame_h), FILL_COLOURS[colour][canvas_mode])
    if photo.mode == "RGBA":
        canvas.paste(photo, (x, y), photo)  # transparent areas take the frame colour
    else:
        canvas.paste(photo, (x, y))

    options: dict = {}
    if icc_profile:
        options["icc_profile"] = icc_profile
    if dpi:
        options["dpi"] = dpi
    if save_format == "JPEG":
        options.update(quality=95, subsampling=0, optimize=True)
    elif save_format == "WEBP":
        options.update(quality=95, method=4)
    elif save_format == "PNG":
        options.update(optimize=False)
    # TIFFs are saved uncompressed: Pillow's compressed (libtiff) TIFF writer
    # can't write the Exif sub-IFD, which holds the date taken.

    if save_format == "TIFF":
        exif = _exif_for_tiff(exif)
    exif_bytes = exif.tobytes() if len(exif) else None
    try:
        canvas.save(destination, save_format, **options, **({"exif": exif_bytes} if exif_bytes else {}))
    except (ValueError, OSError, RuntimeError):
        if not exif_bytes:
            raise
        canvas.save(destination, save_format, **options)
        notes.append("camera metadata too large to copy")

    if taken:
        set_file_dates(destination, taken)
    else:
        notes.append("no date taken in file, so file date not changed")

    return destination, (width, height), (frame_w, frame_h), notes


# --------------------------------------------------------------------------- #
# Finding files
# --------------------------------------------------------------------------- #

def parse_dropped_paths(text: str) -> list[str]:
    """Turn text from dragging files into a terminal window into a list of paths.

    Windows wraps paths containing spaces in quotes; macOS escapes spaces with
    backslashes. A single path with unescaped spaces is also accepted.
    """
    text = text.strip()
    if text.startswith("& "):  # PowerShell-style drag and drop
        text = text[2:].strip()
    if not text:
        return []

    whole = text.strip("'\"")
    if os.path.exists(whole):
        return [whole]

    if sys.platform != "win32":
        try:
            return shlex.split(text)
        except ValueError:
            pass

    pattern = re.compile(r'"([^"]+)"|\'([^\']+)\'|(\S+)')
    return [next(group for group in match.groups() if group) for match in pattern.finditer(text)]


def collect_images(paths: list[str]) -> tuple[list[Path], list[str]]:
    """Expand folders and filter to supported images. Returns (images, problems)."""
    extensions = supported_extensions()
    images: list[Path] = []
    problems: list[str] = []

    def is_previous_output(path: Path) -> bool:
        return path.stem.endswith(OUTPUT_SUFFIX) or path.parent.name.startswith(OUTPUT_FOLDER_PREFIX)

    for raw in paths:
        path = Path(raw).expanduser()
        if path.is_dir():
            found = sorted(
                p for p in path.iterdir()
                if p.is_file() and p.suffix.lower() in extensions and not is_previous_output(p)
            )
            if not found:
                problems.append(f"No supported photos found in folder: {path}")
            images.extend(found)
        elif path.is_file():
            ext = path.suffix.lower()
            if ext in extensions:
                images.append(path)
            elif ext in RAW_EXTENSIONS:
                problems.append(
                    f"Skipped RAW file ({path.name}): export as JPEG or TIFF first "
                    "(in Capture One, use an Export Recipe's 'Open With' or right-click > 'Edit With')."
                )
            else:
                problems.append(f"Skipped (unsupported file type): {path.name}")
        else:
            problems.append(f"Not found: {raw}")

    unique: list[Path] = []
    seen: set[Path] = set()
    for image in images:
        key = image.resolve()
        if key not in seen:
            seen.add(key)
            unique.append(image)
    return unique, problems


# --------------------------------------------------------------------------- #
# Running a batch
# --------------------------------------------------------------------------- #

def run_batch(images: list[Path], colour: str, border_percent: float,
              output_dir: Path | None) -> tuple[int, set[Path], list[str]]:
    total = len(images)
    done = 0
    succeeded = 0
    output_folders: set[Path] = set()
    errors: list[str] = []
    lock = threading.Lock()

    print(f"\nFraming {total} photo{'s' if total != 1 else ''} with a {colour} border...\n")
    workers = max(1, min(os.cpu_count() or 2, MAX_WORKERS, total))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(frame_image, image, colour, border_percent, output_dir): image
            for image in images
        }
        for future in concurrent.futures.as_completed(futures):
            image = futures[future]
            with lock:
                done += 1
                prefix = f"  [{done}/{total}]"
                try:
                    destination, (w, h), (fw, fh), notes = future.result()
                except Exception as error:  # report and keep going
                    msg = f"{image.name}: {error}"
                    errors.append(msg)
                    print(f"{prefix} FAILED  {msg}")
                    continue
                succeeded += 1
                output_folders.add(destination.parent)
                extra = f"  ({'; '.join(notes)})" if notes else ""
                print(f"{prefix} OK  {image.name}  {w}x{h} -> {fw}x{fh}{extra}")

    print(f"\nFinished: {succeeded} of {total} photo{'s' if total != 1 else ''} framed.")
    for folder in sorted(output_folders):
        print(f"Saved to: {folder}")
    return succeeded, output_folders, errors


def open_folder(folder: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.run(["open", str(folder)], check=False)
        else:
            subprocess.run(["xdg-open", str(folder)], check=False)
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# Right-click context menu (Windows & macOS)
# --------------------------------------------------------------------------- #

WINDOWS_MENU_CLASSES = (
    r"SystemFileAssociations\image\shell",
    r"SystemFileAssociations\.heic\shell",
    r"SystemFileAssociations\.heif\shell",
    r"SystemFileAssociations\.avif\shell",
    r"SystemFileAssociations\.webp\shell",
)

CONTEXT_MENU_ITEMS = (
    ("InstagramAdaptiveFrame1White", "Add White Frame", "white"),
    ("InstagramAdaptiveFrame2Black", "Add Black Frame", "black"),
)


def _resolve_colour_command(colour: str) -> tuple[list[str], Path | None]:
    """Return (argv_prefix, icon_path) to invoke the White or Black framer."""
    if getattr(sys, "frozen", False):
        current_exe = Path(sys.executable).resolve()
        app_title = f"Add {colour.title()} Frame"

        # Inside a macOS .app bundle: <parent>/<App>.app/Contents/MacOS/<App>
        if (
            sys.platform == "darwin"
            and len(current_exe.parents) >= 4
            and current_exe.parent.name == "MacOS"
            and current_exe.parents[1].name == "Contents"
            and current_exe.parents[2].suffix == ".app"
        ):
            apps_dir = current_exe.parents[3]
            sibling_app_bin = apps_dir / f"{app_title}.app" / "Contents" / "MacOS" / app_title
            if sibling_app_bin.exists():
                return [str(sibling_app_bin), "-c", colour], None

        app_dir = current_exe.parent
        suffix = ".exe" if sys.platform == "win32" else ""
        sibling = app_dir / f"{app_title}{suffix}"
        if sibling.exists():
            return [str(sibling), "-c", colour], sibling
        return [str(current_exe), "-c", colour], current_exe

    py_exe = Path(sys.executable).resolve()
    script_dir = Path(__file__).resolve().parent
    entry = script_dir / f"frame_{colour}.py"
    if entry.exists():
        return [str(py_exe), str(entry)], py_exe
    return [str(py_exe), str(Path(__file__).resolve()), "-c", colour], py_exe


def install_windows_context_menu(reg_prefix: str = r"Software\Classes") -> None:
    import winreg

    for subkey_name, label, colour in CONTEXT_MENU_ITEMS:
        cmd_args, icon_path = _resolve_colour_command(colour)
        command_str = " ".join(f'"{arg}"' for arg in [*cmd_args, "--pause-on-error", "%1"])
        for cls_shell in WINDOWS_MENU_CLASSES:
            verb_path = f"{reg_prefix}\\{cls_shell}\\{subkey_name}"
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, verb_path) as verb_key:
                winreg.SetValueEx(verb_key, "", 0, winreg.REG_SZ, label)
                winreg.SetValueEx(verb_key, "MultiSelectModel", 0, winreg.REG_SZ, "Player")
                if icon_path is not None:
                    winreg.SetValueEx(verb_key, "Icon", 0, winreg.REG_SZ, f'"{icon_path}"')
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"{verb_path}\\command") as cmd_key:
                winreg.SetValueEx(cmd_key, "", 0, winreg.REG_SZ, command_str)


def uninstall_windows_context_menu(reg_prefix: str = r"Software\Classes") -> int:
    import winreg

    removed = 0
    for subkey_name, _, _ in CONTEXT_MENU_ITEMS:
        for cls_shell in WINDOWS_MENU_CLASSES:
            verb_path = f"{reg_prefix}\\{cls_shell}\\{subkey_name}"
            for leaf in (f"{verb_path}\\command", verb_path):
                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, leaf)
                    if leaf == verb_path:
                        removed += 1
                except FileNotFoundError:
                    pass
    return removed


def build_macos_workflow_plists(label: str, colour: str,
                                cmd_args: list[str]) -> tuple[bytes, bytes]:
    """Build (info_plist_bytes, document_wflow_bytes) for a Finder Quick Action."""
    info_plist = {
        "NSServices": [
            {
                "NSBackgroundColorName": "background",
                "NSIconName": "NSActionTemplate",
                "NSMenuItem": {"default": label},
                "NSMessage": "runWorkflowAsService",
                "NSRequiredContext": {"NSApplicationIdentifier": "com.apple.finder"},
                "NSSendFileTypes": ["public.image"],
            }
        ]
    }

    quoted_cmd = " ".join(shlex.quote(part) for part in [*cmd_args, "--no-pause"])
    folder_label = f"{OUTPUT_FOLDER_PREFIX}{colour.title()}"
    shell_script = (
        'export PATH="/usr/bin:/bin:/usr/sbin:/sbin:$PATH"\n'
        f'output=$({quoted_cmd} "$@" 2>&1)\n'
        "status=$?\n"
        "if [ $status -eq 0 ]; then\n"
        f'  osascript -e \'display notification "Saved in {folder_label} next to your originals." '
        f'with title "{label}"\' >/dev/null 2>&1 || true\n'
        "else\n"
        '  msg=$(printf \'%s\' "$output" | tail -n 5 | tr \'"\' "\'")\n'
        f'  osascript -e "display alert \\"{label} failed\\" message \\"$msg\\" as warning" '
        ">/dev/null 2>&1 || true\n"
        "  exit $status\n"
        "fi\n"
    )

    input_uuid = str(uuid.uuid4()).upper()
    output_uuid = str(uuid.uuid4()).upper()
    action_uuid = str(uuid.uuid4()).upper()

    document_wflow = {
        "AMApplicationBuild": "523",
        "AMApplicationVersion": "2.10",
        "AMDocumentVersion": "2",
        "actions": [
            {
                "action": {
                    "AMAccepts": {
                        "Container": "List",
                        "Optional": True,
                        "Types": ["com.apple.cocoa.string"],
                    },
                    "AMActionVersion": "2.0.3",
                    "AMApplication": ["Automator"],
                    "AMParameterProperties": {
                        "COMMAND_STRING": {},
                        "CheckedForUserDefaultShell": {},
                        "inputMethod": {},
                        "shell": {},
                        "source": {},
                    },
                    "AMProvides": {
                        "Container": "List",
                        "Types": ["com.apple.cocoa.string"],
                    },
                    "ActionBundlePath": "/System/Library/Automator/Run Shell Script.action",
                    "ActionName": "Run Shell Script",
                    "ActionParameters": {
                        "COMMAND_STRING": shell_script,
                        "CheckedForUserDefaultShell": True,
                        "inputMethod": 1,
                        "shell": "/bin/sh",
                        "source": "",
                    },
                    "BundleIdentifier": "com.apple.RunShellScript",
                    "CFBundleVersion": "2.0.3",
                    "CanShowSelectedItemsWhenRun": False,
                    "CanShowWhenRun": True,
                    "Category": ["AMCategoryUtilities"],
                    "Class Name": "RunShellScriptAction",
                    "InputUUID": input_uuid,
                    "Keywords": ["Shell", "Script", "Command", "Run", "Unix"],
                    "OutputUUID": output_uuid,
                    "UUID": action_uuid,
                    "UnlocalizedApplications": ["Automator"],
                    "arguments": {
                        "0": {"default value": 0, "name": "inputMethod", "required": "0", "type": "0", "uuid": "0"},
                        "1": {"default value": "", "name": "source", "required": "0", "type": "0", "uuid": "1"},
                        "2": {"default value": False, "name": "CheckedForUserDefaultShell", "required": "0", "type": "0", "uuid": "2"},
                        "3": {"default value": "", "name": "COMMAND_STRING", "required": "0", "type": "0", "uuid": "3"},
                        "4": {"default value": "/bin/sh", "name": "shell", "required": "0", "type": "0", "uuid": "4"},
                    },
                    "isViewVisible": True,
                    "location": "504.500000:433.000000",
                    "nibPath": "/System/Library/Automator/Run Shell Script.action/Contents/Resources/English.lproj/main.nib",
                },
                "isViewVisible": True,
            }
        ],
        "connectors": {},
        "workflowMetaData": {
            "serviceApplicationBundleID": "com.apple.finder",
            "serviceApplicationPath": "/System/Library/CoreServices/Finder.app",
            "serviceInputTypeIdentifier": "com.apple.Automator.fileSystemObject.image",
            "serviceOutputTypeIdentifier": "com.apple.Automator.nothing",
            "serviceProcessesInput": 0,
            "workflowTypeIdentifier": "com.apple.Automator.servicesMenu",
        },
    }
    return (
        plistlib.dumps(info_plist, fmt=plistlib.FMT_XML),
        plistlib.dumps(document_wflow, fmt=plistlib.FMT_XML),
    )


def _refresh_macos_services() -> None:
    pbs = Path("/System/Library/CoreServices/pbs")
    if pbs.exists():
        subprocess.run([str(pbs), "-update"], check=False, capture_output=True)


def install_macos_context_menu(services_dir: Path | None = None) -> list[Path]:
    target_dir = services_dir or (Path.home() / "Library" / "Services")
    target_dir.mkdir(parents=True, exist_ok=True)

    if getattr(sys, "frozen", False):
        current_exe = Path(sys.executable).resolve()
        if (
            len(current_exe.parents) >= 4
            and current_exe.parent.name == "MacOS"
            and current_exe.parents[2].suffix == ".app"
        ):
            apps_dir = current_exe.parents[3]
            targets = [
                apps_dir / "Add White Frame.app",
                apps_dir / "Add Black Frame.app",
                current_exe.parents[2],
            ]
        else:
            targets = [current_exe.parent]
        for target in targets:
            if target.exists():
                subprocess.run(
                    ["xattr", "-dr", "com.apple.quarantine", str(target)],
                    check=False, capture_output=True,
                )

    created: list[Path] = []
    for _, label, colour in CONTEXT_MENU_ITEMS:
        cmd_args, _ = _resolve_colour_command(colour)
        info_bytes, wflow_bytes = build_macos_workflow_plists(label, colour, cmd_args)
        bundle_contents = target_dir / f"{label}.workflow" / "Contents"
        bundle_contents.mkdir(parents=True, exist_ok=True)
        (bundle_contents / "Info.plist").write_bytes(info_bytes)
        (bundle_contents / "document.wflow").write_bytes(wflow_bytes)
        created.append(bundle_contents.parent)

    _refresh_macos_services()
    return created


def uninstall_macos_context_menu(services_dir: Path | None = None) -> int:
    target_dir = services_dir or (Path.home() / "Library" / "Services")
    removed = 0
    for _, label, _ in CONTEXT_MENU_ITEMS:
        bundle = target_dir / f"{label}.workflow"
        if bundle.exists():
            shutil.rmtree(bundle)
            removed += 1
    _refresh_macos_services()
    return removed


def install_context_menu() -> bool:
    if sys.platform == "win32":
        install_windows_context_menu()
        print('\nAdded "Add White Frame" and "Add Black Frame" to your right-click menu!')
        print("  * In File Explorer, right-click one or more photos.")
        print("  * On Windows 11, click 'Show more options' (or hold Shift while")
        print("    right-clicking) to see 'Add White Frame' and 'Add Black Frame'.")
        print("  * Note: if you move this app folder later, run this installer again.")
        return True
    if sys.platform == "darwin":
        install_macos_context_menu()
        print('\nAdded "Add White Frame" and "Add Black Frame" to Finder Quick Actions!')
        print("  * In Finder, right-click (or Control-click) one or more photos,")
        print("    point to 'Quick Actions', and choose 'Add White Frame' or 'Add Black Frame'.")
        print("  * Note: if you move this app folder later, run this installer again.")
        return True
    print("\nAutomatic right-click menu setup is only supported on Windows and macOS.")
    return False


def uninstall_context_menu() -> bool:
    if sys.platform == "win32":
        uninstall_windows_context_menu()
        print('\nRemoved "Add White Frame" and "Add Black Frame" from your right-click menu.')
        return True
    if sys.platform == "darwin":
        uninstall_macos_context_menu()
        print('\nRemoved "Add White Frame" and "Add Black Frame" from Finder Quick Actions.')
        return True
    print("\nAutomatic right-click menu removal is only supported on Windows and macOS.")
    return False


# --------------------------------------------------------------------------- #
# Guided mode
# --------------------------------------------------------------------------- #

def banner(border_percent: float) -> None:
    line = "=" * 64
    print(line)
    print(f"  {APP_NAME}  v{__version__}")
    print(line)
    print("Adds an even border around your photos so they fit Instagram")
    print("without anything being cropped off.\n")
    print(f"  * Landscape, square and portrait photos up to 3:4 get an even")
    print(f"    border on every side ({border_percent:g}% of the photo's shorter side).")
    print("  * Photos taller than 3:4 get extra width added, so the whole")
    print("    frame is 3:4 and Instagram shows the full photo.\n")


def ask_colour() -> str | None:
    while True:
        try:
            answer = input("Choose a border colour - type 1 for White or 2 for Black, then press Enter: ")
        except EOFError:
            return None
        answer = answer.strip().lower()
        if answer in ("1", "w", "white"):
            return "white"
        if answer in ("2", "b", "black"):
            return "black"
        if answer in ("q", "quit", "exit"):
            return None
        print("Sorry, please type 1 or 2.")


def ask_yes_no(question: str, default: bool = True) -> bool:
    hint = "[Y/n]" if default else "[y/N]"
    try:
        answer = input(f"{question} {hint} ").strip().lower()
    except EOFError:
        return default
    if not answer:
        return default
    return answer.startswith("y")


def guided_mode(colour: str | None, border_percent: float, output_dir: Path | None) -> None:
    banner(border_percent)
    if colour is None:
        colour = ask_colour()
        if colour is None:
            return
    print(f"Border colour: {colour.title()}\n")

    drag_hint = ("drag them from File Explorer" if sys.platform == "win32"
                 else "drag them from Finder" if sys.platform == "darwin"
                 else "drag them from your file manager")
    first = True
    while True:
        if first:
            print("STEP 1: Choose your photos - " + drag_hint + " and drop them")
            print("        onto this window. You can drop several photos, or a")
            print("        whole folder.")
            print("STEP 2: Press Enter.\n")
            if sys.platform in ("win32", "darwin"):
                print("Tip: Type menu and press Enter to add 'Add White Frame' and")
                print("     'Add Black Frame' to your right-click menu (or unmenu to remove).\n")
            print("(To finish, type q and press Enter, or just close this window.)")
        else:
            print("\nTo frame more photos, drop them here and press Enter.")
            print("To finish, type q and press Enter.")
        first = False

        try:
            text = input("\nPhotos: ")
        except EOFError:
            return
        cmd = text.strip().lower()
        if cmd in ("q", "quit", "exit"):
            return
        if cmd in ("menu", "install-menu"):
            install_context_menu()
            continue
        if cmd in ("unmenu", "remove-menu", "uninstall-menu"):
            uninstall_context_menu()
            continue
        paths = parse_dropped_paths(text)
        if not paths:
            print("Nothing was dropped. Drag photos onto this window, then press Enter.")
            continue

        images, problems = collect_images(paths)
        for problem in problems:
            print("  " + problem)
        if not images:
            print("No photos to frame. Supported types: "
                  + ", ".join(sorted(e.lstrip('.').upper() for e in supported_extensions())))
            continue

        succeeded, folders, _ = run_batch(images, colour, border_percent, output_dir)
        if succeeded and folders and ask_yes_no("\nOpen the folder with your framed photos?"):
            for folder in sorted(folders):
                open_folder(folder)


# --------------------------------------------------------------------------- #
# Native GUI & macOS Open With / AppleEvent handler
# --------------------------------------------------------------------------- #

def _osascript(script: str, wait: bool) -> None:
    command = ["osascript", "-e", script]
    if wait:
        subprocess.run(command, check=False, capture_output=True)
    else:
        # Don't block the event loop: Open With events that arrive while a
        # notification or alert is on screen must still be handled.
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)


def _notify_macos(title: str, message: str, wait: bool = True) -> None:
    if sys.platform != "darwin":
        return
    safe_title = title.replace("\\", "\\\\").replace('"', '\\"')
    safe_msg = message.replace("\\", "\\\\").replace('"', '\\"')
    _osascript(f'display notification "{safe_msg}" with title "{safe_title}"', wait)


def _show_dialog(title: str, message: str, error: bool = False, wait: bool = True) -> None:
    if sys.platform == "darwin" and not wait:
        safe_title = title.replace("\\", "\\\\").replace('"', '\\"')
        safe_msg = message.replace("\\", "\\\\").replace('"', '\\"')
        kind = "warning" if error else "informational"
        _osascript(f'display alert "{safe_title}" message "{safe_msg}" as {kind}', wait=False)
        return
    _show_dialog_blocking(title, message, error)


def _show_dialog_blocking(title: str, message: str, error: bool = False) -> None:
    if sys.platform == "win32":
        import ctypes

        flags = 0x10 if error else 0x40  # MB_ICONERROR / MB_ICONINFORMATION
        ctypes.windll.user32.MessageBoxW(0, message, title, flags)
        return
    if sys.platform == "darwin":
        safe_title = title.replace("\\", "\\\\").replace('"', '\\"')
        safe_msg = message.replace("\\", "\\\\").replace('"', '\\"')
        kind = "warning" if error else "informational"
        subprocess.run(
            ["osascript", "-e", f'display alert "{safe_title}" message "{safe_msg}" as {kind}'],
            check=False, capture_output=True,
        )
        return
    try:
        import tkinter as tk
        from tkinter import messagebox

        r = tk.Tk()
        r.withdraw()
        (messagebox.showerror if error else messagebox.showinfo)(title, message)
        r.destroy()
    except Exception:
        pass


def run_gui_or_appleevent_mode(default_colour: str | None, border_percent: float,
                               output_dir: Path | None) -> int:
    """Handle macOS 'Open With' AppleEvents headlessly, or show a guided window."""
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
    except Exception:
        guided_mode(default_colour, border_percent, output_dir)
        return 0

    root = tk.Tk()
    root.withdraw()

    chosen_colour = tk.StringVar(value=default_colour or "white")
    status_var = tk.StringVar(value="Ready. Choose photos or a folder to frame.")

    state = {
        "gui_shown": False,
        "gui_shown_at": 0.0,
        "user_interacted": False,
        "headless_open": False,
        "active_jobs": 0,
        "events_received": 0,
        "total_framed": 0,
        "total_seen": 0,
        "errors": [],
        "reported_framed": 0,
        "reported_errors": 0,
        "folders": set(),
        "settle_after_id": None,
    }
    state_lock = threading.Lock()

    def mark_interacted(*_args) -> None:
        state["user_interacted"] = True

    def schedule_headless_finish() -> None:
        if state["settle_after_id"] is not None:
            root.after_cancel(state["settle_after_id"])
        state["settle_after_id"] = root.after(HEADLESS_IDLE_MS, finish_headless_if_idle)

    def report_headless_results() -> None:
        # Report only what is new since the last report (late events can start
        # a second round after the first summary was shown).
        with state_lock:
            framed = state["total_framed"] - state["reported_framed"]
            errors = state["errors"][state["reported_errors"]:]
            state["reported_framed"] = state["total_framed"]
            state["reported_errors"] = len(state["errors"])
            colour = chosen_colour.get()
        app_label = f"Add {colour.title()} Frame"
        folder_label = f"{OUTPUT_FOLDER_PREFIX}{colour.title()}"
        noun = "photo" if framed == 1 else "photos"
        if errors:
            summary = "\n".join(errors[:6])
            if len(errors) > 6:
                summary += f"\n…and {len(errors) - 6} more."
            if framed:
                summary = f"Saved {framed} framed {noun} in '{folder_label}'.\n\n{summary}"
            _show_dialog(app_label, summary, error=True, wait=False)
        elif framed:
            _notify_macos(app_label, f"Saved {framed} framed {noun} in '{folder_label}'.", wait=False)

    def finish_headless_if_idle() -> None:
        state["settle_after_id"] = None
        with state_lock:
            if state["active_jobs"] > 0:
                schedule_headless_finish()
                return
        report_headless_results()
        _debug("idle: quitting main loop")
        root.quit()

    def process_paths_async(raw_paths: list[str], interactive: bool) -> None:
        colour = chosen_colour.get()
        with state_lock:
            state["active_jobs"] += 1
        if interactive:
            status_var.set(f"Framing with {colour} border…")

        def worker() -> None:
            images, problems = collect_images(raw_paths)
            succeeded = 0
            folders: set[Path] = set()
            batch_errors: list[str] = list(problems)
            if images:
                succeeded, folders, errs = run_batch(images, colour, border_percent, output_dir)
                batch_errors.extend(errs)
            elif not batch_errors:
                batch_errors.append("No supported photos found.")

            def on_done() -> None:
                with state_lock:
                    state["active_jobs"] -= 1
                    state["total_framed"] += succeeded
                    state["total_seen"] += len(images)
                    state["errors"].extend(batch_errors)
                    state["folders"].update(folders)
                if interactive:
                    if succeeded:
                        noun = "photo" if succeeded == 1 else "photos"
                        status_var.set(f"Done — framed {succeeded} {noun}!")
                        msg = f"Framed {succeeded} {noun} with a {colour} border."
                        if batch_errors:
                            msg += "\n\nNotes:\n" + "\n".join(batch_errors[:5])
                        if folders and messagebox.askyesno(
                            APP_NAME, f"{msg}\n\nOpen the folder with your framed photos?"
                        ):
                            for folder in sorted(folders):
                                open_folder(folder)
                    else:
                        status_var.set("No photos were framed.")
                        messagebox.showwarning(APP_NAME, "\n".join(batch_errors[:6]))
                else:
                    schedule_headless_finish()

            root.after(0, on_done)

        threading.Thread(target=worker, daemon=True).start()

    def on_mac_open_documents(*doc_paths: str) -> None:
        _debug(f"open-documents {[Path(p).name for p in doc_paths]}")
        if not doc_paths:
            return
        state["events_received"] += 1
        if (
            state["gui_shown"]
            and not state["user_interacted"]
            and time.monotonic() - state["gui_shown_at"] < LATE_OPEN_GRACE_S
        ):
            # The window was only shown because the Open With event arrived
            # late (e.g. a busy Mac during a Capture One export). Nobody is
            # using it, so go back to quietly framing in the background and
            # quit afterwards instead of leaving a window (and its dialogs)
            # open, possibly hidden behind other apps.
            root.withdraw()
            state["gui_shown"] = False
        if not state["gui_shown"]:
            state["headless_open"] = True
        process_paths_async(list(doc_paths), interactive=state["gui_shown"])

    if sys.platform == "darwin":
        try:
            root.createcommand("::tk::mac::OpenDocument", on_mac_open_documents)
        except Exception:
            pass

    def build_and_show_gui() -> None:
        if state["headless_open"]:
            return
        state["gui_shown"] = True
        state["gui_shown_at"] = time.monotonic()
        _debug("showing window")

        # Switch from background accessory to regular foreground window on macOS
        if sys.platform == "darwin":
            try:
                subprocess.run(
                    ["osascript", "-e",
                     f'tell application "System Events" to set frontmost of '
                     f'(first process whose unix id is {os.getpid()}) to true'],
                    check=False, capture_output=True,
                )
            except Exception:
                pass

        colour_title = (default_colour or "white").title()
        win_title = f"Add {colour_title} Frame" if default_colour else APP_NAME
        root.title(win_title)
        root.resizable(False, False)

        pad = ttk.Frame(root, padding=20)
        pad.grid(row=0, column=0, sticky="nsew")

        ttk.Label(pad, text=APP_NAME, font=("", 14, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        intro = (
            f"Adds an even {border_percent:g}% border around photos up to 3:4 portrait.\n"
            "Photos taller than 3:4 get extra width so Instagram never crops them."
        )
        ttk.Label(pad, text=intro, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(6, 14)
        )

        colour_row = ttk.Frame(pad)
        colour_row.grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 14))
        ttk.Label(colour_row, text="Border colour:").pack(side="left", padx=(0, 10))
        ttk.Radiobutton(colour_row, text="White", value="white", variable=chosen_colour,
                        command=mark_interacted).pack(side="left", padx=(0, 10))
        ttk.Radiobutton(colour_row, text="Black", value="black", variable=chosen_colour,
                        command=mark_interacted).pack(side="left")
        root.bind("<ButtonPress>", mark_interacted, add="+")
        root.bind("<KeyPress>", mark_interacted, add="+")

        def pick_photos() -> None:
            exts = " ".join(f"*{ext}" for ext in sorted(supported_extensions()))
            selected = filedialog.askopenfilenames(
                title="Choose photos to frame",
                filetypes=[("Photos", exts), ("All files", "*.*")],
            )
            if selected:
                process_paths_async(list(selected), interactive=True)

        def pick_folder() -> None:
            folder = filedialog.askdirectory(title="Choose a folder of photos to frame")
            if folder:
                process_paths_async([folder], interactive=True)

        btn_row = ttk.Frame(pad)
        btn_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        btn_row.columnconfigure((0, 1), weight=1)
        ttk.Button(btn_row, text="Choose Photos…", command=pick_photos).grid(
            row=0, column=0, sticky="ew", padx=(0, 6), ipady=4
        )
        ttk.Button(btn_row, text="Choose Folder…", command=pick_folder).grid(
            row=0, column=1, sticky="ew", padx=(6, 0), ipady=4
        )

        if sys.platform in ("win32", "darwin"):
            menu_row = ttk.Frame(pad)
            menu_row.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(0, 12))
            menu_row.columnconfigure((0, 1), weight=1)

            def do_install_menu() -> None:
                install_context_menu()
                where = (
                    "Finder Quick Actions (right-click a photo > Quick Actions)"
                    if sys.platform == "darwin"
                    else "File Explorer right-click menu (on Windows 11, click 'Show more options')"
                )
                messagebox.showinfo(
                    APP_NAME,
                    f"Added 'Add White Frame' and 'Add Black Frame' to {where}.",
                )

            def do_remove_menu() -> None:
                uninstall_context_menu()
                messagebox.showinfo(
                    APP_NAME,
                    "Removed 'Add White Frame' and 'Add Black Frame' from the right-click menu.",
                )

            ttk.Button(menu_row, text="Add to Right-Click Menu", command=do_install_menu).grid(
                row=0, column=0, sticky="ew", padx=(0, 6)
            )
            ttk.Button(menu_row, text="Remove Right-Click Menu", command=do_remove_menu).grid(
                row=0, column=1, sticky="ew", padx=(6, 0)
            )

        ttk.Separator(pad, orient="horizontal").grid(
            row=5, column=0, columnspan=2, sticky="ew", pady=(2, 8)
        )
        ttk.Label(pad, textvariable=status_var).grid(row=6, column=0, columnspan=2, sticky="w")

        root.update_idletasks()
        root.deiconify()
        root.lift()

    _debug(f"start argv={sys.argv[1:]}")
    delay_ms = GUI_SHOW_DELAY_MS if sys.platform == "darwin" else 0
    root.after(delay_ms, build_and_show_gui)
    while True:
        root.mainloop()
        if state["gui_shown"]:
            break  # the user closed the window
        # macOS may deliver another Open With event (e.g. the next file of a
        # Capture One export) while we are on our way out. Keep pumping events
        # for a moment and go back to work if one turns up, so it isn't lost.
        seen = state["events_received"]
        deadline = time.monotonic() + QUIT_DRAIN_S
        try:
            while time.monotonic() < deadline and state["events_received"] == seen:
                root.update()
                time.sleep(0.01)
        except tk.TclError:
            break
        if state["events_received"] == seen and state["active_jobs"] == 0:
            _debug("drain: nothing new, exiting")
            break
        _debug("drain: new event, back to work")
        if state["settle_after_id"] is None:
            schedule_headless_finish()
    exit_code = 1 if state["errors"] and not state["total_framed"] else 0
    if state["headless_open"] and not state["gui_shown"]:
        # Leave at once: macOS still routes Open With events to this process
        # until it is gone, and anything sent during a slow interpreter
        # shutdown would be lost. All photos are saved and the summary
        # notification or alert runs in its own process.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(exit_code)
    try:
        root.destroy()
    except tk.TclError:
        pass  # already destroyed by closing the window
    return exit_code


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #

def build_parser(default_colour: str | None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Add an even border to photos so they fit Instagram's 3:4 frame "
                    "without cropping. Run with no arguments for guided mode.",
    )
    parser.add_argument("paths", nargs="*", help="photos and/or folders of photos to frame")
    parser.add_argument("-c", "--colour", "--color", dest="colour",
                        choices=sorted(FILL_COLOURS), default=default_colour,
                        help="border colour (asked for if not given)")
    parser.add_argument("-b", "--border", type=float, default=DEFAULT_BORDER_PERCENT,
                        help="border size as a percentage of the shorter side (default: 8)")
    parser.add_argument("-o", "--output", type=Path, default=None,
                        help="folder to save framed photos in (default: a 'Framed - "
                             "<Colour>' folder next to each photo)")
    parser.add_argument("--no-pause", action="store_true",
                        help="don't wait for Enter or show dialogs")
    parser.add_argument("--pause-on-error", action="store_true",
                        help="close automatically on success, report only on error")
    menu_group = parser.add_mutually_exclusive_group()
    menu_group.add_argument("--install-context-menu", action="store_true",
                            help="add 'Add White Frame' and 'Add Black Frame' to the OS right-click menu")
    menu_group.add_argument("--uninstall-context-menu", action="store_true",
                            help="remove 'Add White Frame' and 'Add Black Frame' from the OS right-click menu")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(default_colour: str | None = None) -> int:
    # Filter macOS LaunchServices process serial number (-psn_...) if passed.
    raw_argv = [arg for arg in sys.argv[1:] if not arg.startswith("-psn_")]
    args = build_parser(default_colour).parse_args(raw_argv)
    if args.border < 0:
        print("The border percentage can't be negative.")
        return 2

    tty = _has_tty()

    try:
        if args.install_context_menu:
            ok = install_context_menu()
            if not args.no_pause:
                if tty:
                    if not args.pause_on_error or not ok:
                        pause("\nPress Enter to close...")
                else:
                    msg = (
                        "Added 'Add White Frame' and 'Add Black Frame' to your right-click menu!\n\n"
                        + ("In Finder, right-click photos > Quick Actions."
                           if sys.platform == "darwin"
                           else "In File Explorer, right-click photos (on Windows 11, click 'Show more options').")
                    )
                    _show_dialog(APP_NAME, msg if ok else "Right-click setup is not supported here.", error=not ok)
            return 0 if ok else 1

        if args.uninstall_context_menu:
            ok = uninstall_context_menu()
            if not args.no_pause:
                if tty:
                    if not args.pause_on_error or not ok:
                        pause("\nPress Enter to close...")
                else:
                    _show_dialog(
                        APP_NAME,
                        "Removed 'Add White Frame' and 'Add Black Frame' from your right-click menu.",
                        error=not ok,
                    )
            return 0 if ok else 1

        if not args.paths:
            if tty:
                guided_mode(args.colour, args.border, args.output)
                return 0
            return run_gui_or_appleevent_mode(args.colour, args.border, args.output)

        colour = args.colour
        if colour is None:
            colour = ask_colour() if (tty and not args.no_pause and not args.pause_on_error) else "white"
            if colour is None:
                return 1

        images, problems = collect_images(args.paths)
        for problem in problems:
            print(problem)
        if not images:
            msg = "\n".join(problems) if problems else "No supported photos to frame."
            print("No supported photos to frame.")
            if not args.no_pause:
                if tty:
                    pause()
                else:
                    _show_dialog(APP_NAME, msg, error=True)
            return 1

        succeeded, _, batch_errors = run_batch(images, colour, args.border, args.output)
        all_issues = problems + batch_errors
        all_ok = succeeded == len(images) and not all_issues
        if not args.no_pause:
            if tty:
                if not args.pause_on_error or not all_ok:
                    pause("\nPress Enter to close...")
            elif not all_ok:
                _show_dialog(APP_NAME, "\n".join(all_issues[:6]), error=True)
            elif succeeded and sys.platform == "darwin":
                noun = "photo" if succeeded == 1 else "photos"
                _notify_macos(
                    f"Add {colour.title()} Frame",
                    f"Saved {succeeded} framed {noun} in '{OUTPUT_FOLDER_PREFIX}{colour.title()}'.",
                )
        return 0 if succeeded == len(images) else 1
    except KeyboardInterrupt:
        print("\nCancelled.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
