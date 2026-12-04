"""원본 픽셀 마스크 안에 고정 개인정보 유형 라벨을 배치한다.

원본 RGB·OCR 원문·좌표 추정·Qt 객체·지속 캐시를 받지 않는다. 반환 patch는
검정 바탕의 불투명 회색조 사각형이다. core.render가 union 전체를 먼저 지운 뒤
patch를 쓴다. 라벨 공간이 없으면 검정 가림을 유지하고 생략 이유를 돌려준다.
"""

import hashlib
import io
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, __version__ as PILLOW_VERSION, features


VERSION = 'type-label-layout-v3'
LABELS = {'NAME': '[이름]', 'PHONE': '[전화번호]', 'EMAIL': '[이메일]',
          'ACCOUNT_ID': '[계정]'}
BITS = {name: 1 << index for index, name in enumerate(LABELS)}
MIN_FONT_SIZE = 12
MAX_FONT_SIZE = 32
PRESERVATION_FONT_CAP = 20
PADDING = 2


class LabelError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _font_source():
    path = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / 'malgun.ttf'
    try:
        data = path.read_bytes()
    except OSError:
        raise LabelError('LABEL_FONT_UNAVAILABLE') from None
    return path, data


def _settings(style, path=None, data=None):
    result = dict(style=style, layout_version=VERSION)
    if style == 'type_label':
        result.update(font_path=str(path), font_sha256=hashlib.sha256(data).hexdigest(),
                      min_font_size=MIN_FONT_SIZE, max_font_size=MAX_FONT_SIZE,
                      padding=PADDING, ink_bbox='nonzero_crop', pillow=PILLOW_VERSION,
                      freetype=features.version_module('freetype2'), layout_engine='BASIC',
                      labels=dict(LABELS),
                      priority='candidate_id_then_font_size_area_top_left',
                      placement='center_ink_in_valid_rectangle_floor_half',
                      preservation_font_cap=PRESERVATION_FONT_CAP,
                      reservation='future_cap20_label_footprints_before_enlargement')
    return result


def settings(style):
    """Serializable expression identity; black does not require a font."""
    if not isinstance(style, str) or style not in {'black', 'type_label'}:
        raise LabelError('LABEL_STYLE_INVALID')
    return _settings(style, *_font_source()) if style == 'type_label' else _settings(style)


def _bitmap(label, font):
    left, top, right, bottom = font.getbbox(label)
    if right <= left or bottom <= top:
        raise LabelError('LABEL_GLYPH_INVALID')
    # Font metrics include advance/side bearings. Crop the actual nonzero ink,
    # including antialiasing, before adding symmetric safety padding.
    guard = 8
    image = Image.new('L', (right - left + 2 * guard, bottom - top + 2 * guard), 0)
    ImageDraw.Draw(image).text((guard - left, guard - top), label, font=font, fill=255)
    box = image.getbbox()
    if box is None or box[0] <= 0 or box[1] <= 0 or box[2] >= image.width or box[3] >= image.height:
        raise LabelError('LABEL_GLYPH_CLIPPED')
    ink = np.asarray(image.crop(box))
    bitmap = np.zeros((ink.shape[0] + 2 * PADDING, ink.shape[1] + 2 * PADDING), np.uint8)
    bitmap[PADDING:-PADDING, PADDING:-PADDING] = ink
    bitmap.setflags(write=False)
    return bitmap


def _best_rectangle(allowed, choices):
    """Enumerate histogram rectangles once, with O(row width) scratch.

    Choices are descending (font size, bitmap) pairs. No per-size image scan.
    Adjacent equal histogram heights are compressed into runs; identical mask
    rows are evaluated only at the last row, where every rectangle is taller.
    Short/narrow histogram spans that cannot hold the smallest ink are skipped.
    """
    rows, columns = allowed.shape
    min_height = min(bitmap.shape[0] for _, bitmap in choices)
    min_width = min(bitmap.shape[1] for _, bitmap in choices)
    if rows < min_height or columns < min_width:
        return None

    def fits(width, height):
        for size, bitmap in choices:
            if bitmap.shape[1] <= width and bitmap.shape[0] <= height:
                return size, bitmap
        return None

    # The common rectangle path also guarantees centering on the whole mask.
    if allowed.all():
        chosen = fits(columns, rows)
        return (chosen[0], chosen[1], (0, 0, columns, rows)) if chosen else None
    heights = np.zeros(columns, dtype=np.int32)
    best, score = None, None
    for bottom in range(rows):
        heights += 1
        heights[~allowed[bottom]] = 0
        if bottom + 1 < rows and np.array_equal(allowed[bottom], allowed[bottom + 1]):
            continue
        valid = heights >= min_height
        edges = np.flatnonzero(np.diff(np.r_[False, valid, False]))
        for left, right in zip(edges[::2], edges[1::2]):
            if right - left < min_width:
                continue
            changes = np.r_[left, left + 1 + np.flatnonzero(np.diff(heights[left:right])), right]
            stack = []
            for position in changes:
                height = int(heights[position]) if position < right else 0
                start = int(position)
                while stack and stack[-1][1] > height:
                    start, previous_height = stack.pop()
                    width = int(position) - start
                    if width < min_width:
                        continue
                    area = width * previous_height
                    if score and score[0] == choices[0][0] and area < score[1]:
                        continue
                    chosen = fits(width, previous_height)
                    if chosen is None:
                        continue
                    top = bottom - previous_height + 1
                    candidate_score = (chosen[0], area, -top, -start, -previous_height, -width)
                    if score is None or candidate_score > score:
                        score = candidate_score
                        best = chosen[0], chosen[1], (start, top, width, previous_height)
                if not stack or stack[-1][1] < height:
                    stack.append((start, height))
    return best


def layout(masks, selected_types, configuration):
    """Return (patches, notes), never modifying caller masks.

    Each patch has candidate_id/type/x/y/bitmap. Its complete rectangle,
    including two black padding pixels, lies in that candidate's mask, avoids
    all other selected *types*, and avoids every earlier label rectangle.
    Invalid configuration/font/masks/types fail closed; ordinary inability to
    fit a complete label leaves black and produces a fixed omission reason.
    """
    if not isinstance(configuration, dict):
        raise LabelError('LABEL_SETTINGS_INVALID')
    style = configuration.get('style')
    if not isinstance(style, str) or style not in {'black', 'type_label'}:
        raise LabelError('LABEL_STYLE_INVALID')
    data = None
    if style == 'type_label':
        path, data = _font_source()
        expected = _settings(style, path, data)
    else:
        expected = _settings(style)
    if configuration != expected:
        raise LabelError('LABEL_SETTINGS_CHANGED')
    if (not isinstance(masks, dict) or not isinstance(selected_types, dict)
            or not all(isinstance(cid, str) and cid in masks for cid in selected_types)):
        raise LabelError('LABEL_SELECTION_INVALID')
    if any(not isinstance(kind, str) or kind not in LABELS for kind in selected_types.values()):
        raise LabelError('LABEL_TYPE_INVALID')
    shape = None
    for mask in masks.values():
        if (not isinstance(mask, np.ndarray) or mask.dtype != bool or mask.ndim != 2
                or min(mask.shape) < 1 or (shape is not None and mask.shape != shape)):
            raise LabelError('LABEL_MASK_INVALID')
        shape = mask.shape
    if style == 'black' or not selected_types:
        return [], []
    # The existing image/candidate/mask budgets also bound this renderer.
    from windows.runtime.request_protocol import MAX_PIXELS, MAX_SIDE, MAX_CANDIDATES, MAX_MASK_BYTES
    if (max(shape) > MAX_SIDE or shape[0] * shape[1] > MAX_PIXELS
            or len(masks) > MAX_CANDIDATES
            or (len(masks) + 4) * shape[0] * shape[1] > MAX_MASK_BYTES):
        raise LabelError('LABEL_MEMORY_LIMIT')
    try:
        bitmaps = {kind: [] for kind in sorted(set(selected_types.values()))}
        for size in range(MAX_FONT_SIZE, MIN_FONT_SIZE - 1, -1):
            # Do not retain a font byte buffer per size; only small ink bitmaps.
            font = ImageFont.truetype(io.BytesIO(data), size, layout_engine=ImageFont.Layout.BASIC)
            for kind in bitmaps:
                bitmaps[kind].append((size, _bitmap(LABELS[kind], font)))
        del font
    except LabelError:
        raise
    except Exception:
        raise LabelError('LABEL_FONT_RENDER_FAILED') from None
    flags = np.zeros(shape, dtype=np.uint8)
    for cid, kind in selected_types.items():
        np.bitwise_or(flags, BITS[kind], out=flags, where=masks[cid])
    # Preserve every previously placeable cap-20 label before enlargement.
    # When processing cid, all later reference footprints remain available:
    # every earlier enlarged label avoided them. Thus cid's own reference
    # footprint is still valid even if its preferred larger label cannot fit.
    reference_choices = {kind: [(size, bitmap) for size, bitmap in choices
                                if size <= PRESERVATION_FONT_CAP]
                         for kind, choices in bitmaps.items()}
    reference, _ = _place(masks, selected_types, flags, reference_choices)
    patches, notes = _place(masks, selected_types, flags, bitmaps, reference)
    if not {p['candidate_id'] for p in reference}.issubset({p['candidate_id'] for p in patches}):
        raise LabelError('LABEL_PRESERVATION_FAILED')
    return patches, notes


def _place(masks, selected_types, flags, bitmaps, reservations=()):
    """One deterministic placement pass; only small patch rectangles persist."""
    patches, notes = [], []
    for cid in sorted(selected_types):
        kind, mask = selected_types[cid], masks[cid]
        choices = bitmaps[kind]
        ys, xs = np.flatnonzero(mask.any(axis=1)), np.flatnonzero(mask.any(axis=0))
        if not ys.size or not xs.size:
            notes.append(dict(candidate_id=cid, reason='empty_mask'))
            continue
        x0, y0, x1, y1 = int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1
        roi = mask[y0:y1, x0:x1]
        allowed = roi & (flags[y0:y1, x0:x1] == BITS[kind])
        mixed_type = not np.array_equal(allowed, roi)
        collision = False
        for patch in patches:
            px, py = patch['x'], patch['y']
            ph, pw = patch['bitmap'].shape
            lx, ly, rx, by = max(x0, px), max(y0, py), min(x1, px + pw), min(y1, py + ph)
            if lx < rx and ly < by:
                collision = collision or bool(allowed[ly - y0:by - y0, lx - x0:rx - x0].any())
                allowed[ly - y0:by - y0, lx - x0:rx - x0] = False
        reserved_ids = []
        for reserved in reservations:
            if reserved['candidate_id'] <= cid:
                continue
            px, py = reserved['x'], reserved['y']
            ph, pw = reserved['bitmap'].shape
            lx, ly, rx, by = max(x0, px), max(y0, py), min(x1, px + pw), min(y1, py + ph)
            if lx < rx and ly < by and allowed[ly-y0:by-y0, lx-x0:rx-x0].any():
                reserved_ids.append(reserved['candidate_id'])
                allowed[ly-y0:by-y0, lx-x0:rx-x0] = False
        chosen = _best_rectangle(allowed, choices)
        if chosen is None:
            # A single scan of final safe space; flags describe constraints,
            # without rescanning the image for every size or omission cause.
            notes.append(dict(candidate_id=cid, reason='insufficient_safe_space',
                              different_type_overlap=mixed_type, label_collision=collision,
                              reserved_candidate_ids=reserved_ids))
            continue
        size, bitmap, (rx, ry, rw, rh) = chosen
        height, width = bitmap.shape
        x, y = x0 + rx + (rw - width) // 2, y0 + ry + (rh - height) // 2
        if not allowed[y-y0:y-y0+height, x-x0:x-x0+width].all():
            raise LabelError('LABEL_PLACEMENT_INVALID')
        patches.append(dict(candidate_id=cid, type=kind, x=x, y=y, bitmap=bitmap,
                            font_size=size, placement_region=[x0+rx, y0+ry, rw, rh],
                            reserved_candidate_ids=reserved_ids))
        notes.append(dict(candidate_id=cid, reason='drawn', font_size=size,
                          reserved_candidate_ids=reserved_ids))
    return patches, notes
