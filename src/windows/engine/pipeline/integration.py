"""Local image -> existing OCR/NER/FIELD/COORD; selection/render never infer.

No ground truth imports. Raw FULL candidate IDs and original segments are opaque.
Outputs are immutable, local experiment artifacts confined beneath this folder.
"""

from pathlib import Path as _Path
_APP_ROOT = _Path(__file__).resolve().parents[4]
import sys as _sys
_sys.path.insert(0, str(_APP_ROOT / 'src'))
import argparse
import copy
import hashlib
import importlib.metadata as md
import json
from pathlib import Path
import platform
import sys
import time
import uuid

import numpy as np
from PIL import Image
from windows.engine.pipeline.dependencies import (HERE, EXP, LINK, FIELD, COORD, support, link, field,
                          refine, detail_adapter, baseline_runner, source_hashes)

read, sha, digest = support.read, support.sha, support.digest
ANALYSIS_SCHEMA = 'ocr-integration-analysis-v1'
SELECTION_SCHEMA = 'ocr-integration-selection-v1'


def confined(path):
    path = Path(path).resolve()
    if path == HERE or not path.is_relative_to(HERE):
        raise ValueError('Output must be under ocr-integration-v0')
    return path


def write(path, value):
    path = confined(path)
    payload = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    payload.encode('utf-8')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as stream:
        stream.write(payload)


def new_directory(path):
    path = confined(path)
    path.mkdir(parents=True, exist_ok=False)
    return path


def local_input(path):
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.drive.startswith('\\\\'):
        raise ValueError('A local regular image file is required')
    return path


def decode_file(path):
    path = local_input(path)
    # Dimensions are metadata only; the existing decoder owns all pixel/EXIF rules.
    with Image.open(path) as im:
        width, height = im.size
    file_hash = sha(path)
    row = dict(image_id='local-' + file_hash[:20], image_path=str(path),
               width=width, height=height, sha256=file_hash, split='local',
               family_id='user-local-input', _path=path, _manifest=None)
    rgb, transforms = support.decode(row)
    return row, rgb, transforms


def verify_sealed_file(path):
    """Verify only the reused file against its existing prediction seal."""
    path = Path(path).resolve()
    for parent in path.parents:
        seal_path = parent / 'predictions-sealed.json'
        if seal_path.is_file():
            seal = read(seal_path)
            key = path.relative_to(parent).as_posix()
            if seal['files'].get(key) != sha(path):
                raise ValueError('Saved prediction hash mismatch: ' + str(path))
            return dict(path=str(path), sha256=sha(path), seal=str(seal_path),
                        seal_sha256=sha(seal_path))
        if parent == EXP:
            break
    raise ValueError('Saved input has no existing prediction seal: ' + str(path))


def reused_inputs(directory):
    directory = Path(directory).resolve()
    detection_path = directory / 'baseline/detection.json'
    if not detection_path.exists():
        detection_path = directory / 'detection.json'
    paths = [directory / name for name in ('source.json', 'ocr.json', 'transforms.json')]
    paths.append(detection_path)
    provenance = [verify_sealed_file(p) for p in paths]
    # Prior experiments froze the actual dependency code used by the caches.
    current = source_hashes()
    for root, name in ((LINK,'freeze.json'),(FIELD,'freeze.json'),(COORD,'METHOD_FREEZE.json')):
        frozen = read(root / name)['files']
        shared = set(current) & set(frozen)
        if not shared or any(current[p] != frozen[p] for p in shared):
            raise ValueError('Cached algorithm version differs from existing frozen sources')
        provenance.append(dict(version_record=str(root / name),sha256=sha(root / name),
                               matched_source_files=len(shared)))
    source, ocr, transforms, baseline = [read(p) for p in paths]
    path = local_input(source['input_path'])
    row = dict(ocr['input'], image_id=ocr['image_id'], _path=path,
               _manifest=source.get('input_manifest'))
    rgb, _ = support.decode(row)
    identity, case = link.bind_ocr(ocr, row, transforms, rgb, ocr['run_id'])
    if identity != source['identity']:
        raise ValueError('Saved source identity mismatch')
    verify_detection(case, baseline)
    return dict(row=row, rgb=rgb, transforms=transforms, ocr=ocr,
                identity=identity, case=case, baseline=baseline,
                reused_files=provenance, saved_directory=directory)


def verify_detection(case, detection):
    if detection['id'] != case['id'] or detection.get('input_case_sha256') != digest(case):
        raise ValueError('Detection belongs to another image/OCR case')


def verify_relation_binding(identity, relations):
    """관계 결과를 이번 원본 이미지와 OCR 실행에 묶는다.

    세 키의 순서·직접 접근을 유지한다. 다른 값은 ValueError, 누락은 KeyError로
    호출 경계에 전달하며, 저장본과 실시간 consumer가 각각 채택 전에 호출한다.
    """
    for key in ('image_id', 'ocr_run_id', 'ocr_sha256'):
        if relations[key] != identity[key]:
            raise ValueError('Relations belong to another image or OCR result')


def aggregate_status(ocr, baseline, improved, relations, detail, refined):
    stages = dict(OCR=ocr['status'], NER=baseline.get('raw_names_status', 'failure'),
                  detection=improved['status'], **improved['config_statuses'],
                  relations=relations['status'], detail=detail['status'])
    coordinates = {p['id']: p['status'] for p in refined['candidates']}
    stage_ok = all(v == 'ok' for v in stages.values())
    coordinate_ok = all(v == 'possible' for v in coordinates.values())
    candidates = improved['configs']['FULL']
    if stage_ok and coordinate_ok:
        status = 'ok'
    elif candidates or any(v == 'ok' for v in stages.values()):
        status = 'partial_failure'
    else:
        status = 'failure'
    state = ('incomplete' if status != 'ok' else 'normal_no_text' if not ocr['units']
             else 'normal_zero_candidates' if not candidates else 'candidates')
    return dict(status=status, state=state, stages=stages, coordinates=coordinates,
                coordinate_state=refined['state'],
                meaning='execution/correspondence only; detection completeness and glyph coverage unproven')


def finish_analysis(item, target, detail_path=None, extractor=None, relation_fn=None):
    """Single analysis boundary. FIELD always runs, including reuse regressions."""
    ocr, baseline, rgb = item['ocr'], item['baseline'], item['rgb']
    identity, case = item['identity'], item['case']
    verify_detection(case, baseline)
    improved, relations = field.supplement(ocr, baseline, rgb, relation_fn=relation_fn)
    reused_files = list(item.get('reused_files', []))
    saved_match = None
    saved = item.get('saved_directory')
    if saved and (saved / 'improved/detection.json').exists() and relation_fn is None:
        paths = [saved / 'improved/detection.json', saved / 'relations.json']
        reused_files.extend(verify_sealed_file(p) for p in paths)
        previous, prev_rel = [read(p) for p in paths]
        rel_payload = lambda r: {k: v for k, v in r.items() if k != 'seconds'}
        if improved != previous or rel_payload(relations) != rel_payload(prev_rel):
            raise ValueError('Current FIELD result differs from saved result')
        saved_match = True
    if detail_path is not None:
        reused_files.append(verify_sealed_file(detail_path))
        detail = read(detail_path)
        if detail.get('settings', {}).get('baseline_model_settings_digest') != digest(ocr['engine']):
            raise ValueError('Saved detail OCR settings differ')
        # Exact identity validated again by the existing refinement API below.
    else:
        try:
            extractor = extractor or detail_adapter.DetailExtractor(support.ASSETS)
            detail = extractor.extract(rgb, ocr, identity)
        except Exception as ex:
            detail = dict(schema_version='ocr-coordinate-details-v0', identity=identity,
                          status='failure', units=[], reasons=[type(ex).__name__],
                          integration_error=dict(type=type(ex).__name__, message=str(ex)))
    final = improved['configs']['FULL']
    refined = refine.refine_candidates(rgb, ocr, identity, final, detail)
    source = dict(input_path=str(item['row']['_path']), identity=identity,
                  input_manifest=item['row'].get('_manifest'))
    artifacts = dict(ocr=ocr, baseline=baseline, detection=improved, relations=relations,
                     detail=detail, refined=refined, source=source, case=case,
                     transforms=item['transforms'])
    for name, payload in artifacts.items():
        write(target / (name + '.json'), payload)
    statuses = aggregate_status(ocr, baseline, improved, relations, detail, refined)
    analysis = dict(schema=ANALYSIS_SCHEMA, analysis_version=1,
        analysis_id='analysis-' + uuid.uuid4().hex, identity=identity, source=source,
        candidate_version=digest(final), statuses=statuses,
        files={name + '.json': sha(target / (name + '.json')) for name in artifacts},
        dependencies=source_hashes(), integration_sources={p.name:sha(p) for p in HERE.glob('*.py')},
        execution=dict(OCR='reused' if saved else 'fresh', NER='reused' if saved else 'fresh',
            FIELD='fresh_api', detail='reused' if detail_path else 'fresh',
            field_saved_exact_match=saved_match, reused_files=reused_files,
            python=sys.version, executable=sys.executable, platform=platform.platform(),
            packages={p:md.version(p) for p in ('rapidocr','onnxruntime','Pillow','numpy')},
            timing=item.get('timing', {})))
    analysis['analysis_digest'] = digest(analysis)
    write(target / 'analysis.json', analysis)
    return analysis


def analyze(path, output):
    target = new_directory(output)
    stage = 'decode'
    try:
        started = time.perf_counter()
        row, rgb, transforms = decode_file(path)
        decode_seconds = time.perf_counter() - started
        with support.ocr_runner.python_network_guard():
            stage = 'OCR preparation'
            from windows.engine.ocr.rapid import Adapter
            started = time.perf_counter()
            adapter = Adapter(support.ASSETS)
            if adapter.metadata != read(LINK / 'results/evaluation/ocr-run.json')['metadata']:
                raise ValueError('OCR settings differ from pinned existing configuration')
            preparation_seconds = time.perf_counter() - started
            stage = 'OCR'
            started = time.perf_counter()
            try:
                raw = adapter.infer(rgb)
            except Exception as ex:
                raw = dict(status='failure', units=[], errors=[dict(stage='OCR',type=type(ex).__name__,message=str(ex))])
            inference_seconds = time.perf_counter() - started
            transforms += raw.get('transforms', [])
            ocr = support.finalize(raw, row, 'rapid-integ-' + uuid.uuid4().hex, adapter.metadata)
            identity, case = link.bind_ocr(ocr, row, transforms, rgb, ocr['run_id'])
            write(target / 'native.json', raw.get('native', {}))
            stage = 'NER'
            baseline = baseline_runner.ner([case], target)[case['id']]
            stage = 'FIELD/detail/refinement'
            return finish_analysis(dict(row=row, rgb=rgb, transforms=transforms, ocr=ocr,
                identity=identity, case=case, baseline=baseline,
                timing=dict(decode_seconds=decode_seconds, OCR_preparation_seconds=preparation_seconds,
                            OCR_inference_seconds=inference_seconds)), target)
    except Exception as ex:
        write(target / 'execution-error.json', dict(status='failure', state='incomplete',
              stage=stage, type=type(ex).__name__, message=str(ex), usable_analysis=False))
        raise


def reuse(directory, output, detail_path=None, extractor=None):
    target = new_directory(output)
    try:
        with support.ocr_runner.python_network_guard():
            return finish_analysis(reused_inputs(directory), target, detail_path, extractor)
    except Exception as ex:
        write(target / 'execution-error.json', dict(status='failure', state='incomplete',
              stage='reuse/FIELD/detail/refinement',type=type(ex).__name__,message=str(ex),usable_analysis=False))
        raise


def load_analysis(directory):
    directory = Path(directory).resolve()
    analysis = read(directory / 'analysis.json')
    if analysis['schema'] != ANALYSIS_SCHEMA or analysis['analysis_version'] != 1:
        raise ValueError('Unsupported analysis version')
    payload = {k:v for k,v in analysis.items() if k != 'analysis_digest'}
    if digest(payload) != analysis['analysis_digest']:
        raise ValueError('Analysis manifest changed')
    required = {n + '.json' for n in ('ocr','baseline','detection','relations','detail','refined','source','case','transforms')}
    if set(analysis['files']) != required:
        raise ValueError('Incomplete analysis manifest')
    for name, expected in analysis['files'].items():
        path = (directory / name).resolve()
        if not path.is_relative_to(directory) or sha(path) != expected:
            raise ValueError('Analysis artifact changed: ' + name)
    if analysis['dependencies'] != source_hashes():
        raise ValueError('Existing algorithm sources changed since analysis')
    blobs = {Path(n).stem:read(directory / n) for n in analysis['files']}
    ocr, source = blobs['ocr'], blobs['source']
    row = dict(ocr['input'], image_id=ocr['image_id'],
               _path=local_input(source['input_path']), _manifest=source.get('input_manifest'))
    rgb, _ = support.decode(row)
    identity, case = link.bind_ocr(ocr, row, blobs['transforms'], rgb, ocr['run_id'])
    if identity != analysis['identity'] or source != analysis['source'] or case != blobs['case']:
        raise ValueError('Analysis/image identity mismatch')
    verify_detection(case, blobs['baseline'])
    verify_detection(case, blobs['detection'])
    final = blobs['detection']['configs']['FULL']
    refined = blobs['refined']
    if (digest(final) != analysis['candidate_version'] or refined['identity'] != identity or
        [p['original_candidate'] for p in refined['candidates']] != final):
        raise ValueError('Final candidate version/refinement mismatch')
    refine.validate_binding(rgb, ocr, identity, blobs['detail'])
    if analysis['statuses'] != aggregate_status(ocr,blobs['baseline'],blobs['detection'],blobs['relations'],blobs['detail'],refined):
        raise ValueError('Analysis states differ from preserved upstream states')
    return analysis, blobs, rgb


def make_selection(analysis, candidates, selected_ids):
    ids = [p['id'] for p in candidates]
    if any(not isinstance(i,str) for i in selected_ids) or len(set(selected_ids)) != len(selected_ids):
        raise ValueError('Duplicate/invalid selection ID')
    if set(selected_ids) - set(ids):
        raise ValueError('Unknown or replaced candidate ID')
    selection = dict(schema=SELECTION_SCHEMA, analysis_id=analysis['analysis_id'],
        analysis_digest=analysis['analysis_digest'], candidate_version=analysis['candidate_version'],
        identity_digest=digest(analysis['identity']), selected_ids=[i for i in ids if i in selected_ids])
    selection['selection_id'] = digest(selection)
    return selection


def validate_selection(analysis, candidates, selection):
    expected = make_selection(analysis, candidates, selection['selected_ids'])
    if selection != expected:
        raise ValueError('Selection belongs to another analysis/image/candidate version or was edited without regeneration')


def select(directory, output, ids=None, all_candidates=False):
    analysis, blobs, _ = load_analysis(directory)
    candidates = blobs['refined']['candidates']
    selected = [p['id'] for p in candidates] if all_candidates else (ids or [])
    selection = make_selection(analysis,candidates,selected)
    write(output, selection)
    return selection


def render(directory, selection_path, output, method, fallback):
    if method not in ('coarse','detail_padded') or type(fallback) is not bool or (method == 'coarse' and fallback):
        raise ValueError('Explicit comparison method/fallback combination required')
    analysis, blobs, rgb = load_analysis(directory)
    candidates = blobs['refined']['candidates']
    selection = read(selection_path)
    validate_selection(analysis, candidates, selection)
    selected = set(selection['selected_ids'])
    union = np.zeros(rgb.size[::-1],bool)
    masks, substitutions, selected_status = {}, [], {}
    for p in candidates:
        mask, subs = refine.candidate_mask(p,rgb.size,method,fallback=fallback)
        masks[p['id']] = mask
        if p['id'] not in selected:
            continue
        union |= mask
        selected_status[p['id']] = p['status']
        for sub in subs:
            segment = p['segment_results'][sub['segment_index']]
            substitutions.append(dict(sub,candidate_id=p['id'],segment=segment['segment'],
                polygons=segment['coarse_polygons'],
                region_pixels=int(support.raster(segment['coarse_polygons'],rgb.size).sum())))
    overlap = [dict(candidate_id=p['id'], overlap_pixels=int((masks[p['id']] & union).sum()),
                    meaning='overlap with unselected candidate mask; not measured glyph coverage')
               for p in candidates if p['id'] not in selected and (masks[p['id']] & union).any()]
    target = new_directory(output)
    verification = link.save_masked(rgb,union,target)
    settings = dict(method=method,fallback=fallback,opaque_RGB=[0,0,0],
                    comparison_only=True,padding_pixels=2 if method=='detail_padded' else 0)
    rec = dict(schema='ocr-integration-render-v1',analysis_id=analysis['analysis_id'],
        analysis_digest=analysis['analysis_digest'],candidate_version=analysis['candidate_version'],
        identity=analysis['identity'],selection=selection,selected_ids=selection['selected_ids'],
        method=method,fallback=fallback,settings=settings,
        render_id=digest(dict(selection_id=selection['selection_id'],settings=settings)),
        analysis_statuses=analysis['statuses'],selected_coordinate_statuses=selected_status,
        selection_state=('user_selected_none' if candidates and not selected else
                         'incomplete_no_candidates' if not candidates and analysis['statuses']['status']!='ok' else
                         'no_candidates' if not candidates else 'selected_candidates'),
        fallback_segments=substitutions,unselected_mask_overlap=overlap,
        pixel_verification=verification,mask_pixels=int(union.sum()),
        inference_performed=False,files={n:sha(target/n) for n in ('mask.png','masked.png')})
    write(target/'render.json',rec)
    return rec


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command',required=True)
    a = commands.add_parser('analyze');a.add_argument('--image',required=True);a.add_argument('--output',required=True)
    a = commands.add_parser('reuse');a.add_argument('--from',dest='directory',required=True);a.add_argument('--detail');a.add_argument('--output',required=True)
    a = commands.add_parser('list');a.add_argument('--analysis',required=True)
    a = commands.add_parser('select');a.add_argument('--analysis',required=True);a.add_argument('--output',required=True)
    group = a.add_mutually_exclusive_group(required=True)
    group.add_argument('--all',action='store_true');group.add_argument('--none',action='store_true');group.add_argument('--ids',nargs='+')
    a = commands.add_parser('render');a.add_argument('--analysis',required=True);a.add_argument('--selection',required=True);a.add_argument('--output',required=True)
    a.add_argument('--method',required=True,choices=['coarse','detail_padded']);a.add_argument('--fallback',required=True,choices=['yes','no'])
    args = parser.parse_args()
    if args.command == 'analyze':
        result=analyze(args.image,args.output)
    elif args.command == 'reuse':
        result=reuse(args.directory,args.output,args.detail)
    elif args.command == 'list':
        analysis,blobs,_=load_analysis(args.analysis)
        print(json.dumps(dict(analysis_id=analysis['analysis_id'],candidate_version=analysis['candidate_version'],statuses=analysis['statuses'],
            candidates=[{k:p[k] for k in ('id','type','segments','status')} for p in blobs['refined']['candidates']]),ensure_ascii=False,indent=2))
        return
    elif args.command == 'select':
        result=select(args.analysis,args.output,args.ids,args.all)
    else:
        result=render(args.analysis,args.selection,args.output,args.method,args.fallback=='yes')
    # Candidate text appears only in the explicitly requested list command/local JSON.
    print(json.dumps({k:result[k] for k in ('analysis_id','statuses','analysis_statuses','selection_state',
        'selection_id','render_id','mask_pixels') if k in result},ensure_ascii=False))


if __name__ == '__main__':
    main()
