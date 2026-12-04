"""Compare two check_refactor reports, retaining exact semantic values/pixels."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def normalized(value):
    # Each real request allocates UUIDs. Canonicalize only the run/image prefix
    # of OCR unit references, preserving the unit suffix and all text/spans.
    if isinstance(value, str):
        return re.sub(r'rapid-gui02-[0-9a-f]{32}:[0-9a-f]{32}:', 'synthetic-unit:', value)
    if isinstance(value, list):
        return [normalized(v) for v in value]
    if isinstance(value, dict):
        return {normalized(k): normalized(v) for k, v in value.items()}
    return value


def differences(a, b, path=''):
    if type(a) is not type(b):
        return [dict(path=path, baseline=a, current=b)]
    if isinstance(a, dict):
        found = []
        for key in sorted(a.keys() | b.keys()):
            if key not in a or key not in b:
                found.append(dict(path=path+'/'+key, baseline=a.get(key), current=b.get(key)))
            else:
                found.extend(differences(a[key], b[key], path+'/'+key))
        return found
    if isinstance(a, list):
        if len(a) != len(b):
            return [dict(path=path, baseline_length=len(a), current_length=len(b))]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in differences(x, y, path+'/'+str(i))]
    return [] if a == b else [dict(path=path, baseline=a, current=b)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--current', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    reports = [json.loads(p.read_text(encoding='utf-8')) for p in (args.baseline, args.current)]
    fields = ['status', 'harness_sha256', 'core_cases_harness_sha256', 'product_unchanged_during_run',
              'input_sha256', 'blank_input_sha256', 'blank_statuses', 'all_masked_rgb_sha256', 'mask_sha256',
              'selection_steps', 'copy', 'core_cases', 'gui_completion_cases', 'publications', 'checks',
              'shutdown', 'clipboard_after_window_close', 'image_view_checks']
    results = {}
    for field in fields:
        diff = differences(normalized(reports[0][field]), normalized(reports[1][field]))
        results[field] = dict(equal=not diff, differences=diff)
    for field in ['candidates', 'ocr_units', 'statuses']:
        diff = differences(normalized(reports[0]['analysis'][field]), normalized(reports[1]['analysis'][field]))
        results['analysis/'+field] = dict(equal=not diff, differences=diff)
    pixel_results = {}
    from PIL import Image
    import numpy as np
    for name in ['synthetic-blank.png', 'synthetic-name-email-phone.png', 'all-masked.png', 'selected-masked.png']:
        images = [np.asarray(Image.open(path.parent/name).convert('RGB')) for path in [args.baseline, args.current]]
        assert images[0].shape == images[1].shape
        count = int(np.any(images[0] != images[1], axis=2).sum())
        pixel_results[name] = dict(shape=list(images[0].shape), different_pixels=count,
                                  baseline_sha256=hashlib.sha256(images[0].tobytes()).hexdigest(),
                                  current_sha256=hashlib.sha256(images[1].tobytes()).hexdigest())
    passed = (all(r['status'] == 'pass' for r in reports) and all(v['equal'] for v in results.values())
              and all(v['different_pixels'] == 0 for v in pixel_results.values()))
    product = differences(reports[0]['product_hashes_before'], reports[1]['product_hashes_before'])
    result = dict(status='pass' if passed else 'fail', baseline=str(args.baseline.resolve()),
                  current=str(args.current.resolve()), comparison=results, pixels=pixel_results,
                  product_source_changes=product,
                  normalization='Only request/image UUID prefixes in OCR unit references; no rounding, text or geometry filtering.')
    with args.out.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(json.dumps(dict(status=result['status'], unequal_sections=[k for k, v in results.items() if not v['equal']],
                          pixels={k: v['different_pixels'] for k, v in pixel_results.items()})))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
