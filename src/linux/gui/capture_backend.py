"""Measured Qt viewport-to-source-pixel transform, shared by X11 and Wayland."""
from dataclasses import dataclass

class CaptureError(RuntimeError):
    pass

class SelectionError(ValueError):
    pass

@dataclass(frozen=True)
class RasterTransform:
    """연속적인 overlay 가장자리를 실측 viewport/래스터 크기로 변환한다.

    낮은 가장자리는 floor, 높은 가장자리는 ceil로 포함 픽셀을 정한다.
    이미 정수 픽셀 경계에서 역변환한 값은 부동소수 오차 때문에 한 칸 늘리지 않는다.
    """

    viewport_width: int
    viewport_height: int
    raster_width: int
    raster_height: int

    def __post_init__(self):
        sizes = self.viewport_width, self.viewport_height, self.raster_width, self.raster_height
        if any(type(size) is not int or size <= 0 for size in sizes):
            raise SelectionError("invalid viewport or raster dimensions")

    @property
    def scale_x(self):
        return self.raster_width / self.viewport_width

    @property
    def scale_y(self):
        return self.raster_height / self.viewport_height

    def selection_to_pixels(self, start, end):
        x0, y0 = start
        x1, y1 = end
        left, right = _span(x0, x1, self.viewport_width, self.raster_width)
        top, bottom = _span(y0, y1, self.viewport_height, self.raster_height)
        return left, top, right, bottom

    def pixels_to_viewport(self, box):
        left, top, right, bottom = box
        if (any(type(value) is not int for value in box)
                or not 0 <= left < right <= self.raster_width
                or not 0 <= top < bottom <= self.raster_height):
            raise SelectionError("invalid raster bounds")
        return (
            left * self.viewport_width / self.raster_width,
            top * self.viewport_height / self.raster_height,
            right * self.viewport_width / self.raster_width,
            bottom * self.viewport_height / self.raster_height,
        )


def _span(first, last, viewport, raster):
    if any(not 0 <= edge <= viewport for edge in (first, last)):
        raise SelectionError("selection is outside the overlay viewport")
    if first == last:
        raise SelectionError("selection has zero area")
    low, high = sorted((first, last))
    lower, _ = _edge_bounds(low, viewport, raster)
    _, upper = _edge_bounds(high, viewport, raster)
    return lower, upper


def _edge_bounds(edge, viewport, raster):
    nearest = round(edge * raster / viewport)
    # Preserve the inverse of a displayed pixel edge without tolerances that
    # would snap nearby, distinct mouse positions to the same edge.
    if edge == nearest * viewport / raster:
        return nearest, nearest
    numerator, denominator = edge.as_integer_ratio()
    floor, remainder = divmod(numerator * raster, denominator * viewport)
    return floor, floor + bool(remainder)


