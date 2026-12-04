"""Explicit synthetic GUI double. No OCR/NER/detection accuracy claim."""
import copy
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src/gui'))
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import core


def synthetic_document(image, key, candidates):
    """Create a renderer-only double without loading private saved analyses."""
    rgb = np.asarray(image).copy()
    rgb.setflags(write=False)
    analysis = dict(
        analysis_id=key, candidate_version=core.api.digest(candidates),
        identity=dict(image_id=key, width=image.width, height=image.height,
                      rgb_sha256=core.rgb_hash(rgb), file_sha256='0' * 64),
        statuses=dict(status='ok', stages={k: 'ok' for k in core.UPSTREAM | {'detail'}},
                      coordinates={c['id']: 'possible' for c in candidates}),
    )
    analysis['analysis_digest'] = core.api.digest(analysis)
    doc = core.Document(key, analysis, {'refined': {'candidates': candidates},
                                      'detail': {'units': []}}, rgb, '')
    doc.binding = doc.fingerprint()
    doc.validate()
    return doc


def four_types():
    image = Image.new('RGB', (640, 380), '#f5f7fb')
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype('C:/Windows/Fonts/malgun.ttf', 24)
    draw.text((24, 14), '합성 예시 · 유형 표시 출력 검사', font=font, fill='#182b46')
    examples = [('NAME', '이름', '가상인물'), ('PHONE', '전화번호', '010-0000-0000'),
                ('EMAIL', '이메일', 'demo@example.invalid'), ('ACCOUNT_ID', '계정', '@synthetic_demo')]
    candidates = []
    for i, (kind, title, value) in enumerate(examples):
        y = 75 + i*70
        draw.text((24, y), title, font=font, fill='#182b46')
        draw.text((172, y), value, font=font, fill='#182b46')
        segment = dict(block_id=f'synthetic:{i}', start=0, end=len(value), text=value)
        polygon = [[168,y-3],[590,y-3],[590,y+40],[168,y+40]]
        result = dict(segment_index=0, segment=segment, status='possible', reason=None,
                      detail_polygons=[polygon], coarse_polygons=[polygon], token_mapping=[])
        candidates.append(dict(id=f'synthetic-{i}', type=kind, segments=[segment],
                               status='possible', segment_results=[result]))
    return synthetic_document(image, 'label-synthetic-double', candidates)


def adaptive_types():
    """Synthetic mask geometry; unrelated to the user's original input."""
    image = Image.new('RGB', (640, 410), '#f5f7fb')
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype('C:/Windows/Fonts/malgun.ttf', 16)
    draw.text((18, 12), '합성 후보 대역 · 100% 원본 픽셀 · 탐지 시험 아님', font=font, fill='#182b46')
    cases = [
        ('NAME', '좁은 이름', '가나', (220, 65, 247, 88)),
        ('ACCOUNT_ID', '좁은 계정', '@ab', (220, 110, 251, 131)),
        ('PHONE', '큰 전화번호', '010-0000-0000', (220, 155, 600, 215)),
        ('EMAIL', '낮고 넓은 이메일', 'demo@example.invalid', (220, 240, 600, 262)),
        ('NAME', '너무 작은 이름', '가나', (220, 290, 244, 308)),
        ('NAME', '보통 이름', '가상인물', (220, 345, 310, 377)),
    ]
    candidates = []
    for i, (kind, title, value, rect) in enumerate(cases):
        x0,y0,x1,y1 = rect
        draw.text((18, y0), title, font=font, fill='#182b46')
        # Source content is synthetic and deliberately independent of label layout.
        draw.rectangle((x0,y0,x1-1,y1-1), fill='#a0c0d0')
        segment = dict(block_id=f'adaptive:{i}', start=0, end=len(value), text=value)
        polygon = [[x0,y0],[x1-1,y0],[x1-1,y1-1],[x0,y1-1]]
        result = dict(segment_index=0, segment=segment, status='possible', reason=None,
                      detail_polygons=[polygon], coarse_polygons=[polygon], token_mapping=[])
        candidates.append(dict(id=f'adaptive-{i}', type=kind, segments=[segment],
                               status='possible', segment_results=[result]))
    return synthetic_document(image, 'adaptive-label-synthetic-double', candidates)
