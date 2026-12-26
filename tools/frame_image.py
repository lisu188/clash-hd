"""Unsigned, single-frame pixels for local HD diagnostics and synthetic fixtures.

PNG is the interchange format. Keep palette indices until a caller explicitly
requests RGB. Import the display backend only inside the approved grab path.
"""
from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path
import struct
import zlib

import numpy as np
import png


def extent(size: tuple[int, int]) -> tuple[int, int]:
    w, h = size
    if not (0 < w <= 8192 and 0 < h <= 8192):
        raise ValueError(f"Invalid frame dimensions {w}x{h}")
    return w, h


@dataclass
class Frame:
    pixels: np.ndarray
    palette: bytes | None = None

    def __post_init__(self):
        if self.pixels.dtype != np.uint8 or self.pixels.ndim not in (2, 3):
            raise ValueError("Expected uint8 pixel rows")
        extent(self.size)
        if self.pixels.ndim == 3 and self.pixels.shape[2] not in (3, 4):
            raise ValueError("Expected RGB or RGBA channels")
        if self.palette is not None:
            self.palette = bytes(self.palette)
            if (self.pixels.ndim != 2 or not 0 < len(self.palette) <= 768
                    or len(self.palette) % 3 or self.pixels.max() >= len(self.palette) // 3):
                raise ValueError("Invalid palette or out-of-range index")

    @property
    def size(self) -> tuple[int, int]:
        h, w = self.pixels.shape[:2]
        return w, h

    @classmethod
    def solid(cls, size, color=(0, 0, 0), *, palette=None):
        w, h = extent(size)
        return cls(np.full((h, w, *np.shape(color)), color, dtype=np.uint8), palette)

    @classmethod
    def indexed(cls, size, data, palette, *, pitch=None):
        w, h = extent(size)
        stride = w if pitch is None else pitch
        if stride < w or len(data) != h * stride or palette is None:
            raise ValueError("Indexed surface size, pitch or palette mismatch")
        return cls(np.frombuffer(data, np.uint8).reshape(h, stride)[:, :w], palette)

    @classmethod
    def bgrx(cls, size, data):
        w, h = extent(size)
        return cls(np.frombuffer(data, np.uint8).reshape(h, w, 4)[:, :, 2::-1].copy())

    def rgb(self) -> np.ndarray:
        if self.palette is not None:
            return np.frombuffer(self.palette, np.uint8).reshape(-1, 3)[self.pixels]
        if self.pixels.ndim == 2:
            return np.repeat(self.pixels[:, :, None], 3, axis=2)
        return self.pixels[:, :, :3]

    def tobytes(self) -> bytes:
        return self.pixels.tobytes()

    def save(self, target):
        """Write one lossless PNG to a path or an already opened binary file."""
        if not hasattr(target, "write"):
            with Path(target).open("wb") as stream:
                self.save(stream)
            return
        w, h = self.size
        palette = None
        if self.palette is not None:
            palette = [tuple(self.palette[i:i+3]) for i in range(0, len(self.palette), 3)]
        writer = png.Writer(w, h, greyscale=self.pixels.ndim == 2 and palette is None,
                            alpha=self.pixels.ndim == 3 and self.pixels.shape[2] == 4,
                            palette=palette, bitdepth=8)
        writer.write(target, (row.tobytes() for row in self.pixels))


def _verify_chunks(raw, width, height, no_transparency):
    # PyPNG decompresses an entire IDAT at a time. Bound it before iterating
    # rows, even for an interlaced image (at most seven filter bytes per row).
    stream = io.BytesIO(raw)
    inflater = zlib.decompressobj()
    remaining = (4 * width + 7) * height
    for i, (tag, data) in enumerate(png.Reader(file=stream).chunks()):
        if (tag == b"IHDR") != (i == 0):
            raise ValueError("Invalid PNG header")
        if tag in (b"acTL", b"fcTL", b"fdAT"):
            raise ValueError("Expected one PNG frame")
        if tag == b"tRNS" and no_transparency:
            raise ValueError("Unexpected PNG transparency")
        if tag == b"IDAT":
            while data:
                remaining -= len(inflater.decompress(data, min(65536, remaining + 1)))
                if remaining < 0 or inflater.unused_data:
                    raise ValueError("Excess PNG data")
                data = inflater.unconsumed_tail
        if tag == b"IEND" and (data or stream.tell() != len(raw)):
            raise ValueError("Unexpected bytes following PNG")
    if not inflater.eof:
        raise ValueError("Truncated PNG stream")


def read_png(source, *, expected=None, no_transparency=False) -> Frame:
    """Verify one PNG. Reject animation, truncated data and visible transparency."""
    raw = source if isinstance(source, bytes) else Path(source).read_bytes()
    try:
        w, h, rows, info = png.Reader(bytes=raw).read()
        extent((w, h))
        if expected is not None and (w, h) != tuple(expected):
            raise ValueError(f"Expected one PNG frame of size {expected[0]}x{expected[1]}")
        _verify_chunks(raw, w, h, no_transparency)
        channels = info["planes"]
        palette = info.get("palette") if channels == 1 and not info["greyscale"] else None
        if (info["bitdepth"] != 8 and not (palette and info["bitdepth"] in (1, 2, 4))) or channels == 2:
            raise ValueError("Expected indexed, 8-bit grayscale, RGB or RGBA samples")
        pixels = np.empty((h, w * channels), dtype=np.uint8)
        count = 0
        for count, row in enumerate(rows, 1):
            if count > h or len(row) != w * channels:
                raise ValueError("Invalid PNG row")
            pixels[count - 1] = np.frombuffer(bytes(row), np.uint8)
        if count != h:
            raise ValueError("Truncated PNG")
    except (png.Error, EOFError, IndexError, struct.error, zlib.error) as error:
        raise ValueError("Invalid PNG frame") from error

    if palette:
        colors = np.asarray(palette, dtype=np.uint8)
        frame = Frame(pixels, colors[:, :3].tobytes())
        if colors.shape[1] == 4 and np.any(colors[pixels, 3] != 255):
            raise ValueError("PNG contains transparent pixels")
        return frame
    if channels == 1 and not info["greyscale"]:
        raise ValueError("Missing PNG palette")
    if channels > 1:
        pixels = pixels.reshape(h, w, channels)
    if channels == 4 and np.any(pixels[:, :, 3] != 255):
        raise ValueError("PNG contains transparent pixels")
    if "transparent" in info:
        samples = pixels.reshape(h, w, channels)
        if np.all(samples == info["transparent"], axis=2).any():
            raise ValueError("PNG contains transparent pixels")
    return Frame(pixels)


def crop(pixels, box):
    left, top, right, bottom = box
    return pixels[top:bottom, left:right]


def difference_bounds(mask):
    """Exclusive bounding rectangle of nonzero samples in an index plane."""
    y = np.flatnonzero(mask.any(axis=1))
    x = np.flatnonzero(mask.any(axis=0))
    return (int(x[0]), int(y[0]), int(x[-1]+1), int(y[-1]+1)) if len(y) else None


def grab(*, bbox):
    """Called only after the caller validates its own window and capture approval."""
    from mss import MSS
    from mss.exception import ScreenShotError
    left, top, right, bottom = bbox
    size = extent((right-left, bottom-top))
    try:
        with MSS() as desktop:
            frame = desktop.grab(bbox)
            if tuple(frame.size) != size:
                raise OSError("Captured client size changed")
            return Frame.bgrx(size, frame.bgra)
    except ScreenShotError as error:
        raise OSError("Client capture failed") from error
