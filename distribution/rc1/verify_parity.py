"""Run synthetic PNGs through the real controller/Jobs with no desktop or clipboard."""
import argparse
import hashlib
import json
from pathlib import Path
import queue
import sys
import tempfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(args):
    sys.path.insert(0, str(args.gui.resolve()))
    from PIL import Image
    import core
    from fresh_controller import FreshController
    from fresh_storage import Storage

    cases = {}
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        scene = args.reference / 'experiments/ocr-fixtures-v1/sealed/eval/images/q020.png'
        if digest(scene.read_bytes()) != '19c3e562473ff80c4dfbd447975866784041be103ebbf706d272cb8cc465f29d':
            raise ValueError('q020 reference changed')
        with Image.open(scene) as source:
            for name, box in [('A', (35, 296, 619, 457)), ('B', (37, 462, 381, 530))]:
                source.crop(box).save(directory / (name + '.png'))
        paths = [directory / 'A.png', directory / 'B.png',
                 args.reference / 'research/capture-ux-audit/live-preview-notice/input-name-email.png']
        events = queue.Queue()
        controller = FreshController(lambda *event: events.put(event), analysis_mode=args.mode,
                                     storage_factory=lambda: Storage(directory / 'sessions'))
        try:
            for generation, path in enumerate(paths, 1):
                controller.submit(path.resolve(), generation)
                while True:
                    kind, current, payload = events.get(timeout=120)
                    if current != generation:
                        continue
                    if kind == 'fresh_error':
                        raise RuntimeError(f'{path.stem}: {payload}')
                    if kind == 'fresh_ready':
                        break
                doc = payload['document']
                candidates = doc.candidates
                expected = {'A': ['ACCOUNT_ID', 'PHONE'], 'B': [], 'input-name-email': ['EMAIL', 'NAME']}
                if sorted(c['type'] for c in candidates) != expected[path.stem]:
                    raise ValueError(f'Unexpected candidates: {path.stem}')
                selected = [c['id'] for c in candidates if c['type'] != 'EMAIL']
                plan = core.build_plan(doc, selected, generation, 1)
                # Block IDs contain per-request identities. Keep source segments in
                # their original order and bind original positions, type and pixels.
                cases[path.stem] = {
                    'input_rgb': core.rgb_hash(doc.rgb),
                    'candidates': [dict(type=c['type'], id=c['id'],
                        spans=[[s['start'], s['end'], s['text']] for s in c['segments']],
                        mask_sha256=core.rgb_hash(plan.masks[c['id']])) for c in candidates],
                    'selected': selected, 'union': core.rgb_hash(plan.union),
                    'output': core.rgb_hash(core.render(doc, plan)),
                }
                execution = doc.analysis['execution']
                ner = execution['ner_run']
                environment = dict(gui=sys.executable, ocr=execution['ocr_executable'], ner=ner['executable'],
                                   packages=ner['packages'], ocr_packages=execution['ocr_packages'],
                                   model=ner['metadata']['revision'], weights=ner['metadata']['weights_sha256'],
                                   ocr_models=doc.blobs['ocr']['engine']['models'])
                print(path.stem, cases[path.stem]['output'], flush=True)
        finally:
            controller.shutdown()
            if not controller.finished.wait(35) or controller.cleanup_error:
                raise RuntimeError('Controller shutdown failed')
    return dict(cases=cases, environment=environment)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--gui', type=Path, required=True)
    parser.add_argument('--reference', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--compare', type=Path)
    parser.add_argument('--mode', choices=('resident-ner', 'isolated'), default='resident-ner')
    args = parser.parse_args()
    result = run(args)
    if args.compare:
        result['baseline_equal'] = result['cases'] == json.loads(args.compare.read_text(encoding='utf-8'))['cases']
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open('x', encoding='utf-8') as target:
        json.dump(result, target, ensure_ascii=False, indent=2)
    if result.get('baseline_equal') is False:
        raise SystemExit('Candidate, mask or output differs')
