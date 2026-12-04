"""탐지 구간을 해당 OCR 발생의 원본 픽셀 토큰에 연결한다.

진입점 refine_candidates는 RGB/OCR/detail 소속을 먼저 검증한다. 후보의
Python 코드 포인트 [start, end)와 토큰의 정확한 원문 대응만 판단하며 이름을
다시 찾거나 좌표를 문자 수에 비례해 나누지 않는다. possible은 대응 가능이라는
뜻이며 글자 전체가 실제로 가려졌다는 보장은 아니다. 입력 객체는 수정하지 않는다.
"""
import copy
import hashlib
import time
from functools import lru_cache
import numpy as np
from coord_common import identity_of, digest, polygon_valid, raster

METHODS = ('coarse','detail','detail_padded')
PADDING_PIXELS = 2

def align_tokens(text, tokens):
    """원문 전체와 토큰 전체를 순서대로 대응시키고 원문의 공백만 건너뛴다.

    반복된 같은 글자를 다른 발생과 혼동하지 않도록 부분 문자열 검색을 쓰지 않는다.
    여러 코드 포인트로 된 토큰도 하나의 [start, end)로 보존한다. 완전한 대응이
    둘 이상이면 uncertain이므로 모호성 판별에는 서로 다른 두 경로만 필요하다.
    """
    if not isinstance(text,str) or any(not isinstance(t,str) or not t for t in tokens):
        return {'status':'unavailable','reason':'invalid_or_empty_token','spans':[]}
    @lru_cache(None)
    def visit(i,j):
        if j == len(tokens):
            return ((),) if all(c.isspace() for c in text[i:]) else ()
        token = tokens[j]
        answers=[]
        k=i
        while True:
            if text.startswith(token,k):
                for tail in visit(k+len(token),j+1):
                    path=((k,k+len(token)),)+tail
                    if path not in answers: answers.append(path)
                    if len(answers)==2:return tuple(answers)
            if k >= len(text) or not text[k].isspace():break
            k+=1
        return tuple(answers)
    paths = visit(0,0)
    if len(paths) != 1:
        return {'status':'uncertain' if paths else 'unavailable',
                'reason':'ambiguous_whitespace_alignment' if paths else 'token_sequence_mismatch','spans':[]}
    return {'status':'possible','reason':None,'spans':[list(p) for p in paths[0]],
            'rule':'unique full ordered exact alignment; whitespace-only omissions'}

def validate_binding(rgb, ocr, identity, details):
    """워커 생산과 GUI 소비 때 각각 현재 RGB/OCR/detail 결합을 확인한다."""
    if (identity['image_id'] != ocr['image_id'] or identity['ocr_run_id'] != ocr['run_id']
        or identity['ocr_sha256'] != digest(ocr) or identity['file_sha256'] != ocr['input']['sha256']
        or identity['width'] != rgb.width or identity['height'] != rgb.height
        or identity['rgb_sha256'] != hashlib.sha256(rgb.tobytes()).hexdigest()
        or details['identity'] != identity):
        raise ValueError('Image/run/RGB/OCR/detail identity mismatch')
    ids = [u['id'] for u in ocr['units']]
    if len(set(ids)) != len(ids):raise ValueError('Duplicate source unit ID')
    detail_ids=[u['unit_id'] for u in details['units']]
    if len(set(detail_ids)) != len(detail_ids) or set(detail_ids)-set(ids):
        raise ValueError('Unknown or duplicate detail unit ID')

def _detail_correspondence(unit, child, segment, detail_status, size):
    """검증한 원문 구간 하나에 대응하는 토큰·상태·진단을 반환한다.

    전체 추출 실패 → 부모 발생 일치 → 자식 상태 → 전체 토큰 정렬 → 구간 경계
    순서로 판단한다. 중간 토큰에서 실패하면 가림용 polygon은 모두 폐기하되,
    실패 전까지의 token_mapping은 원인 확인용 진단으로 남기는 기존 계약이다.
    """
    polygons, selected, alignment = [], [], None
    status, reason = 'unavailable', 'missing_detail_unit'
    if detail_status in ('failure', 'indeterminate'):
        reason = 'detail_extraction_' + detail_status
    elif child:
        if child.get('text') != unit['text'] or child.get('polygons') != unit['polygons']:
            status, reason = 'uncertain', 'detail_parent_mismatch'
        elif child.get('status') not in ('ok', 'possible'):
            status = 'uncertain' if child.get('status') == 'uncertain' else 'unavailable'
            reason = 'detail_unit_' + child.get('status', 'unknown')
        else:
            tokens = child['tokens']
            alignment = align_tokens(unit['text'], [token['text'] for token in tokens])
            status, reason = alignment['status'], alignment['reason']
            if status == 'possible':
                start, end = segment['start'], segment['end']
                for index, (left, right) in enumerate(alignment['spans']):
                    if left >= end or right <= start:
                        continue
                    if not start <= left < right <= end:
                        status, reason = 'uncertain', 'indivisible_token_crosses_candidate_boundary'
                        break
                    token = tokens[index]
                    polygon = token.get('polygon')
                    if not polygon_valid(polygon, *size):
                        status, reason = 'unavailable', 'invalid_or_missing_token_polygon'
                        break
                    selected.append(dict(token_index=index, span=[left, right], text=unit['text'][left:right],
                                         score=token.get('score'), score_status=token.get('score_status')))
                    polygons.append(copy.deepcopy(polygon))
                if status == 'possible' and not polygons:
                    status, reason = 'unavailable', 'no_nonspace_token_for_segment'
    return dict(status=status, reason=reason, detail_polygons=polygons if status == 'possible' else [],
                token_mapping=selected, full_unit_alignment=alignment)


def refine_candidates(rgb, ocr, identity, candidates, details):
    """현재 이미지 후보를 검증하고 원문 구간별 coarse/detail 결과를 만든다.

    후보 ID/유형/구간은 사본에 그대로 보존한다. coarse는 해당 원본 OCR 조각 전체,
    detail은 구간 안에 완전히 들어오는 토큰 quad다. 후보별 상태 집계와 정상 0개
    판단은 모든 구간 대응 이후에 한다. 선택·fallback 적용은 출력 계층의 책임이다.
    """
    started=time.perf_counter()
    identity=identity_of(identity)
    validate_binding(rgb,ocr,identity,details)
    units={u['id']:u for u in ocr['units']}
    children={u['unit_id']:u for u in details['units']}
    output=[]; seen=set()
    for candidate in candidates:
        if candidate['id'] in seen or not candidate['segments'] or candidate['type'] not in {'NAME','PHONE','EMAIL','ACCOUNT_ID'}:
            raise ValueError('Invalid candidate identity/type/segments')
        seen.add(candidate['id']); segments=[]
        for si,s in enumerate(candidate['segments']):
            u=units[s['block_id']]; a,b=s['start'],s['end']
            if type(a) is not int or type(b) is not int or not 0<=a<b<=len(u['text']) or u['text'][a:b]!=s['text']:
                raise ValueError('Segment must be an exact original code-point slice')
            coarse=copy.deepcopy(u['polygons']) if u['location_status']=='valid' else []
            if any(not polygon_valid(p,rgb.width,rgb.height) for p in coarse):
                raise ValueError('Invalid source polygon')
            child=children.get(u['id'])
            correspondence = _detail_correspondence(u, child, s, details['status'], rgb.size)
            segments.append(dict(segment_index=si,segment=copy.deepcopy(s),unit_id=u['id'],
                **correspondence,detail_reasons=copy.deepcopy(child.get('reasons',[])) if child else [],
                coarse_polygons=coarse,
                coordinate_source='RapidOCR CTC estimate restored to original pixel boundaries',
                glyph_coverage='unproven; status describes correspondence only'))
        statuses=[s['status'] for s in segments]
        status='possible' if all(s=='possible' for s in statuses) else 'uncertain' if 'uncertain' in statuses or 'possible' in statuses else 'unavailable'
        output.append(dict(id=candidate['id'],type=candidate['type'],segments=copy.deepcopy(candidate['segments']),
            original_candidate=copy.deepcopy(candidate),status=status,segment_results=segments))
    return dict(schema='ocr-coordinate-refinement-v0',identity=identity,source_status=ocr['status'],
        detail_status=details['status'],state='normal_zero_candidates' if not candidates and ocr['status']=='ok' and details['status']=='ok' else 'candidates' if candidates else 'incomplete',
        candidates=output,methods=list(METHODS),
        settings=dict(detail_padded=dict(operation='binary raster Chebyshev dilation',
                      radius_original_pixels=PADDING_PIXELS,border='clip to original frame',
                      scope='each supported segment; no expansion of coarse fallback')),
        mapping_seconds=time.perf_counter()-started)

def candidate_mask(candidate, size, method='detail', fallback=False):
    if method not in METHODS:raise ValueError('Unsupported method')
    mask=np.zeros(size[::-1],bool); substituted=[]
    for s in candidate['segment_results']:
        use_coarse=method=='coarse' or (fallback and s['status']!='possible')
        polygons=s['coarse_polygons'] if use_coarse else s['detail_polygons']
        part=raster(polygons,size)
        if method=='detail_padded' and not use_coarse:
            import cv2
            part=cv2.dilate(part.astype(np.uint8),np.ones((2*PADDING_PIXELS+1,2*PADDING_PIXELS+1),np.uint8),
                            borderType=cv2.BORDER_CONSTANT,borderValue=0)!=0
        mask |= part
        if method!='coarse' and use_coarse:
            substituted.append(dict(segment_index=s['segment_index'],reason=s['reason'],available=bool(polygons)))
    return mask,substituted
