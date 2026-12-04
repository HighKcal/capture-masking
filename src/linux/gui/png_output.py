"""Atomic RGB PNG save, with decoded pixel verification and final state recheck."""
import os
from pathlib import Path
import tempfile
import numpy as np
from PIL import Image


def save_png(path, rgb, validate):
    path = Path(path).absolute()
    if path.suffix.lower() != '.png':
        raise ValueError('PNG filename required')
    validate()
    pixels = np.ascontiguousarray(rgb)
    height, width, channels = pixels.shape
    if pixels.dtype != np.uint8 or channels != 3:
        raise ValueError('RGB8 image required')
    fd, temporary = tempfile.mkstemp(prefix='.garim-', suffix='.png', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream, Image.fromarray(pixels) as image:
            image.save(stream, format='PNG')
            stream.flush()
            os.fsync(stream.fileno())
        with Image.open(temporary) as image:
            if (image.mode != 'RGB' or image.size != (width, height)
                    or image.tobytes() != pixels.tobytes()):
                raise ValueError('Saved pixels do not match the current preview')
        validate()
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
