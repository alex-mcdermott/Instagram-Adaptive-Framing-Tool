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
import uuid
from datetime import datetime
from pathlib import Path

__version__ = "1.1.0"

APP_NAME = "Instagram Adaptive Framing Tool"
DEFAULT_BORDER_PERCENT = 8.0
TARGET_RATIO = 3 / 4  # width / height of the thinnest frame allowed (3:4 portrait)
MAX_WORKERS = 4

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


def output_path_for(source: Path, colour: str, output_dir: Path | None) -> Path:
    _, extension = OUTPUT_FORMATS[source.suffix.lower()]
    folder = output_dir or source.parent / f"{OUTPUT_FOLDER_PREFIX}{colour.title()}"
    return folder / f"{source.stem}{OUTPUT_SUFFIX}{extension}"


def frame_image(source: Path, colour: str, border_percent: float,
                output_dir: Path | None) -> tuple[Path, tuple[int, int], tuple[int, int], list[str]]:
    notes: list[str] = []
    save_format, _ = OUTPUT_FORMATS[source.suffix.lower()]
    destination = output_path_for(source, colour, output_dir)
    destination.parent.mkdir(parents=True, exist_ok=True)

    with Image.open(source) as original:
        original.load()
        icc_profile = original.info.get("icc_profile")
        dpi = original.info.get("dpi")
        # Apply the camera's rotation flag so portraits are treated as portraits.
        photo = ImageOps.exif_transpose(original)

    exif = photo.getexif()
    taken = exif_date_taken(exif)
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

    exif_bytes = exif.tobytes() if len(exif) and save_format != "TIFF" else None
    try:
        canvas.save(destination, save_format, **options, **({"exif": exif_bytes} if exif_bytes else {}))
    except (ValueError, OSError):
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
            if path.suffix.lower() in extensions:
                images.append(path)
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
              output_dir: Path | None) -> tuple[int, set[Path]]:
    total = len(images)
    done = 0
    succeeded = 0
    output_folders: set[Path] = set()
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
                    print(f"{prefix} FAILED  {image.name}: {error}")
                    continue
                succeeded += 1
                output_folders.add(destination.parent)
                extra = f"  ({'; '.join(notes)})" if notes else ""
                print(f"{prefix} OK  {image.name}  {w}x{h} -> {fw}x{fh}{extra}")

    print(f"\nFinished: {succeeded} of {total} photo{'s' if total != 1 else ''} framed.")
    for folder in sorted(output_folders):
        print(f"Saved to: {folder}")
    return succeeded, output_folders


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
        app_dir = current_exe.parent
        suffix = ".exe" if sys.platform == "win32" else ""
        sibling = app_dir / f"Add {colour.title()} Frame{suffix}"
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
        app_dir = Path(sys.executable).resolve().parent
        subprocess.run(
            ["xattr", "-dr", "com.apple.quarantine", str(app_dir)],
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

        succeeded, folders = run_batch(images, colour, border_percent, output_dir)
        if succeeded and folders and ask_yes_no("\nOpen the folder with your framed photos?"):
            for folder in sorted(folders):
                open_folder(folder)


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
                        help="don't wait for Enter before closing (for scripts)")
    parser.add_argument("--pause-on-error", action="store_true",
                        help="close automatically on success, wait for Enter only on error")
    menu_group = parser.add_mutually_exclusive_group()
    menu_group.add_argument("--install-context-menu", action="store_true",
                            help="add 'Add White Frame' and 'Add Black Frame' to the OS right-click menu")
    menu_group.add_argument("--uninstall-context-menu", action="store_true",
                            help="remove 'Add White Frame' and 'Add Black Frame' from the OS right-click menu")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(default_colour: str | None = None) -> int:
    args = build_parser(default_colour).parse_args()
    if args.border < 0:
        print("The border percentage can't be negative.")
        return 2

    try:
        if args.install_context_menu:
            ok = install_context_menu()
            if not args.no_pause and (not args.pause_on_error or not ok):
                pause("\nPress Enter to close...")
            return 0 if ok else 1

        if args.uninstall_context_menu:
            ok = uninstall_context_menu()
            if not args.no_pause and (not args.pause_on_error or not ok):
                pause("\nPress Enter to close...")
            return 0 if ok else 1

        if not args.paths:
            guided_mode(args.colour, args.border, args.output)
            return 0

        colour = args.colour
        if colour is None:
            colour = "white" if (args.no_pause or args.pause_on_error) else ask_colour()
            if colour is None:
                return 1

        images, problems = collect_images(args.paths)
        for problem in problems:
            print(problem)
        if not images:
            print("No supported photos to frame.")
            if not args.no_pause:
                pause()
            return 1

        succeeded, _ = run_batch(images, colour, args.border, args.output)
        all_ok = succeeded == len(images) and not problems
        if not args.no_pause and (not args.pause_on_error or not all_ok):
            pause("\nPress Enter to close...")
        return 0 if succeeded == len(images) else 1
    except KeyboardInterrupt:
        print("\nCancelled.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
