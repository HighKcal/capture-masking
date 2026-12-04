"""같은 합성 입력을 제품 소스별로 실행하는 순수 처리 계약 회귀.

--app-root는 검사할 제품 코드, --output은 새 JSON 경로다. 선택적으로 기존
check_refactor의 --observed-result와 --observed-image를 주면 그때 실제 추론한
후보 좌표에 현재 mask_method를 적용한다. 이것은 새 OCR/NER 추론 검사가 아니다.
서로 다른 제품은 모듈 캐시 혼합을 피하도록 별도 프로세스에서 실행한다.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import platform
import sys

import numpy as np
from PIL import Image


def digest(value):
    if isinstance(value, np.ndarray):
        return hashlib.sha256(value.tobytes()).hexdigest()
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def stable(value):
    if isinstance(value, dict):
        return {key: stable(item) for key, item in value.items()
                if key != 'timing' and not key.endswith(('_seconds', '_ms'))}
    if isinstance(value, (list, tuple)):
        return [stable(item) for item in value]
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--observed-result', type=Path)
    parser.add_argument('--observed-image', type=Path)
    args = parser.parse_args()
    root = args.app_root.resolve(strict=True)
    if args.output.exists():
        raise ValueError('Choose a new output path')
    if bool(args.observed_result) != bool(args.observed_image):
        raise ValueError('Provide both observed inputs')
    experiments = root / 'experiments'
    sys.path.insert(0, str(experiments / 'gui-selection-v0'))
    sys.path.insert(0, str(experiments / 'ocr-integration-v0'))
    import dependencies as dep
    import common
    import detectors
    pipeline = dep.load('processing_pipeline', experiments / 'text-detection-ab-v0/pipeline.py')
    recall = dep.load('processing_recall', experiments / 'pii-recall-v0/improvement.py')
    spaced = dep.load('processing_spaced', experiments / 'spaced-email-v0/email_rule.py')
    mask = dep.load('processing_mask', experiments / 'ocr-coordinate-refinement-v1/mask_method.py')
    refine = dep.refine
    records = []

    def record(name, operation, error=None):
        try:
            value = operation()
        except Exception as exc:
            if error is None:
                raise
            observed = dict(type=type(exc).__name__, message=str(exc))
            assert observed == dict(type=error[0], message=error[1]), (name, observed)
            records.append(dict(name=name, error=observed))
            return None
        if error is not None:
            raise AssertionError(name + ': expected failure')
        records.append(dict(name=name, value=stable(value)))
        return value

    # 기존 check_refactor 합성 문구를 동일한 코드 포인트 계약 입력으로 사용한다.
    texts = ['이름: 김민준', '이메일: sample.notice@example.net', '전화번호: 010-0000-1234']
    size = (640, 160)
    pixels = np.arange(size[0] * size[1] * 3, dtype=np.uint8).reshape(size[1], size[0], 3)
    rgb = Image.fromarray(pixels)

    def quad(left, top, right, bottom):
        return [[left, top], [right, top], [right, bottom], [left, bottom]]

    units = [dict(text=text, unit_type='fragment', location_status='valid',
                  polygons=[quad(5, 5 + i * 45, 5 + len(text) * 12, 30 + i * 45)],
                  confidence=0.99, geometry_source='synthetic boundary fixture')
             for i, text in enumerate(texts)]
    row = dict(image_id='synthetic-processing', image_path='synthetic-name-email-phone.png',
               width=size[0], height=size[1], sha256='f' * 64, split='local',
               family_id='existing-synthetic-text', _manifest=None)
    raw = dict(status='ok', units=units, errors=[])
    original_raw = copy.deepcopy(raw)
    ocr = record('finalize valid and input ownership',
                 lambda: common.finalize(raw, row, 'processing-run', {}))
    assert raw == original_raw
    transforms = [dict(stage='common_decode', rgb_sha256=digest(pixels))]
    identity, case = dep.link.bind_ocr(ocr, row, transforms, rgb, 'processing-run')
    candidates = []
    for index, (kind, text) in enumerate(zip(('NAME', 'EMAIL', 'PHONE'),
                                           ('김민준', 'sample.notice@example.net', '010-0000-1234'))):
        unit = ocr['units'][index]
        start = unit['text'].index(text)
        candidates.append(dict(id='p' + str(index + 1), type=kind, sources=['synthetic'],
                               segments=[detectors.segment(unit['id'], unit['text'], start, start + len(text))]))
    details = dict(status='ok', identity=identity, units=[])
    for index, unit in enumerate(ocr['units']):
        tokens = [dict(text=char, polygon=quad(5 + j * 12, 5 + index * 45,
                                             15 + j * 12, 30 + index * 45), score=.98,
                       score_status='synthetic') for j, char in enumerate(unit['text']) if not char.isspace()]
        details['units'].append(dict(unit_id=unit['id'], text=unit['text'], polygons=unit['polygons'],
                                     status='ok', reasons=[], tokens=tokens))

    for name, patch in [
        ('invalid quad preserves occurrence', lambda value: value['units'][0].update(polygons=[quad(-1, 0, 2, 4)])),
        ('empty valid quad becomes unavailable', lambda value: value['units'][0].update(polygons=[])),
        ('upstream OCR failure stays failure', lambda value: value.update(status='failure', units=[])),
        ('upstream OCR indeterminate stays indeterminate', lambda value: value.update(status='indeterminate', units=[])),
        ('normal OCR zero remains ok', lambda value: value.update(units=[])),
    ]:
        value = copy.deepcopy(raw)
        patch(value)
        before = copy.deepcopy(value)
        record(name, lambda: common.finalize(value, row, 'processing-run', {}))
        assert value == before
    for name, patch, message in [
        ('unit structure before polygon', lambda v: v['units'][0].update(text=None, polygons=None), 'malformed occurrence text/type'),
        ('location before polygons', lambda v: v['units'][0].update(location_status='bad', polygons=None), 'invalid location_status'),
        ('unverified geometry rejected', lambda v: v['units'][0].update(location_status='uncertain'), 'unverified geometry must be retained in native output only'),
        ('geometry then confidence failure', lambda v: v['units'][0].update(polygons=[], confidence=float('nan')), 'invalid native confidence'),
        ('details structure rejected', lambda v: v.update(details={}), 'details must be a list'),
    ]:
        value = copy.deepcopy(raw)
        patch(value)
        record(name, lambda: common.finalize(value, row, 'processing-run', {}), ('ValueError', message))
    child = dict(copy.deepcopy(raw['units'][0]), parent_index=0, span=[4, 7], text='김민준')
    record('child exact original span', lambda: common.finalize(dict(raw, details=[child]), row, 'processing-run', {}))
    child['span'] = [3, 7]
    record('child span mismatch', lambda: common.finalize(dict(raw, details=[child]), row, 'processing-run', {}),
           ('ValueError', 'child span is not an exact code-point slice'))

    def refinement(name, edit=lambda o, d, c: None, expected_reason=None, error=None):
        source, detail, choices = copy.deepcopy((ocr, details, candidates))
        edit(source, detail, choices)
        bound = dict(identity, ocr_sha256=dep.support.digest(source))
        detail['identity'] = bound
        before = digest((source, detail, choices))
        result = record(name, lambda: refine.refine_candidates(rgb, source, bound, choices, detail), error)
        assert before == digest((source, detail, choices))
        if expected_reason:
            assert result['candidates'][0]['segment_results'][0]['reason'] == expected_reason
        return result

    refined = refinement('exact NAME EMAIL PHONE token correspondence')
    edits = [
        ('missing detail', lambda o, d, c: d.update(units=[]), 'missing_detail_unit'),
        ('failed detail precedes parent mismatch', lambda o, d, c: (d.update(status='failure'), d['units'][0].update(text='wrong')), 'detail_extraction_failure'),
        ('parent mismatch precedes unit status', lambda o, d, c: d['units'][0].update(text='wrong', status='unavailable'), 'detail_parent_mismatch'),
        ('uncertain detail stays uncertain', lambda o, d, c: d['units'][0].update(status='uncertain'), 'detail_unit_uncertain'),
        ('token mismatch unavailable', lambda o, d, c: d['units'][0]['tokens'][0].update(text='wrong'), 'token_sequence_mismatch'),
        ('partial diagnostic mapping kept on invalid polygon', lambda o, d, c: d['units'][0]['tokens'][-1].update(polygon=[]), 'invalid_or_missing_token_polygon'),
        ('empty candidates normal', lambda o, d, c: c.clear(), None),
        ('empty candidates after failure incomplete', lambda o, d, c: (c.clear(), d.update(status='failure')), None),
    ]
    for name, edit, reason in edits:
        result = refinement(name, edit, reason)
        if name.startswith('partial diagnostic'):
            segment = result['candidates'][0]['segment_results'][0]
            assert len(segment['token_mapping']) == 2 and segment['detail_polygons'] == []
        if name == 'empty candidates normal':
            assert result['state'] == 'normal_zero_candidates'
        if name == 'empty candidates after failure incomplete':
            assert result['state'] == 'incomplete'
    for name, edit, message in [
        ('duplicate candidate', lambda o, d, c: c.append(copy.deepcopy(c[0])), 'Invalid candidate identity/type/segments'),
        ('wrong candidate text', lambda o, d, c: c[0]['segments'][0].update(text='wrong'), 'Segment must be an exact original code-point slice'),
        ('duplicate detail unit', lambda o, d, c: d['units'].append(copy.deepcopy(d['units'][0])), 'Unknown or duplicate detail unit ID'),
        ('coarse geometry before detail failure', lambda o, d, c: (o['units'][0].update(polygons=[quad(-1, 0, 2, 4)]), d.update(status='failure')), 'Invalid source polygon'),
    ]:
        refinement(name, edit, error=('ValueError', message))
    wrong = dict(identity, rgb_sha256='0' * 64)
    record('foreign RGB rejected before candidates', lambda: refine.refine_candidates(rgb, ocr, wrong, [], details),
           ('ValueError', 'Image/run/RGB/OCR/detail identity mismatch'))
    for text, tokens in [('김 민준', ['김', '민준']), ('김김', ['김', '김']),
                         ('  ', [' ']), ('김민준', ['김', 'wrong']), ('김', [''])]:
        record('align ' + repr((text, tokens)), lambda: refine.align_tokens(text, tokens))
    def crossing(o, d, c):
        unit = d['units'][0]
        unit['tokens'][-2:] = [dict(unit['tokens'][-2], text='민준')]
        segment = c[0]['segments'][0]
        segment.update(end=segment['end'] - 1, text='김민')
    result = refinement('indivisible token crossing', crossing, 'indivisible_token_crosses_candidate_boundary')
    assert len(result['candidates'][0]['segment_results'][0]['token_mapping']) == 1

    def masks(name, candidate, source_rgb=pixels):
        before = digest(candidate)
        dimensions = (source_rgb.shape[1], source_rgb.shape[0])
        for method in mask.METHODS:
            for fallback in (False, True):
                geometry = mask.geometry(candidate, dimensions, method, fallback)
                area, substitutions = mask.candidate_mask(candidate, dimensions, method, fallback)
                changed = source_rgb.copy()
                changed[area] = 0
                assert np.array_equal(changed[~area], source_rgb[~area])
                record(name + ':' + method + ':' + str(fallback),
                       lambda: dict(candidate=candidate, geometry=geometry, substitutions=substitutions,
                                    mask_sha256=digest(area), pixels=int(area.sum()), output_rgb_sha256=digest(changed)))
        assert before == digest(candidate)
    for candidate in refined['candidates']:
        masks('synthetic exact ' + candidate['type'], candidate)
    for state in ('uncertain', 'unavailable'):
        candidate = copy.deepcopy(refined['candidates'][0])
        candidate['segment_results'][0].update(status=state, detail_polygons=[], reason='synthetic ' + state)
        masks('fallback ' + state, candidate)
    candidate = copy.deepcopy(refined['candidates'][0])
    segment = candidate['segment_results'][0]
    segment['detail_polygons'] = [segment['detail_polygons'][0]] * 3
    masks('coincident token centers', candidate)
    candidate['segment_results'][0]['detail_polygons'] = []
    record('invalid possible geometry', lambda: mask.geometry(candidate, size),
           ('ValueError', 'Possible segment must contain valid original-coordinate token quads'))
    record('method before dimensions', lambda: mask.geometry(candidate, (0, 0), 'bad'),
           ('ValueError', 'Unsupported COORD02 method'))

    class ModelDouble:
        def __init__(self, fail=False):
            self.fail = fail
        def sync(self):
            pass
        def infer(self, blocks):
            if self.fail:
                raise ValueError('synthetic model failure')
            return dict(raw_names=[copy.deepcopy(candidates[0])], errors=[],
                        block_statuses={b['id']: 'ok' for b in blocks}, status='ok', timing={})
    record('RAW N1 C1 FULL normal', lambda: pipeline.single_path(ModelDouble(), case))
    failure = record('model failure keeps independent contacts and partial state',
                     lambda: pipeline.single_path(ModelDouble(True), case))
    assert failure['status'] == 'partial_failure' and failure['config_statuses']['N1'] == 'failure'
    assert failure['config_statuses']['C1'] == 'ok' and failure['configs']['FULL']
    raw_mail = '이메일sample.notice  +tag@example.net'
    mapping = [('mail', index) for index in range(len(raw_mail))]
    normalized, mapped, edits = record('recall normalization source mapping',
                                      lambda: recall.normalize_view(raw_mail, mapping))
    start, end = normalized.index('sample'), len(normalized)
    record('recall mapping returns original split spans', lambda: recall.mapped_segments(mapped, start, end, {'mail': raw_mail}))
    virtual_mail = '이메일sample.notice@example.net'
    virtual_view, virtual_mapping, _ = record('recall explicit virtual label separator', lambda: recall.normalize_view(
        virtual_mail, [('mail', index) for index in range(len(virtual_mail))]))
    record('recall virtual separator rejected', lambda: recall.mapped_segments(virtual_mapping, 0, len(virtual_view), {'mail': virtual_mail}),
           ('ValueError', 'Candidate contains virtual character'))
    joined_units = [dict(id='a', text='sample.notice @'), dict(id='b', text='example . net')]
    text, mapping, _ = spaced._joined(joined_units)
    record('spaced mapping skips fragment separator', lambda: spaced._segments(mapping, 0, len(mapping), {u['id']: u for u in joined_units}))
    record('spaced normalized decision value', lambda: spaced.normalize(text))

    observed = None
    if args.observed_result:
        evidence = json.loads(args.observed_result.read_text(encoding='utf-8'))
        with Image.open(args.observed_image) as image:
            original = np.array(image.convert('RGB'))
        observed = dict(result=str(args.observed_result.resolve()),
                        result_sha256=hashlib.sha256(args.observed_result.read_bytes()).hexdigest(),
                        image=str(args.observed_image.resolve()),
                        image_sha256=hashlib.sha256(args.observed_image.read_bytes()).hexdigest())
        for candidate in evidence['analysis']['candidates']:
            masks('saved actual worker geometry ' + candidate['type'], candidate, original)

    loaded = {}
    for name, module in sorted(sys.modules.copy().items()):
        location = getattr(module, '__file__', None)
        if location:
            path = Path(location).resolve()
            if path.is_relative_to(experiments) and path.suffix == '.py':
                loaded[name] = dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    assert loaded and all(Path(item['path']).is_relative_to(root) for item in loaded.values())
    output = dict(schema='refactor-processing-cases-v1', status='passed', app_root=str(root),
                  python=sys.version, executable=sys.executable, platform=platform.platform(),
                  harness_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  loaded_modules=loaded, observed_inputs=observed, cases=records, semantic_sha256=digest(records),
                  verification_level='pure processing and saved actual geometry replay; no live inference/GUI/clipboard')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(output, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps(dict(status=output['status'], cases=len(records), semantic_sha256=output['semantic_sha256'])))


if __name__ == '__main__':
    main()
