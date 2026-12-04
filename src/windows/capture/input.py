"""캡처 UI에서 분석 입력으로 넘기는 분리된 RGB8 버퍼와 출처 정보.

선택은 capture_backend.RasterTransform이 overlay의 논리 좌표를 주 모니터 원본
픽셀 경계로 바꾼 뒤 확정한다. 이 객체의 (0,0)은 잘라낸 선택 이미지의 왼쪽 위이며
RGB는 [y,x,channel] 행 우선 bytes다. 화면 전체 좌표/DPI는 metadata일 뿐 분석
좌표에 더하지 않는다. attempt_id는 캡처 시도, screen_generation은 화면 구성
변경 감지용이며 Session.generation(입력/분석 세대)과 다른 식별자다.
"""

from __future__ import annotations


from collections.abc import Mapping
from dataclasses import dataclass, field
import math
from types import MappingProxyType

import numpy as np

from windows.runtime.request_protocol import MAX_PIXELS, MAX_SIDE, canonical, hex_value

MAX_CAPTURE_METADATA_BYTES = 4096
_METADATA_KEYS = {"attempt_id", "screen_generation"}


class CaptureInputError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _validate_dimensions(width, height):
    if type(width) is not int or type(height) is not int:
        raise CaptureInputError("capture_input_invalid")
    if not (0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE and width * height <= MAX_PIXELS):
        raise CaptureInputError("image_limit")


def _copy_metadata(value, attempt_id, screen_generation):
    if type(value) is not dict:
        raise CaptureInputError("capture_input_invalid")

    nodes = 256
    chars = MAX_CAPTURE_METADATA_BYTES

    def string(text):
        nonlocal chars
        if type(text) is not str or len(text) > chars:
            raise CaptureInputError("capture_input_invalid")
        chars -= len(text)
        return text

    def copy(item, depth):
        nonlocal nodes
        nodes -= 1
        if depth > 8 or nodes < 0:
            raise CaptureInputError("capture_input_invalid")
        kind = type(item)
        if kind is dict:
            return MappingProxyType({string(key): copy(child, depth + 1) for key, child in item.items()})
        if kind in (list, tuple):
            return tuple(copy(child, depth + 1) for child in item)
        if kind is str:
            return string(item)
        if item is None or kind is bool:
            return item
        if kind is int and -(2**63) <= item < 2**63:
            return item
        if kind is float and math.isfinite(item):
            return item
        raise CaptureInputError("capture_input_invalid")

    copied = copy(value, 0)
    if any(key in copied for key in _METADATA_KEYS):
        raise CaptureInputError("capture_input_invalid")
    try:
        length = len(canonical(dict(thaw_metadata(copied), attempt_id=attempt_id,
                                    screen_generation=screen_generation)))
    except ValueError:
        raise CaptureInputError("capture_input_invalid") from None
    if length > MAX_CAPTURE_METADATA_BYTES:
        raise CaptureInputError("capture_input_invalid")
    return copied


def thaw_metadata(value):
    """불변 출처 정보를 UI 이벤트/JSON용 새 dict·list로 복사한다."""
    if isinstance(value, Mapping):
        return {key: thaw_metadata(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [thaw_metadata(item) for item in value]
    return value


@dataclass(frozen=True, eq=False, slots=True, weakref_slot=True)
class CapturedInput:
    """QImage/GDI 버퍼 수명에 의존하지 않는 선택 픽셀. 저장은 Storage가 맡는다."""
    width: int
    height: int
    rgb_bytes: bytes = field(repr=False)
    attempt_id: str
    screen_generation: str
    metadata: Mapping[str, object] = field(default_factory=dict, repr=False)

    def __post_init__(self):
        self.validate_rgb()
        if (type(self.attempt_id) is not str or not hex_value(self.attempt_id, 32)
                or type(self.screen_generation) is not str or not hex_value(self.screen_generation, 64)):
            raise CaptureInputError("capture_input_invalid")
        object.__setattr__(self, "metadata", _copy_metadata(
            self.metadata, self.attempt_id, self.screen_generation,
        ))

    def validate_rgb(self):
        _validate_dimensions(self.width, self.height)
        if type(self.rgb_bytes) is not bytes or len(self.rgb_bytes) != self.width * self.height * 3:
            raise CaptureInputError("capture_input_invalid")

    @classmethod
    def from_rgb(cls, rgb: np.ndarray, attempt_id: str, screen_generation: str,
                 metadata: dict | None = None) -> CapturedInput:
        """선택한 H×W×3 uint8 픽셀을 복사해 원본 Qt/NumPy 버퍼에서 분리한다."""
        if type(rgb) is not np.ndarray or rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3:
            raise CaptureInputError("capture_input_invalid")
        height, width, _ = rgb.shape
        _validate_dimensions(width, height)
        return cls(width, height, rgb.tobytes(order="C"), attempt_id, screen_generation,
                   {} if metadata is None else metadata)
