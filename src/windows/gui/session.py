"""검증된 입력·분석에서 선택 영역과 실제 출력 RGB를 만드는 GUI 공통 로직.

Document는 원본 RGB와 분석의 결합, Plan은 특정 선택의 원본 픽셀 마스크,
Session은 현재 입력·승인·출력의 수명을 맡는다. Qt나 추론 프로세스는 다루지
않으며, app.Window가 작업 완료를 GUI 스레드에서 Session에 반영한다.
제품 모듈은 src 아래의 플랫폼별 기능 폴더에서 불러온다.
"""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[3]
import sys
sys.dont_write_bytecode = True

import copy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from types import ModuleType

import numpy as np
from PIL import Image
import windows.output.labels as type_labels

VERSION = 'GUI-LABEL03-v0.1'
DEFAULT_PRESENTATION = 'type_label'

HERE = _APP_ROOT / 'src/windows'
sys.path.insert(0, str(_APP_ROOT / 'src/windows/engine/pipeline'))
from windows.engine.pipeline.dependencies import load
# 계산 API의 실제 소유 모듈을 기존 이름으로 한 번만 로드한다. 저장 분석의
# 재수출 사슬을 거치지 않으며, 나중에 저장본/worker가 import해도 같은 객체다.
api = load('integration', _APP_ROOT / 'src/windows/engine/pipeline/integration.py')
mm = load('mask_method', _APP_ROOT / 'src/windows/engine/geometry/masking.py')
_TAIL_PATH = _APP_ROOT / 'src/windows/engine/geometry/boundary.py'
_TAIL_BYTES = _TAIL_PATH.read_bytes()
_TAIL_SHA = hashlib.sha256(_TAIL_BYTES).hexdigest()
tail_boundary = ModuleType('gui_terminal_ink_separator')
tail_boundary.__file__ = str(_TAIL_PATH)
exec(compile(_TAIL_BYTES, str(_TAIL_PATH), 'exec'), tail_boundary.__dict__)
del _TAIL_BYTES
METHOD = 'segment_hull_caps_v1'
UPSTREAM = {'OCR', 'NER', 'detection', 'N1', 'C1', 'FULL', 'FIELD', 'RECALL', 'ACCOUNT', 'ACCOUNT2', 'relations'}
# 알려진 좌표 적용 실패만 구간 실패로 남긴다. 임의의 실행 오류를 빈 마스크로
# 숨기면 실패가 '후보 없음'처럼 보이므로 그 외 ValueError는 전체 작업을 거부한다.
GEOMETRY_ERRORS = {'Possible segment must contain valid original-coordinate token quads',
                   'Polygon has no area', 'Degenerate polygon', 'Invalid token edge',
                   'Invalid convex polygon', 'invalid quad', 'quad out of bounds',
                   'nonconvex or degenerate quad'}


class BoundaryError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rgb_hash(rgb):
    return hashlib.sha256(rgb.tobytes()).hexdigest()


def catalog():
    return json.loads((_APP_ROOT / 'config/windows/gui/catalog.json').read_text(encoding='utf-8'))


def upstream_issues(analysis):
    stages = analysis.get('statuses', {}).get('stages', {})
    problems = [f'{key}: {stages.get(key, "unconfirmed")}' for key in sorted(UPSTREAM) if stages.get(key) != 'ok']
    problems += [f'{key}: {value}' for key, value in stages.items()
                 if key not in UPSTREAM | {'detail'} and value != 'ok']
    if stages.get('detail') not in {'ok', 'partial_failure', 'failure'}:
        problems.append('detail cause: unconfirmed')
    # 부분 실패라면 상세좌표/구간 상태에서 원인을 확인할 수 있어야 한다.
    statuses = analysis.get('statuses', {})
    if statuses.get('status') not in {'ok', 'partial_failure', 'failure'}:
        problems.append('aggregate: unconfirmed')
    if (statuses.get('status') != 'ok' and stages.get('detail') == 'ok'
            and all(v == 'possible' for v in statuses.get('coordinates', {}).values())):
        problems.append('aggregate cause: unconfirmed')
    return problems


@dataclass
class Document:
    """fresh_consumer 또는 저장본 검증기가 넘긴 한 이미지의 분석과 원본.

    rgb는 [y, x, RGB] 순서의 uint8 배열이며 화면 배율과 무관한 원본 픽셀이다.
    blobs에는 OCR 원문, 탐지 후보, 상세좌표와 연결 결과가 있다. 후보 구간의
    start/end는 해당 OCR unit 원문의 Python 코드 포인트 [start, end) 구간이다.
    binding은 RGB와 두 dict 전체를 묶는다. 쓰기 금지 배열만 믿지 않고 각 출력
    경계에서 fingerprint를 재검사해 중첩 dict 변경까지 검출한다.
    """
    key: str
    analysis: dict
    blobs: dict
    rgb: np.ndarray
    binding: str

    @property
    def candidates(self):
        return self.blobs['refined']['candidates']

    def fingerprint(self):
        return api.digest(dict(analysis=self.analysis, blobs=self.blobs, rgb=rgb_hash(self.rgb)))

    def validate(self):
        if self.rgb.dtype != np.uint8 or self.rgb.ndim != 3 or self.rgb.shape[2] != 3:
            raise BoundaryError('RGB_INVALID')
        identity = self.analysis['identity']
        if (self.rgb.shape != (identity['height'], identity['width'], 3)
                or rgb_hash(self.rgb) != identity['rgb_sha256'] or self.fingerprint() != self.binding):
            raise BoundaryError('DOCUMENT_CHANGED')


def load_document(key):
    matches = [e for e in catalog() if e['key'] == key]
    if len(matches) != 1:
        raise BoundaryError('CATALOG_ENTRY_INVALID')
    e = matches[0]
    run_path, directory, image = map(Path, (e['run'], e['analysis_directory'], e['image_path']))
    if sha(run_path) != e['run_sha256'] or sha(image) != e['file_sha256']:
        raise BoundaryError('CATALOG_SOURCE_CHANGED')
    run = json.loads(run_path.read_text(encoding='utf-8'))
    records = [r for r in run['records'] if r['image_id'] == key]
    if len(records) != 1:
        raise BoundaryError('CATALOG_RECORD_INVALID')
    row = records[0]
    arm = row['arms']['improved']
    if ((run_path.parent / arm['analysis_directory']).resolve() != directory.resolve()
            or Path(row['image_path']).resolve() != image.resolve()
            or sha(directory / 'analysis.json') != e['analysis_sha256']):
        raise BoundaryError('CATALOG_BINDING_INVALID')
    with Image.open(image) as im:
        if im.format != 'PNG' or im.mode != 'RGB' or getattr(im, 'n_frames', 1) != 1 or im.getexif().get(274, 1) != 1:
            raise BoundaryError('INPUT_FORMAT_UNSUPPORTED')
    # 일반 JSON 로더로 대체하지 않는다. 생산 코드·입력·동결 방법·관계 소속을
    # account2_output의 전용 로더가 함께 검증한다. 배포 catalog는 기본적으로 비어 있다.
    output = load('gui_account2_output', _APP_ROOT / 'src/windows/engine/accounts/joint_output.py')
    analysis, blobs, pil = output.load_analysis(directory)
    if (analysis['arm'] != 'improved' or analysis['analysis_digest'] != arm['analysis_digest']
            or analysis['identity']['image_id'] != key or pil.mode != 'RGB'
            or Path(analysis['source']['input_path']).resolve() != image.resolve()):
        raise BoundaryError('ANALYSIS_BINDING_INVALID')
    rgb = np.asarray(pil).copy()
    rgb.setflags(write=False)
    doc = Document(key, analysis, blobs, rgb, '')
    doc.binding = doc.fingerprint()
    doc.validate()
    return doc


def check_mask(mask, shape):
    if not isinstance(mask, np.ndarray) or mask.dtype != bool or mask.shape != shape:
        raise BoundaryError('MASK_SHAPE_DTYPE_INVALID')


@dataclass
class Plan:
    """Document와 (generation, revision)에 결합된 선택별 픽셀 계산 결과.

    masks는 해제 후보까지 포함한 후보별 bool[y, x], union은 선택 후보의 OR다.
    segments/fallback_segments/unresolved는 선택한 구간만 담고, overlaps는
    그 union에 걸친 해제 후보를 담는다. token은 이 내용 전체의 무결성 서명이다.
    """
    token: str
    generation: int
    revision: int
    binding: str
    selection: dict
    fallback: bool
    union: np.ndarray
    masks: dict
    segments: list
    fallback_segments: list
    unresolved: list
    overlaps: list
    equivalence_unavailable: list


def plan_signature(plan):
    if sha(_TAIL_PATH) != _TAIL_SHA:
        raise BoundaryError('MASK_SOURCE_CHANGED')
    return api.digest(dict(generation=plan.generation, revision=plan.revision, binding=plan.binding,
                           selection=plan.selection, method=METHOD, settings=mm.settings(METHOD),
                           terminal_boundary=tail_boundary.settings(), terminal_source=_TAIL_SHA,
                           fallback=plan.fallback, union=rgb_hash(plan.union),
                           masks={cid: rgb_hash(mask) for cid, mask in plan.masks.items()},
                           segments=plan.segments, fallback_segments=plan.fallback_segments,
                           unresolved=plan.unresolved, overlaps=plan.overlaps,
                           equivalence_unavailable=plan.equivalence_unavailable))


def validate_plan(doc, plan):
    doc.validate()
    api.validate_selection(doc.analysis, doc.candidates, plan.selection)
    if doc.binding != plan.binding or type(plan.fallback) is not bool:
        raise BoundaryError('STALE_PLAN')
    check_mask(plan.union, doc.rgb.shape[:2])
    for mask in plan.masks.values():
        check_mask(mask, doc.rgb.shape[:2])
    if plan_signature(plan) != plan.token:
        raise BoundaryError('PLAN_CHANGED')


def _build_candidate_mask(doc, candidate, size, shape, fallback, selected):
    """한 후보의 구간별 적용과 기존 전체 적용의 동등성을 함께 계산한다.

    size는 라이브러리용 (width, height), shape은 NumPy용 (height, width)다.
    구간별 토큰 마스크를 terminal boundary로 제한한 뒤 실제 mask에 합친다.
    legacy_mask는 제한 전 구간 합집합으로, 기존 후보 전체 함수와 비교하는
    용도다. 둘을 합치면 경계 보정과 회귀 검증의 의미가 달라진다.
    """
    cid = candidate['id']
    segments, substitutions, unresolved, equiv_missing = [], [], [], []
    mask = np.zeros(shape, dtype=bool)
    legacy_mask = np.zeros(shape, dtype=bool)
    known_errors = []
    rows = candidate['segment_results']
    if ([s['segment_index'] for s in rows] != list(range(len(candidate['segments'])))
            or [s['segment'] for s in rows] != candidate['segments']):
        raise BoundaryError('SEGMENT_BINDING_INVALID')
    for segment in rows:
        if segment['status'] not in {'possible', 'uncertain', 'unavailable'}:
            raise BoundaryError('SEGMENT_STATUS_INVALID')
        projection = dict(candidate, segment_results=[segment])
        state, error, boundary = 'applied', None, None
        try:
            part, applied = mm.candidate_mask(projection, size, method=METHOD, fallback=fallback)
            check_mask(part, shape)
            legacy_mask |= part
            part, boundary = tail_boundary.restrict(part, doc.rgb, candidate, segment,
                                                    doc.blobs.get('detail_geometry', doc.blobs['detail']))
        except ValueError as ex:
            if str(ex) not in GEOMETRY_ERRORS:
                raise BoundaryError('UNEXPECTED_MASK_ERROR') from None
            error = str(ex)
            known_errors.append(error)
            part, applied, state = np.zeros(shape, dtype=bool), [], 'geometry_failure'
        if state == 'applied' and not part.any():
            state = 'empty'
        mask |= part
        rec = dict(candidate_id=cid, segment_index=segment['segment_index'],
                   segment=copy.deepcopy(segment['segment']), status=segment['status'],
                   state=state, pixels=int(part.sum()), fallback_attempted=bool(applied),
                   used_fallback=bool(applied) and bool(part.any()),
                   reason=segment.get('reason'), error=error, terminal_boundary=boundary)
        if selected:
            segments.append(rec)
            if state != 'applied':
                unresolved.append(rec)
            if applied and part.any():
                substitutions.append(rec)
    try:
        whole, _ = mm.candidate_mask(candidate, size, method=METHOD, fallback=fallback)
        check_mask(whole, shape)
        if not np.array_equal(legacy_mask, whole):
            raise BoundaryError('SEGMENT_UNION_MISMATCH')
    except ValueError as ex:
        if str(ex) not in known_errors:
            raise BoundaryError('UNEXPECTED_CANDIDATE_ERROR') from None
        if selected:
            equiv_missing.append(cid)
    mask.setflags(write=False)
    return mask, segments, substitutions, unresolved, equiv_missing


def build_plan(doc, selected_ids, generation, revision, fallback=True):
    """선택 스냅샷의 영역 계획을 만든다. 픽셀 출력·사용자 승인은 아직 하지 않는다.

    해제 후보도 계산해야 겹침과 전체 후보 동등성을 확인할 수 있다. 실패 구간은
    삭제하지 않고 unresolved에 남긴다. 실제 승인과 복사 여부는 Session/Window가
    이 계획의 token에 묶어 결정한다.
    """
    doc.validate()
    from windows.runtime.request_protocol import MAX_MASK_BYTES, MAX_CANDIDATES
    if (len(doc.candidates) > MAX_CANDIDATES
            or (len(doc.candidates) + 4) * doc.rgb.shape[0] * doc.rgb.shape[1] > MAX_MASK_BYTES):
        raise BoundaryError('MASK_MEMORY_LIMIT')
    if type(fallback) is not bool:
        raise BoundaryError('FALLBACK_NOT_BOOL')
    selection = api.make_selection(doc.analysis, doc.candidates, list(selected_ids))
    api.validate_selection(doc.analysis, doc.candidates, selection)
    size = (doc.rgb.shape[1], doc.rgb.shape[0])
    selected = set(selection['selected_ids'])
    union = np.zeros(doc.rgb.shape[:2], dtype=bool)
    masks, segments, substitutions, unresolved, equiv_missing = {}, [], [], [], []
    for candidate in doc.candidates:
        cid = candidate['id']
        mask, rows, fallback_rows, failed_rows, missing = _build_candidate_mask(
            doc, candidate, size, union.shape, fallback, cid in selected)
        segments.extend(rows)
        substitutions.extend(fallback_rows)
        unresolved.extend(failed_rows)
        equiv_missing.extend(missing)
        masks[cid] = mask
        if cid in selected:
            union |= mask
    overlaps = [dict(candidate_id=cid, pixels=int((mask & union).sum()))
                for cid, mask in masks.items() if cid not in selected and (mask & union).any()]
    union.setflags(write=False)
    doc.validate()
    plan = Plan('', generation, revision, doc.binding, selection, fallback, union, masks,
                segments, substitutions, unresolved, overlaps, equiv_missing)
    plan.token = plan_signature(plan)
    return plan


def default_presentation(plan):
    if plan.selection['selected_ids'] and plan.union.any():
        presentation = type_labels.settings(DEFAULT_PRESENTATION)
        if not isinstance(presentation, dict) or presentation.get('style') != DEFAULT_PRESENTATION:
            raise type_labels.LabelError('LABEL_SETTINGS_INVALID')
        return presentation
    return None


def label_patches(doc, plan, presentation):
    if presentation is None:
        return [], []
    selected = set(plan.selection['selected_ids'])
    types = {c['id']: c['type'] for c in doc.candidates if c['id'] in selected}
    return type_labels.layout(plan.masks, types, presentation)


def validate_pixels(doc, plan, rgb, presentation=None):
    """출력의 모든 픽셀을 다시 만든 기대값과 대조한다. 화면 덮개 검사가 아니다."""
    validate_plan(doc, plan)
    presentation = default_presentation(plan) if presentation is None else presentation
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.shape != doc.rgb.shape:
        raise BoundaryError('OUTPUT_RGB_INVALID')
    # 유형 글자는 원본/출력의 글자 모양에서 추정하지 않고 고정 라벨로 재생성한다.
    # 마스크 밖은 원본, 안은 검정+라벨이어야 한다. 추가 메모리는 128행씩 제한한다.
    patches, _ = label_patches(doc, plan, presentation)
    for top in range(0, rgb.shape[0], 128):
        bottom = min(top + 128, rgb.shape[0])
        expected = doc.rgb[top:bottom].copy()
        expected[plan.union[top:bottom]] = 0
        for patch in patches:
            x, y, bitmap = patch['x'], patch['y'], patch['bitmap']
            lo, hi = max(top, y), min(bottom, y + bitmap.shape[0])
            if lo < hi:
                expected[lo-top:hi-top, x:x+bitmap.shape[1]] = bitmap[lo-y:hi-y, :, None]
        if not np.array_equal(rgb[top:bottom], expected):
            raise BoundaryError('OUTPUT_PIXELS_INVALID')


def render(doc, plan, presentation=None):
    """원본 복사본에 검정 마스크와 유형 라벨을 적용하고 검증한 읽기 전용 RGB 반환."""
    if upstream_issues(doc.analysis):
        raise BoundaryError('UPSTREAM_BLOCKED')
    validate_plan(doc, plan)
    presentation = default_presentation(plan) if presentation is None else presentation
    patches, _ = label_patches(doc, plan, presentation)
    result = doc.rgb.copy()
    result[plan.union] = 0
    for patch in patches:
        x, y, bitmap = patch['x'], patch['y'], patch['bitmap']
        result[y:y+bitmap.shape[0], x:x+bitmap.shape[1]] = bitmap[:, :, None]
    validate_pixels(doc, plan, result, presentation)
    result.setflags(write=False)
    return result


@dataclass(frozen=True)
class CaptureCopyIntent:
    """확정한 직접 캡처 한 번에만 유효한 자동 복사 의도.

    sequence는 캡처 영역 확정 후 입력 검증/분석 요청 전 읽은 Windows 번호다.
    분석 중 다른 내용을 복사하면
    게시를 중단한다. generation/intent/revision/mode도 현재 상태와 모두 같아야 한다.
    """
    generation: int
    intent: int
    revision: int
    mode: str
    sequence: int


    @property
    def stamp(self):
        """입력 세대·UI 의도·선택 수정·모드의 예약 당시 값. sequence와 별개다."""
        return self.generation, self.intent, self.revision, self.mode

    def automatic_for(self, session, intent, input_kind):
        """동일 캡처의 ON·자동 모드 예약인지 판정한다. OS에는 접근하지 않는다."""
        return (self.mode == 'auto' and session.enabled and input_kind == 'capture'
                and self.stamp == (session.generation, intent, session.revision, session.mode))

    def current_for(self, session, intent, input_kind, context):
        """입력 분석이 끝나도 예약을 만든 캡처 context와 검증 원본이 같아야 한다."""
        return (context == (session.generation, intent)
                and self.stamp == (session.generation, intent, session.revision, session.mode)
                and input_kind == 'capture' and session.enabled and session.mode == 'auto'
                and session.input is not None and session.input.kind == 'capture')


class Session:
    """GUI 스레드가 소유하는 현재 입력·선택·출력 상태. 설정은 메모리에만 남는다.

    generation은 새 입력/재분석마다, revision은 같은 입력의 선택·모드·ON/OFF
    등 출력 조건 변경마다 증가한다. 늦게 끝난 작업은 accept_*에서 배제한다.
    input(검증 원본)과 doc(분석)은 별개다. OFF/취소 후에도 input은 남을 수 있다.
    선택 변경은 plan → 표현 설정 → result와 경고 승인을 모두 무효화한다.
    Window의 intent는 controller 알림, copy_attempt는 중첩 확인창/복사 시도를
    구분하는 별도 번호다. 이 번호들을 generation/revision으로 대체하면 안 된다.
    """
    def __init__(self):
        self.generation = 0
        self.revision = 0
        self.enabled = True
        self.mode = 'auto'
        self._bound_presentation = None
        self.presentation_error = None
        self.input = None
        self.doc = None
        self.selected = []
        self.individual_selection = None
        self.analysis_state = 'unrequested'
        self.input_blocked = False
        self.plan = None
        self.result = None
        self.result_token = None
        self.fallback_confirmed = None
        self.incomplete_confirmed = None

    def invalidate(self):
        # 원본·분석·선택은 유지한다. 아직 종료되지 않은 계산은 Window가 태그로
        # 폐기하므로 여기서 Future나 프로세스를 직접 종료하지 않는다.
        self.plan = self.result = None
        self.result_token = None
        self._bound_presentation = None
        self.fallback_confirmed = self.incomplete_confirmed = None

    def changed(self):
        self.revision += 1
        self.invalidate()

    def discard_analysis(self, state, *, forget_individual=False):
        """분석·현재 선택·파생 출력을 폐기하되 검증 원본과 차단 상태는 보존한다.

        취소는 개별 선택 기억도 지운다. 분석 오류는 기존과 같이 그 기억을 남긴다.
        프로세스 취소는 controller/Window 책임이다. 입력 차단은 fail_analysis 등
        호출한 전이가 결정하며 이 공통 폐기 연산이 임의로 해제하지 않는다.
        """
        self.doc = None
        self.selected = []
        if forget_individual:
            self.individual_selection = None
        self.analysis_state = state
        self.changed()

    def prepare_reanalysis_after_toggle(self):
        """ON/OFF 변경 뒤 분석 재사용 여부와 선택 기억의 폐기를 함께 결정한다.

        set_enabled가 이미 revision을 올리고 출력을 무효화했다. 여기서는 다시
        changed를 부르지 않는다. OFF는 기존 분석/개별 선택 기억을 유지하며,
        ON인데 정상 분석을 재사용할 수 없을 때만 분석·선택 기억을 함께 지운다.
        controller의 제출 수락 여부와 프로세스 실행은 이 연산 밖에서 결정된다.
        """
        reusable = self.doc is not None and not upstream_issues(self.doc.analysis)
        if self.enabled and not reusable:
            self.doc = None
            self.selected = []
            self.individual_selection = None
        return reusable

    def analysis_requested(self):
        """새 입력/재시도/ON 재분석을 표시한다. 원본·세대·revision은 바꾸지 않는다."""
        if self.enabled and self.doc is None:
            self.analysis_state = 'running'

    def reject_analysis_request(self):
        """재시도/ON 전환 제출이 거부되면 입력을 잠그고 실패로 남긴다.

        begin_input 또는 set_enabled에서 이미 출력이 무효화된 경로다.
        기존 Document와 개별 선택 기억은 여기서 추가로 지우지 않는다.
        """
        self.input_blocked = True
        self.analysis_state = 'failed'

    def fail_analysis(self, *, has_snapshot):
        """실패한 분석은 버리고, 검증 원본이 없으면 현재 입력도 차단한다.

        원본 객체와 개별 선택 기억은 보존한다. 기존 입력 차단을 해제하지 않으며
        새 입력의 begin_input만 차단을 초기화한다. 출력 revision은 한 번 증가한다.
        """
        self.input_blocked = self.input_blocked or not has_snapshot
        self.discard_analysis('failed')

    def cancel_analysis(self):
        """UI 취소 의도에서 분석·개별 선택 기억·출력을 폐기하고 원본은 남긴다."""
        self.discard_analysis('cancelled', forget_individual=True)

    def finish_analysis_cancellation(self):
        """현재 취소 완료 알림을 반영한다. 이미 채택한 완료 분석은 덮지 않는다."""
        if self.analysis_state != 'complete':
            self.analysis_state = 'cancelled'

    def block_input(self):
        """입력의 복사 허가만 잠근다. 취소 거부 시 이미 폐기한 결과를 재변경하지 않는다."""
        self.input_blocked = True

    def block_cleanup(self):
        """작업 종료/파일 정리 실패는 ON/OFF 모두 차단하고 출력 revision을 바꾼다."""
        self.input_blocked = True
        self.changed()

    def reject_input_result(self, code):
        """표시/결합 검증 실패: 원본과 분석은 남기고 현재 출력만 무효화한다.

        오류 문자열 변환 전 차단, 변환 성공 후 무효화 순서를 보존한다.
        문자열 변환 자체가 실패해도 입력이 잠긴 상태로 남는다.
        """
        self.input_blocked = True
        error = str(code)
        self.invalidate()
        return error

    def validate_analysis_provenance(self, info, analysis):
        """worker 분석을 기존 검증 원본에 연결한다. Document 채택 검증과 시점이 다르다."""
        if (self.input is None or info != self.input.input_info()
                or info['image_id'] != analysis['document'].key):
            raise BoundaryError('INPUT_PROVENANCE_MISMATCH')

    def confirm_fallback(self, token):
        # Window가 모달 반환 후 현재성을 확인한 token만 넘긴다. 새 계획은 승인을 지운다.
        self.fallback_confirmed = token

    def confirm_incomplete(self, token):
        self.incomplete_confirmed = token

    def fail_presentation(self, code):
        self.presentation_error = code
        self._bound_presentation = None
        self.result = self.result_token = None

    def begin_input(self, *, preserve_input=False):
        # 재시도는 검증 원본을 보존하되 분석과 선택을 새 세대로 분리한다.
        self.generation += 1
        self.revision = 0
        if not preserve_input:
            self.input = None
            self.input_blocked = False
        self.doc = None
        self.selected = []
        self.individual_selection = None
        self.analysis_state = 'unrequested'
        self.presentation_error = None
        self.invalidate()
        return self.generation

    def accept_input(self, generation, proof):
        if generation != self.generation:
            return False
        proof.validate()
        if self.input is not None and (self.input.image_id != proof.image_id
                or self.input.rgb_sha256 != proof.rgb_sha256
                or self.input.file_sha256 != proof.file_sha256
                or (self.input.width, self.input.height) != (proof.width, proof.height)
                or self.input.input_info() != proof.input_info()):
            raise BoundaryError('INPUT_CHANGED')
        self.input = proof
        return True

    def accept_document(self, generation, doc):
        if generation != self.generation:
            return False
        doc.validate()
        if self.input is None:
            from windows.runtime.validated_input import ValidatedInput
            self.accept_input(generation, ValidatedInput.from_document(doc))
        self.input.validate()
        identity = doc.analysis['identity']
        if (self.input.image_id != doc.key or self.input.rgb_sha256 != rgb_hash(doc.rgb)
                or any(identity[name] != getattr(self.input, name)
                       for name in ('image_id', 'file_sha256', 'rgb_sha256', 'width', 'height'))):
            raise BoundaryError('INPUT_DOCUMENT_MISMATCH')
        self.doc = doc
        self.analysis_state = 'failed' if upstream_issues(doc.analysis) else 'complete'
        self._apply_selection()
        return True

    def _apply_selection(self):
        # 개별 승인 최초 진입은 전체 선택. 자동 모드 왕복 시에는 저장한 개별
        # 선택을 복원하며, 새 입력에서는 begin_input이 그 기억을 지운다.
        if self.doc is None:
            self.selected = []
            return
        all_ids = [c['id'] for c in self.doc.candidates]
        if self.mode == 'individual':
            if self.individual_selection is None:
                self.individual_selection = list(all_ids)
            self.selected = list(self.individual_selection)
        else:
            self.selected = all_ids

    def set_enabled(self, enabled):
        if type(enabled) is not bool:
            raise BoundaryError('MASKING_NOT_BOOL')
        if self.enabled == enabled:
            return False
        self.enabled = enabled
        self._apply_selection()
        self.changed()
        return True

    def set_mode(self, mode):
        if mode not in {'auto', 'individual'}:
            raise BoundaryError('MODE_INVALID')
        if not self.enabled or self.mode == mode:
            return False
        self.mode = mode
        self._apply_selection()
        self.changed()
        return True

    def select(self, ids):
        if not self.enabled or self.mode != 'individual' or self.doc is None:
            raise BoundaryError('INDIVIDUAL_SELECTION_REQUIRED')
        selection = api.make_selection(self.doc.analysis, self.doc.candidates, list(ids))
        if self.selected == selection['selected_ids']:
            return False
        self.selected = selection['selected_ids']
        self.individual_selection = list(self.selected)
        self.changed()
        return True

    def accept_plan(self, plan):
        if (not self.enabled or not self.doc or (plan.generation, plan.revision, plan.binding) !=
                (self.generation, self.revision, self.doc.binding)):
            return False
        validate_plan(self.doc, plan)
        if plan.selection['selected_ids'] != self.selected:
            return False
        if self.plan is not None and self.plan.token != plan.token:
            self.invalidate()
        self.plan = plan
        return True

    def has_applied_mask(self):
        s = self
        if not s.enabled or s.plan is None or not s.selected or not s.plan.union.any():
            return False
        if s.result is not None and s.result_token == s.output_token():
            return not np.array_equal(s.result, s.doc.rgb)
        return True

    def normal_zero_capture(self):
        """정상 완료한 직접 캡처의 후보 0개만 자동 원본 복사로 인정한다.

        단순한 빈 선택·빈 마스크·실패 결과는 허용 근거가 아니다. 이 판정 뒤에도
        Session.ready_to_publish가 문서/계획/최종 픽셀 무결성을 검사한다.
        """
        s, p = self, self.plan
        if (not s.enabled or s.mode != 'auto'
                or s.input is None or s.input.kind != 'capture' or s.doc is None or p is None
                or s.analysis_state != 'complete' or s.input_blocked or s.presentation_error
                or s.doc.candidates or s.selected or p.selection['selected_ids']
                or p.union.any() or p.masks or p.segments or p.fallback_segments
                or p.unresolved or p.overlaps or p.equivalence_unavailable):
            return False
        a, blobs = s.doc.analysis, s.doc.blobs
        statuses = a.get('statuses', {})
        ocr, refined, effective = blobs.get('ocr', {}), blobs.get('refined', {}), blobs.get('detail_geometry', {})
        units = ocr.get('units')
        normal_state = (statuses.get('state') == 'normal_no_text' and units == []
                        or statuses.get('state') == 'normal_zero_candidates'
                        and isinstance(units, list) and bool(units))
        return (not upstream_issues(a) and a.get('arm') == 'fresh_improved'
                and statuses.get('status') == 'ok' and statuses.get('stages', {}).get('detail') == 'ok'
                and statuses.get('coordinates') == {} and statuses.get('coordinate_state') == 'normal_zero_candidates'
                and normal_state and ocr.get('status') == 'ok'
                and blobs.get('detection', {}).get('configs', {}).get('FULL') == []
                and a.get('candidate_version') == api.digest([])
                and refined.get('state') == 'normal_zero_candidates' and refined.get('candidates') == []
                and refined.get('source_status') == 'ok' and refined.get('detail_status') == 'ok'
                # consumer가 재계산한 유효 상세좌표로 상태를 판단한다. 원시 detail은
                # 보정에 성공했을 수도 있지만 유효 결과 자체가 없는 것은 허용하지 않는다.
                and effective.get('status') == 'ok')

    def preparation_token(self):
        if (not self.enabled or self.plan is None
                or self.input_blocked or self.presentation_error):
            return None
        return self.plan.token

    def bind_presentation(self):
        # 계획 token과 폰트/라벨 설정을 함께 고정한다. 복사본을 반환해 호출자가
        # 출력 token의 근거가 되는 내부 설정을 바꾸지 못하게 한다.
        token = self.preparation_token()
        if token is None:
            raise BoundaryError('PREPARATION_NOT_CURRENT')
        if self._bound_presentation is None:
            self._bound_presentation = token, default_presentation(self.plan)
        return copy.deepcopy(self._bound_presentation[1])

    def original_token(self):
        if self.enabled or self.input is None or self.input_blocked:
            return None
        return api.digest(dict(kind='verified_original', generation=self.generation,
            revision=self.revision, input=self.input.input_info(), rgb=self.input.rgb_sha256,
            file=self.input.file_sha256, mode=self.mode))

    def output_token(self):
        if not self.enabled:
            return self.original_token()
        token = self.preparation_token()
        if self._bound_presentation is not None and token == self._bound_presentation[0]:
            return api.digest(dict(plan=token, style=DEFAULT_PRESENTATION,
                                   presentation=self._bound_presentation[1]))
        return None

    def current(self, token):
        return token is not None and token == self.output_token() and not self.input_blocked

    def ready_to_publish(self, token, rgb):
        """미리보기 채택과 클립보드 게시 전후에 쓰는 최종 경계 검사.

        분석 실패를 후보 0개로 허용하지 않는다. fallback/미해결 승인은 현재
        plan에만 유효하다. 후보 0개와 선택 0개의 자동 복사 정책은
        normal_zero_capture와 Window의 직접 캡처 의도가 별도로 판정한다. 이 함수는 클립보드를 바꾸지 않는다.
        """
        if not self.current(token):
            raise BoundaryError('STALE_RENDER')
        if self.input is None:
            raise BoundaryError('INPUT_UNVERIFIED')
        self.input.validate()
        if not self.enabled:
            if (not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8
                    or rgb.shape != (self.input.height, self.input.width, 3)
                    or not np.array_equal(rgb, self.input.rgb())):
                raise BoundaryError('ORIGINAL_PIXELS_INVALID')
            return
        if ((self.plan.generation, self.plan.revision, self.plan.binding) !=
                (self.generation, self.revision, self.doc.binding)
                or self.plan.selection['selected_ids'] != self.selected):
            raise BoundaryError('STALE_RENDER')
        if any(self.doc.analysis['identity'][name] != getattr(self.input, name)
               for name in ('image_id', 'file_sha256', 'rgb_sha256', 'width', 'height')):
            raise BoundaryError('INPUT_DOCUMENT_MISMATCH')
        if upstream_issues(self.doc.analysis):
            raise BoundaryError('UPSTREAM_BLOCKED')
        if self.plan.fallback_segments and self.fallback_confirmed != self.plan.token:
            raise BoundaryError('FALLBACK_CONFIRMATION_REQUIRED')
        if self.plan.unresolved and self.incomplete_confirmed != self.plan.token:
            raise BoundaryError('INCOMPLETE_CONFIRMATION_REQUIRED')
        validate_pixels(self.doc, self.plan, rgb, self._bound_presentation[1])

    def accept_result(self, token, rgb):
        self.ready_to_publish(token, rgb)
        self.result, self.result_token = rgb, token


def render_original(proof):
    proof.validate()
    rgb = proof.rgb().copy()
    rgb.setflags(write=False)
    return rgb
