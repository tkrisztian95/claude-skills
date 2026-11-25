import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import crop

RED, GREEN, BLUE, WHITE = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)
HAS_BACKEND = any(shutil.which(n) for n in ("magick", "convert", "osascript"))


def _chunk(kind: bytes, body: bytes) -> bytes:
    return (
        struct.pack(">I", len(body))
        + kind
        + body
        + struct.pack(">I", zlib.crc32(kind + body))
    )


def write_quadrants(path: Path, width: int, height: int) -> None:
    """Red top-left, green top-right, blue bottom-left, white bottom-right."""
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            top, left = y < height // 2, x < width // 2
            row += bytes(
                RED if top and left else GREEN if top else BLUE if left else WHITE
            )
        rows.append(bytes(row))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(b"".join(rows)))
        + _chunk(b"IEND", b"")
    )


def png_pixel(path: Path, px: int, py: int) -> tuple[int, int, int]:
    """RGB at (px, py) of an 8-bit RGB or RGBA PNG, any filter."""
    data = path.read_bytes()
    width, _height, depth, color = struct.unpack(">IIBB", data[16:26])
    assert depth == 8 and color in (2, 6), (depth, color)
    bpp = 3 if color == 2 else 4
    idat, i = b"", 8
    while i < len(data):
        (length,) = struct.unpack(">I", data[i : i + 4])
        if data[i + 4 : i + 8] == b"IDAT":
            idat += data[i + 8 : i + 8 + length]
        i += 12 + length
    raw, stride, prev = zlib.decompress(idat), width * bpp, bytearray(width * bpp)
    for y in range(py + 1):
        ftype = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1 : (y + 1) * (stride + 1)])
        for k in range(stride):
            a = line[k - bpp] if k >= bpp else 0
            b, c = prev[k], prev[k - bpp] if k >= bpp else 0
            if ftype == 1:
                line[k] = (line[k] + a) & 0xFF
            elif ftype == 2:
                line[k] = (line[k] + b) & 0xFF
            elif ftype == 3:
                line[k] = (line[k] + (a + b) // 2) & 0xFF
            elif ftype == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else b if pb <= pc else c
                line[k] = (line[k] + pred) & 0xFF
        prev = line
    r, g, b = prev[px * bpp : px * bpp + 3]
    return r, g, b


def nearest(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    return min(
        (RED, GREEN, BLUE, WHITE),
        key=lambda ref: sum((p - q) ** 2 for p, q in zip(rgb, ref, strict=True)),
    )


class ClampBoxTest(unittest.TestCase):
    def test_clamp(self):
        cases = [
            ((10, 20, 30, 40), (10, 20, 30, 40)),  # fits
            ((90, 0, 50, 10), (90, 0, 10, 10)),  # runs past the right edge
            ((0, 0, 1 << 30, 25), (0, 0, 100, 25)),  # `top` mode's full width
        ]
        for box, expected in cases:
            with self.subTest(box=box):
                self.assertEqual(crop.clamp_box((100, 80), *box), expected)

    def test_rejects(self):
        for box in [(100, 0, 5, 5), (0, 80, 5, 5), (-1, 0, 5, 5), (0, 0, 0, 5)]:
            with self.subTest(box=box), self.assertRaises(crop.CropError):
                crop.clamp_box((100, 80), *box)


class CommandTest(unittest.TestCase):
    def test_osascript_passes_x_y_w_h_and_out_format(self):
        cmd = crop.crop_command(
            ["osascript", "/usr/bin/osascript"],
            Path("a.jpg"),
            Path("b.png"),
            (10, 20, 30, 40),
        )
        self.assertEqual(cmd[1:3], ["-l", "JavaScript"])
        self.assertTrue(cmd[3].endswith("crop.js"))
        self.assertEqual(cmd[4:], ["a.jpg", "b.png", "10", "20", "30", "40", "png"])

    def test_magick_geometry(self):
        cmd = crop.crop_command(
            ["magick", "magick"], Path("a.png"), Path("b.png"), (10, 20, 30, 40)
        )
        self.assertIn("30x40+10+20", cmd)


class ImageSizeTest(unittest.TestCase):
    def test_png(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "q.png"
            write_quadrants(path, 64, 48)
            self.assertEqual(crop.image_size(path), (64, 48))

    def test_not_an_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.png"
            path.write_text("hello")
            with self.assertRaises(crop.CropError):
                crop.image_size(path)


@unittest.skipUnless(HAS_BACKEND, "needs magick, convert or osascript")
class CropTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = self.tmp / "q.png"
        write_quadrants(self.src, 64, 48)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_box_lands_in_quadrant(self):
        # Every box sits inside known quadrants; a swapped x/y or a centred
        # fallback crop puts a corner in another one. Origin boxes are the
        # case `sips --cropOffset 0 0` gets wrong.
        cases = [
            ((0, 0, 30, 20), RED, RED),
            ((0, 0, 40, 30), RED, WHITE),
            ((40, 4, 16, 12), GREEN, GREEN),
            ((0, 30, 20, 10), BLUE, BLUE),
            ((36, 28, 20, 16), WHITE, WHITE),
        ]
        for box, top_left, bottom_right in cases:
            with self.subTest(box=box):
                out = self.tmp / f"box-{box[0]}-{box[1]}-{box[2]}-{box[3]}.png"
                self.assertEqual(crop.crop(self.src, out, *box), box[2:])
                w, h = box[2:]
                self.assertEqual(nearest(png_pixel(out, 0, 0)), top_left)
                self.assertEqual(nearest(png_pixel(out, w - 1, h - 1)), bottom_right)

    def test_top_mode_via_main(self):
        outs = [self.tmp / "a.png", self.tmp / "b.png"]
        code = crop.main(["top", "10", *(f"{self.src}:{o}" for o in outs)])
        self.assertEqual(code, 0)
        for out in outs:
            self.assertEqual(crop.image_size(out), (64, 10))
            self.assertEqual(nearest(png_pixel(out, 63, 9)), GREEN)

    def test_jpeg_input(self):
        jpg = self.tmp / "q.jpg"
        name = next(n for n in ("magick", "convert", "sips") if shutil.which(n))
        if name == "sips":
            convert = [name, "-s", "format", "jpeg", str(self.src), "--out", str(jpg)]
        else:
            convert = [name, str(self.src), str(jpg)]
        subprocess.run(convert, check=True, capture_output=True)
        self.assertEqual(crop.image_size(jpg), (64, 48))
        out = self.tmp / "from-jpg.png"
        self.assertEqual(crop.crop(jpg, out, 0, 24, 32, 24), (32, 24))
        self.assertEqual(out.read_bytes()[:4], b"\x89PNG")
        self.assertEqual(nearest(png_pixel(out, 5, 5)), BLUE)


if __name__ == "__main__":
    unittest.main()
