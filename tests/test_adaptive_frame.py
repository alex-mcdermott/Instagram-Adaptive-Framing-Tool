"""Tests for the framing maths, output naming and metadata handling."""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image, ImageCms

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import adaptive_frame as af  # noqa: E402

DATE = "2024:06:15 14:30:00"


def _exif(orientation: int | None = None) -> Image.Exif:
    exif = Image.Exif()
    exif[271] = "TestMake"  # Make
    if orientation:
        exif[0x0112] = orientation
    exif.get_ifd(0x8769)[36867] = DATE  # DateTimeOriginal
    return exif


# Built once: LittleCMS stamps the creation time (to the second) into each new
# profile, so two calls a second apart give different bytes.
ICC = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


@pytest.mark.parametrize(
    "size, expected",
    [
        ((3000, 2000), (3320, 2320)),  # landscape: even border
        ((2400, 3000), (2784, 3384)),  # 4:5: even border
        ((2000, 3000), (2490, 3320)),  # 2:3: widened to 3:4
        ((1080, 1920), (1569, 2092)),  # 9:16: widened to 3:4
    ],
)
def test_compute_frame(size, expected):
    w, h, x, y = af.compute_frame(*size, af.DEFAULT_BORDER_PERCENT)
    assert (w, h) == expected
    assert x == (w - size[0]) // 2 and y == (h - size[1]) // 2


def test_same_name_different_extension_does_not_overwrite(tmp_path):
    Image.new("RGB", (300, 200), (10, 20, 30)).save(tmp_path / "IMG_0001.jpg")
    Image.new("RGB", (200, 300), (40, 50, 60)).save(tmp_path / "IMG_0001.png")
    Image.new("RGB", (400, 200), (70, 80, 90)).save(tmp_path / "IMG_0001.jpeg")
    Image.new("RGB", (200, 200), (1, 2, 3)).save(tmp_path / "IMG_0001.tiff")
    Image.new("RGB", (200, 200), (1, 2, 3)).save(tmp_path / "solo.tiff")

    jpg = af.output_path_for(tmp_path / "IMG_0001.jpg", "white", None)
    jpeg = af.output_path_for(tmp_path / "IMG_0001.jpeg", "white", None)
    png = af.output_path_for(tmp_path / "IMG_0001.png", "white", None)
    tiff = af.output_path_for(tmp_path / "IMG_0001.tiff", "white", None)
    solo = af.output_path_for(tmp_path / "solo.tiff", "white", None)

    assert jpg.name == "IMG_0001_framed.jpg"
    assert jpeg.name == "IMG_0001_jpeg_framed.jpg"
    assert png.name == "IMG_0001_framed.png"  # different output type: no clash
    assert tiff.name == "IMG_0001_framed.tif"  # no .tif sibling: plain name
    assert solo.name == "solo_framed.tif"

    images, _ = af.collect_images([str(tmp_path)])
    for image in images:
        af.frame_image(image, "white", 8, None)
    outputs = sorted(p.name for p in (tmp_path / "Framed - White").iterdir())
    assert outputs == [
        "IMG_0001_framed.jpg", "IMG_0001_framed.png", "IMG_0001_framed.tif",
        "IMG_0001_jpeg_framed.jpg", "solo_framed.tif",
    ]


@pytest.mark.parametrize("mode, bits_note", [("RGB", False), ("I;16", True)])
def test_tiff_keeps_icc_exif_and_date(tmp_path, mode, bits_note):
    src = tmp_path / "c1_export.tif"
    colour = (120, 90, 60) if mode == "RGB" else 30000
    # As bytes: Pillow drops the Exif sub-IFD when given an Exif object for TIFF.
    Image.new(mode, (1200, 800), colour).save(src, icc_profile=ICC, exif=_exif().tobytes())

    dest, _, frame, notes = af.frame_image(src, "black", 8, None)

    assert frame == (1328, 928)
    with Image.open(dest) as out:
        assert out.info.get("icc_profile") == ICC
        exif = out.getexif()
        assert exif.get(271) == "TestMake"
        assert exif.get_ifd(0x8769).get(36867) == DATE
        assert out.getpixel((0, 0)) in (0, (0, 0, 0))
    expected = datetime.strptime(DATE, "%Y:%m:%d %H:%M:%S").timestamp()
    assert os.stat(dest).st_mtime == pytest.approx(expected)
    assert ("16-bit TIFF saved as 8-bit" in notes) is bits_note


def test_jpeg_rotation_applied_and_flag_removed(tmp_path):
    src = tmp_path / "sideways.jpg"
    # Stored landscape, flagged "rotate 90 CW": displays as a 2:3 portrait.
    Image.new("RGB", (3000, 2000), (90, 90, 90)).save(src, exif=_exif(orientation=6), icc_profile=ICC)

    dest, photo_size, frame, _ = af.frame_image(src, "white", 8, None)

    assert photo_size == (2000, 3000)
    assert frame == (2490, 3320)
    with Image.open(dest) as out:
        exif = out.getexif()
        assert 0x0112 not in exif
        assert exif.get_ifd(0x8769).get(36867) == DATE
        assert out.info.get("icc_profile") == ICC


def test_raw_files_are_reported(tmp_path):
    (tmp_path / "DSC0001.ARW").write_bytes(b"raw")
    Image.new("RGB", (100, 100)).save(tmp_path / "ok.jpg")
    images, problems = af.collect_images([str(tmp_path / "DSC0001.ARW"), str(tmp_path / "ok.jpg")])
    assert [p.name for p in images] == ["ok.jpg"]
    assert problems and "RAW" in problems[0]
