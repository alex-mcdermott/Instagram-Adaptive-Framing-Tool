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
import re
import shlex
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

__version__ = "1.0.0"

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
            print("(To finish, type q and press Enter, or just close this window.)")
        else:
            print("\nTo frame more photos, drop them here and press Enter.")
            print("To finish, type q and press Enter.")
        first = False

        try:
            text = input("\nPhotos: ")
        except EOFError:
            return
        if text.strip().lower() in ("q", "quit", "exit"):
            return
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
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(default_colour: str | None = None) -> int:
    args = build_parser(default_colour).parse_args()
    if args.border < 0:
        print("The border percentage can't be negative.")
        return 2

    try:
        if not args.paths:
            guided_mode(args.colour, args.border, args.output)
            return 0

        colour = args.colour
        if colour is None:
            colour = "white" if args.no_pause else ask_colour()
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
        if not args.no_pause:
            pause("\nPress Enter to close...")
        return 0 if succeeded == len(images) else 1
    except KeyboardInterrupt:
        print("\nCancelled.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
