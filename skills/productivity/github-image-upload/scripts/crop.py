#!/usr/bin/env python3
"""Crop PNG or JPEG screenshots with whatever image tool the machine has.

usage:
  crop.py box <in> <out> <x> <y> <w> <h>   cut a box; x, y is its top-left corner
  crop.py top <h> <in>:<out> [<in>:<out> ...]   keep the top <h> pixels

The crop runs through ImageMagick (`magick`, else `convert`), else on macOS
through CoreGraphics via `osascript` (crop.js), which ships with the OS. Not
`sips`: its --cropOffset falls back to a centred crop, or no crop at all, when
an offset is 0. Image sizes are read from the file headers with the standard
library, so no Pillow is needed. A box that runs past the image edge is clamped
to it. Each output line is `<out> <width>x<height>`, read back from the written
file, so a wrong crop shows in the output.

Exit 1 on a bad argument, an unreadable image, or no image tool.
"""

from __future__ import annotations

import shutil
import struct
import subprocess
import sys
from pathlib import Path

USAGE = (__doc__ or "").split("\n\n")[1]


class CropError(Exception):
    pass


def image_size(path: Path) -> tuple[int, int]:
    """Width and height from a PNG or JPEG header."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise CropError(f"cannot read {path}: {exc.strerror}") from exc
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    if data[:2] == b"\xff\xd8":
        return _jpeg_size(data, path)
    raise CropError(f"{path} is not a PNG or JPEG")


def _jpeg_size(data: bytes, path: Path) -> tuple[int, int]:
    # SOF0-SOF15 carry the frame size; C4 (DHT), C8 (JPG) and CC (DAC) share
    # the range but are not frames.
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker == 0xFF:
            i += 1
            continue
        if 0xD0 <= marker <= 0xD9 or marker == 0x01:
            i += 2
            continue
        (length,) = struct.unpack(">H", data[i + 2 : i + 4])
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[i + 5 : i + 9])
            return width, height
        i += 2 + length
    raise CropError(f"{path}: no JPEG frame header found")


def clamp_box(
    size: tuple[int, int], x: int, y: int, w: int, h: int
) -> tuple[int, int, int, int]:
    width, height = size
    if min(x, y) < 0 or min(w, h) <= 0:
        raise CropError("x and y must be >= 0, w and h must be > 0")
    if x >= width or y >= height:
        raise CropError(f"box starts at {x},{y}, outside the {width}x{height} image")
    return x, y, min(w, width - x), min(h, height - y)


def find_backend() -> list[str]:
    for name in ("magick", "convert", "osascript"):
        exe = shutil.which(name)
        if exe:
            return [name, exe]
    raise CropError(
        "no image tool found: install ImageMagick (`brew install imagemagick`, "
        "`apt install imagemagick`), or run on macOS"
    )


def crop_command(
    backend: list[str], src: Path, out: Path, box: tuple[int, int, int, int]
) -> list[str]:
    name, exe = backend
    x, y, w, h = box
    if name in ("magick", "convert"):
        return [exe, str(src), "-crop", f"{w}x{h}+{x}+{y}", "+repage", str(out)]
    # The output format follows the out name, so a .png name never holds the
    # JPEG bytes a Claude in Chrome screenshot arrives as.
    fmt = "png" if out.suffix.lower() == ".png" else "jpeg"
    script = Path(__file__).with_name("crop.js")
    return [
        exe, "-l", "JavaScript", str(script), str(src), str(out),
        str(x), str(y), str(w), str(h), fmt,
    ]  # fmt: skip


def crop(src: Path, out: Path, x: int, y: int, w: int, h: int) -> tuple[int, int]:
    box = clamp_box(image_size(src), x, y, w, h)
    out.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        crop_command(find_backend(), src, out, box),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise CropError(f"crop of {src} failed: {result.stderr.strip()}")
    got = image_size(out)
    if got != box[2:]:
        raise CropError(f"{out} is {got[0]}x{got[1]}, expected {box[2]}x{box[3]}")
    return got


def _ints(values: list[str]) -> list[int]:
    try:
        return [int(v) for v in values]
    except ValueError as exc:
        raise CropError(f"not a whole number: {exc}") from exc


def main(argv: list[str]) -> int:
    try:
        if len(argv) == 7 and argv[0] == "box":
            x, y, w, h = _ints(argv[3:])
            jobs = [(Path(argv[1]), Path(argv[2]), x, y, w, h)]
        elif len(argv) >= 3 and argv[0] == "top":
            (h,) = _ints(argv[1:2])
            jobs = []
            for pair in argv[2:]:
                src, sep, out = pair.partition(":")
                if not sep or not src or not out:
                    raise CropError(f"expected <in>:<out>, got {pair!r}")
                jobs.append((Path(src), Path(out), 0, 0, 1 << 30, h))
        else:
            print(USAGE, file=sys.stderr)
            return 1
        for src, out, x, y, w, h in jobs:
            width, height = crop(src, out, x, y, w, h)
            print(f"{out} {width}x{height}")
    except CropError as exc:
        print(f"crop.py: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
