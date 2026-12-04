"""Model-free adaptive-label placement tests; no private inputs."""
from pathlib import Path
import sys
import unittest
import importlib.util
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'gui-selection-v0'))
import numpy as np
import type_labels as labels


def rect(shape, x, y, width, height):
    result = np.zeros(shape, bool)
    result[y:y + height, x:x + width] = True
    result.setflags(write=False)
    return result


class RendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.settings = labels.settings('type_label')
        source = Path(__file__).resolve().parent / 'baseline' / 'type_labels.py'
        spec = importlib.util.spec_from_file_location('label02_reference_for_test', source)
        cls.old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.old)

    def layout(self, masks, kinds):
        return labels.layout(masks, kinds, self.settings)

    def assert_patches_safe(self, masks, kinds, patches):
        occupied = np.zeros(next(iter(masks.values())).shape, bool)
        for p in patches:
            bitmap = p['bitmap']
            x, y = p['x'], p['y']
            h, w = bitmap.shape
            self.assertEqual(bitmap.dtype, np.uint8)
            self.assertFalse(bitmap.flags.writeable)
            self.assertTrue(bitmap.any())
            self.assertTrue(masks[p['candidate_id']][y:y + h, x:x + w].all())
            self.assertFalse(occupied[y:y + h, x:x + w].any())
            occupied[y:y + h, x:x + w] = True
            self.assertFalse(bitmap[:2].any())
            self.assertFalse(bitmap[-2:].any())
            self.assertFalse(bitmap[:, :2].any())
            self.assertFalse(bitmap[:, -2:].any())
            for cid, kind in kinds.items():
                if kind != p['type']:
                    self.assertFalse(masks[cid][y:y + h, x:x + w].any())

    def test_all_four_fixed_labels(self):
        kinds = {f'c{i}': kind for i, kind in enumerate(labels.LABELS)}
        masks = {cid: rect((220, 340), 10, i * 50, 320, 40)
                 for i, cid in enumerate(kinds)}
        before = {cid: m.copy() for cid, m in masks.items()}
        patches, notes = self.layout(masks, kinds)
        self.assertEqual(len(patches), 4)
        self.assertEqual({p['type'] for p in patches}, set(labels.LABELS))
        self.assertEqual([n['reason'] for n in notes], ['drawn'] * 4)
        self.assertEqual(len({p['bitmap'].tobytes() for p in patches}), 4)
        self.assert_patches_safe(masks, kinds, patches)
        for cid in masks:
            np.testing.assert_array_equal(masks[cid], before[cid])

    def test_small_width_and_height_remain_black(self):
        for width, height in [(4, 100), (180, 8), (1, 1)]:
            with self.subTest(width=width, height=height):
                patches, notes = self.layout({'c': rect((120, 200), 0, 0, width, height)}, {'c': 'PHONE'})
                self.assertEqual(patches, [])
                self.assertEqual(notes[0]['reason'], 'insufficient_safe_space')

    def test_image_edge_complete_bitmap(self):
        for x, y in [(0, 0), (160, 80)]:
            masks = {'c': rect((120, 320), x, y, 160, 40)}
            patches, _ = self.layout(masks, {'c': 'PHONE'})
            self.assertEqual(len(patches), 1)
            self.assert_patches_safe(masks, {'c': 'PHONE'}, patches)

    def test_hole_cannot_be_filled_by_rectangle(self):
        mask = np.ones((22, 80), bool)
        mask[:, 40] = False
        patches, notes = self.layout({'c': mask}, {'c': 'PHONE'})
        self.assertFalse(patches)
        self.assertEqual(notes[0]['reason'], 'insufficient_safe_space')

    def test_rotated_diamond_and_irregular_mask(self):
        y, x = np.indices((200, 240))
        mask = abs(y - 100) + abs(x - 120) < 90
        mask[100:110, 100:140] = False
        masks, kinds = {'c': mask}, {'c': 'PHONE'}
        patches, _ = self.layout(masks, kinds)
        self.assertEqual(len(patches), 1)
        self.assert_patches_safe(masks, kinds, patches)

    def test_disconnected_segments_only_one_label(self):
        mask = rect((200, 300), 0, 0, 20, 20) | rect((200, 300), 100, 100, 180, 40)
        masks, kinds = {'c': mask}, {'c': 'EMAIL'}
        patches, _ = self.layout(masks, kinds)
        self.assertEqual(len(patches), 1)
        self.assertGreaterEqual(patches[0]['x'], 100)
        self.assertGreaterEqual(patches[0]['y'], 100)
        self.assert_patches_safe(masks, kinds, patches)

    def test_disconnected_too_small_segments_do_not_bridge_gap(self):
        mask = rect((100, 200), 0, 0, 20, 20) | rect((100, 200), 40, 0, 20, 20)
        self.assertFalse(self.layout({'c': mask}, {'c': 'NAME'})[0])

    def test_same_type_overlap_labels_do_not_overlap(self):
        masks = {'a': rect((80, 250), 0, 0, 230, 60), 'b': rect((80, 250), 0, 0, 230, 60)}
        kinds = {'a': 'NAME', 'b': 'NAME'}
        patches, _ = self.layout(masks, kinds)
        self.assertEqual(len(patches), 2)
        self.assert_patches_safe(masks, kinds, patches)

    def test_same_type_exact_fit_second_label_omitted(self):
        big = {'a': rect((50, 200), 0, 0, 200, 50)}
        patch0 = self.layout(big, {'a': 'NAME'})[0][0]
        height, width = patch0['bitmap'].shape
        mask = np.ones((height, width), bool)
        patches, notes = self.layout({'a': mask, 'b': mask}, {'a': 'NAME', 'b': 'NAME'})
        self.assertEqual(len(patches), 1)
        self.assertEqual(notes[1]['reason'], 'insufficient_safe_space')
        self.assertTrue(notes[1]['label_collision'])

    def test_different_type_full_overlap_both_omitted(self):
        mask = np.ones((40, 200), bool)
        patches, notes = self.layout({'a': mask, 'b': mask}, {'a': 'NAME', 'b': 'PHONE'})
        self.assertFalse(patches)
        self.assertEqual([n['reason'] for n in notes], ['insufficient_safe_space'] * 2)
        self.assertTrue(all(n['different_type_overlap'] for n in notes))

    def test_different_type_partial_overlap_uses_uncontested_space(self):
        masks = {'a': rect((80, 400), 0, 0, 200, 60), 'b': rect((80, 400), 150, 0, 230, 60)}
        kinds = {'a': 'NAME', 'b': 'PHONE'}
        patches, _ = self.layout(masks, kinds)
        self.assertEqual(len(patches), 2)
        self.assert_patches_safe(masks, kinds, patches)

    def test_deselected_type_never_drawn_or_competes(self):
        mask = np.ones((40, 200), bool)
        patches, _ = self.layout({'a': mask, 'b': mask}, {'a': 'NAME'})
        self.assertEqual([p['candidate_id'] for p in patches], ['a'])

    def test_empty_partial_and_fallback_masks(self):
        masks = {'empty': np.zeros((100, 250), bool),
                 'partial': rect((100, 250), 10, 10, 80, 30),
                 'fallback': rect((100, 250), 0, 50, 250, 45)}
        kinds = {'empty': 'NAME', 'partial': 'NAME', 'fallback': 'ACCOUNT_ID'}
        patches, notes = self.layout(masks, kinds)
        self.assertEqual(len(patches), 2)
        self.assertEqual(next(n['reason'] for n in notes if n['candidate_id'] == 'empty'), 'empty_mask')
        self.assert_patches_safe(masks, kinds, patches)

    def test_empty_selection_black_and_font_free_black(self):
        mask = np.ones((100, 200), bool)
        self.assertEqual(self.layout({'c': mask}, {}), ([], []))
        with patch.object(labels, '_font_source', side_effect=AssertionError('font read')):
            black = labels.settings('black')
            self.assertEqual(labels.layout({'c': mask}, {'c': 'NAME'}, black), ([], []))

    def test_invalid_type_style_settings_masks_fail(self):
        mask = np.ones((100, 200), bool)
        for config in [dict(self.settings, min_font_size=11), dict(self.settings, max_font_size=21),
                       dict(self.settings, font_sha256='0' * 64),
                       dict(self.settings, layout_version='tampered'), dict(self.settings, style='free_text')]:
            with self.subTest(config=config), self.assertRaises(labels.LabelError):
                labels.layout({'c': mask}, {'c': 'NAME'}, config)
        with self.assertRaises(labels.LabelError):
            self.layout({'c': mask}, {'c': 'real value'})
        with self.assertRaises(labels.LabelError):
            self.layout({'c': mask.astype(np.uint8)}, {'c': 'NAME'})
        with self.assertRaises(labels.LabelError):
            self.layout({'c': mask}, {'missing': 'NAME'})

    def test_font_render_error_not_space_omission(self):
        with patch.object(labels.ImageFont, 'truetype', side_effect=OSError('failure')):
            with self.assertRaisesRegex(labels.LabelError, 'LABEL_FONT_RENDER_FAILED'):
                self.layout({'c': np.ones((100, 200), bool)}, {'c': 'NAME'})

    def test_deterministic_order_and_source_erasure_independence(self):
        masks = {'b': rect((120, 300), 0, 60, 250, 40), 'a': rect((120, 300), 0, 0, 250, 40)}
        kinds = {'b': 'PHONE', 'a': 'NAME'}
        patches, _ = self.layout(masks, kinds)
        repeated, _ = self.layout(dict(reversed(list(masks.items()))), dict(reversed(list(kinds.items()))))
        self.assertEqual([p['candidate_id'] for p in patches], ['a', 'b'])
        for first, second in zip(patches, repeated):
            self.assertEqual({k: v for k, v in first.items() if k != 'bitmap'},
                             {k: v for k, v in second.items() if k != 'bitmap'})
            np.testing.assert_array_equal(first['bitmap'], second['bitmap'])
        union = np.logical_or.reduce(list(masks.values()))
        source1 = np.full((*union.shape, 3), 37, np.uint8)
        source2 = source1.copy()
        source2[union] = 231
        outputs = []
        for source in (source1, source2):
            result = source.copy()
            result[union] = 0
            for p in patches:
                h, w = p['bitmap'].shape
                result[p['y']:p['y'] + h, p['x']:p['x'] + w] = p['bitmap'][:, :, None]
            outputs.append(result)
            np.testing.assert_array_equal(result[~union], source[~union])
        np.testing.assert_array_equal(outputs[0], outputs[1])

    def test_narrow_name_and_account_adapt_with_readable_floor(self):
        for kind in ('NAME', 'ACCOUNT_ID'):
            for width, expected_size in [(30, None), (33, None), (34, 12), (36, 13), (38, 14), (40, 15)]:
                with self.subTest(kind=kind, width=width):
                    masks = {'c': rect((60, 90), 10, 10, width, 26)}
                    patches, _ = self.layout(masks, {'c': kind})
                    if expected_size is None:
                        self.assertFalse(patches)
                    else:
                        self.assertEqual(len(patches), 1)
                        self.assertEqual(patches[0]['font_size'], expected_size)
                        self.assert_patches_safe(masks, {'c': kind}, patches)

    def test_large_four_types_use_cap_and_actual_ink_is_centered(self):
        for kind in labels.LABELS:
            for width, height in [(230, 60), (231, 61), (230, 61), (231, 60)]:
                with self.subTest(kind=kind, width=width, height=height):
                    masks = {'c': rect((150, 400), 27, 31, width, height)}
                    patches, _ = self.layout(masks, {'c': kind})
                    p = patches[0]
                    self.assertEqual(p['font_size'], 32)
                    self.assertEqual(p['placement_region'], [27, 31, width, height])
                    iy, ix = np.nonzero(p['bitmap'])
                    cx = p['x'] + (ix.min() + ix.max()) / 2
                    cy = p['y'] + (iy.min() + iy.max()) / 2
                    self.assertLessEqual(abs(cx - (27 + (width - 1) / 2)), .5)
                    self.assertLessEqual(abs(cy - (31 + (height - 1) / 2)), .5)
                    self.assertEqual(int(ix.min()), 2)
                    self.assertEqual(int(iy.min()), 2)
                    self.assertEqual(int(ix.max()), p['bitmap'].shape[1] - 3)
                    self.assertEqual(int(iy.max()), p['bitmap'].shape[0] - 3)

    def test_deterministic_largest_disjoint_region_and_center(self):
        mask = rect((200, 400), 0, 0, 100, 40) | rect((200, 400), 120, 70, 250, 80)
        patches, _ = self.layout({'c': mask}, {'c': 'NAME'})
        self.assertEqual(patches[0]['placement_region'], [120, 70, 250, 80])
        self.assertEqual(patches[0]['font_size'], 32)

    def test_resource_limit_and_old_settings_rejected(self):
        from fresh_protocol import MAX_SIDE
        with self.assertRaisesRegex(labels.LabelError, 'LABEL_MEMORY_LIMIT'):
            self.layout({'c': np.zeros((1, MAX_SIDE + 1), bool)}, {'c': 'NAME'})
        with self.assertRaisesRegex(labels.LabelError, 'LABEL_SETTINGS_CHANGED'):
            labels.layout({'c': np.ones((30, 100), bool)}, {'c': 'NAME'},
                          self.old.settings('type_label'))

    def test_unreserved_big_first_regression_is_prevented(self):
        mask = np.ones((56, 75), bool)
        masks, kinds = {'a': mask, 'b': mask.copy()}, {'a': 'NAME', 'b': 'NAME'}
        old_patches, _ = self.old.layout(masks, kinds, self.old.settings('type_label'))
        self.assertEqual([p['font_size'] for p in old_patches], [20, 12])
        # Reproduce the naive cap-only change in an isolated baseline module.
        self.old.MAX_FONT_SIZE = 32
        try:
            naive, _ = self.old.layout(masks, kinds, self.old.settings('type_label'))
        finally:
            self.old.MAX_FONT_SIZE = 20
        self.assertEqual(len(naive), 1)
        current, notes = self.layout(masks, kinds)
        self.assertEqual([p['candidate_id'] for p in current], ['a', 'b'])
        self.assertIn('b', current[0]['reserved_candidate_ids'])
        self.assertIn('b', notes[0]['reserved_candidate_ids'])
        self.assert_patches_safe(masks, kinds, current)

    def test_all_reference_labels_and_future_footprints_preserved(self):
        for width, height in [(75, 56), (80, 64), (85, 56), (120, 48), (120, 96)]:
            with self.subTest(width=width, height=height):
                mask = np.ones((height, width), bool)
                masks = {cid: mask.copy() for cid in ('a', 'b', 'c')}
                kinds = {cid: 'NAME' for cid in masks}
                reference, _ = self.old.layout(masks, kinds, self.old.settings('type_label'))
                current, _ = self.layout(masks, kinds)
                self.assertTrue({p['candidate_id'] for p in reference}.issubset(
                                {p['candidate_id'] for p in current}))
                for p in current:
                    x, y = p['x'], p['y']
                    h, w = p['bitmap'].shape
                    for reserved in reference:
                        if reserved['candidate_id'] <= p['candidate_id']:
                            continue
                        rx, ry = reserved['x'], reserved['y']
                        rh, rw = reserved['bitmap'].shape
                        self.assertFalse(max(x, rx) < min(x+w, rx+rw)
                                         and max(y, ry) < min(y+h, ry+rh))
                self.assert_patches_safe(masks, kinds, current)

    def test_earlier_unplaceable_candidate_still_respects_future_reservation(self):
        masks = {'a': rect((80, 180), 75, 30, 30, 20),
                 'b': rect((80, 180), 0, 0, 180, 80)}
        kinds = {'a': 'NAME', 'b': 'NAME'}
        reference, _ = self.old.layout(masks, kinds, self.old.settings('type_label'))
        self.assertEqual([p['candidate_id'] for p in reference], ['b'])
        patches, notes = self.layout(masks, kinds)
        self.assertEqual([p['candidate_id'] for p in patches], ['b'])
        self.assertIn('b', notes[0]['reserved_candidate_ids'])

    def test_reservation_policy_and_cap_are_pinned(self):
        masks = {'a': np.ones((80, 180), bool)}
        for config in [dict(self.settings, preservation_font_cap=19),
                       dict(self.settings, reservation='none')]:
            with self.assertRaisesRegex(labels.LabelError, 'LABEL_SETTINGS_CHANGED'):
                labels.layout(masks, {'a': 'NAME'}, config)

    def test_histogram_matches_exhaustive_rectangle_search(self):
        rng = np.random.default_rng(20261116)
        choices = [(20, np.ones((3, 5), np.uint8)), (12, np.ones((2, 3), np.uint8))]
        for trial in range(70):
            allowed = rng.random((6, 8)) > (.15 + (trial % 4) * .15)
            # Include equal rows to exercise compressed-row enumeration.
            if trial % 3 == 0:
                allowed[2:5] = allowed[2]
            best, score = None, None
            for y in range(6):
                for x in range(8):
                    for h in range(1, 7-y):
                        for w in range(1, 9-x):
                            if not allowed[y:y+h, x:x+w].all():
                                continue
                            for size, bitmap in choices:
                                if bitmap.shape[0] <= h and bitmap.shape[1] <= w:
                                    current = (size, h*w, -y, -x, -h, -w)
                                    if score is None or current > score:
                                        score, best = current, (size, (x, y, w, h))
                                    break
            actual = labels._best_rectangle(allowed, choices)
            self.assertEqual(None if actual is None else (actual[0], actual[2]), best, trial)


if __name__ == '__main__':
    unittest.main(verbosity=2)
