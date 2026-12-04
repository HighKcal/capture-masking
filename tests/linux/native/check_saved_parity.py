"""Compare recorded real-GUI results with the Windows/Noto synthetic baseline.

This does not run OCR again. Mask replay uses recorded Linux candidates and
the matching Windows detail context after normalizing per-run unit IDs.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'experiments/gui-selection-v0'))
import core


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def normalize(value, unit_ids, key=''):
    if isinstance(value, dict):
        return {k: normalize(v, unit_ids, k) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v, unit_ids, key) for v in value]
    if key in ('block_id', 'unit_id') and isinstance(value, str):
        suffix = value.rsplit(':', 1)[-1]
        if re.fullmatch(r'u\d+', suffix):
            return unit_ids[suffix]
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', type=Path, required=True)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--gui-results', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    blobs = read(args.baseline / 'blobs.json')
    baseline = blobs['refined']['candidates']
    unit_ids = {s['block_id'].rsplit(':', 1)[-1]: s['block_id']
                for c in baseline for s in c['segments']}
    actual = normalize(read(args.gui_results / 'candidates.json'), unit_ids)
    geometry_actual, geometry_baseline = copy.deepcopy(actual), copy.deepcopy(baseline)
    score_deltas = []
    for left, right in zip(geometry_actual, geometry_baseline):
        left_score = left['original_candidate'].pop('score', None)
        right_score = right['original_candidate'].pop('score', None)
        if left_score is not None or right_score is not None:
            assert left_score is not None and right_score is not None
            score_deltas.append(abs(left_score - right_score))
    assert geometry_actual == geometry_baseline, 'candidate text/geometry differs'
    assert max(score_deltas, default=0) < 1e-5, 'model score drift'
    with Image.open(args.image) as image:
        rgb = np.asarray(image.convert('RGB')).copy()
    doc = SimpleNamespace(rgb=rgb, blobs=blobs)
    masks = {}
    for candidate in actual:
        masks[candidate['id']] = core._build_candidate_mask(
            doc, candidate, (rgb.shape[1], rgb.shape[0]), rgb.shape[:2], True, True)[0]
    records = []
    for case in ('all', 'without_names'):
        selected = [c['id'] for c in actual if case == 'all' or c['type'] != 'NAME']
        union = np.zeros(rgb.shape[:2], dtype=bool)
        for cid in selected:
            union |= masks[cid]
        with np.load(args.baseline / (case + '-candidate-masks.npz')) as archive:
            assert set(archive.files) == set(masks)
            assert all(np.array_equal(archive[cid], masks[cid]) for cid in masks)
        with Image.open(args.baseline / (case + '-mask.png')) as image:
            assert np.array_equal(np.asarray(image) != 0, union)
        with Image.open(args.baseline / (case + '.png')) as image:
            expected = np.asarray(image.convert('RGB')).copy()
        for suffix in ('saved', 'pasted'):
            with Image.open(args.gui_results / (case + '-' + suffix + '.png')) as image:
                assert np.array_equal(np.asarray(image.convert('RGB')), expected)
        records.append(dict(case=case, candidate_masks_equal=True, union_equal=True,
                            union_pixels=int(union.sum()),
                            union_sha256=hashlib.sha256(union.tobytes()).hexdigest(),
                            saved_and_pasted_rgb_equal=True))
    result = dict(result='passed', method='recorded GUI candidates; replay, no new model run',
                  normalization='per-run block_id/unit_id prefix only; same unit suffix',
                  candidate_text_and_coordinates_equal=True,
                  max_model_score_delta=max(score_deltas, default=0), records=records)
    args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
