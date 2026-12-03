"""Exercise synthetic scene generation and Qt painting without the desktop."""

import json
from pathlib import Path
import unittest

import numpy as np
from PIL import Image
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from gui03_fixture import BLANK_RGB, FixtureWidget, Q020_PATH, Q020_SHA256, TEXT_ROI, make_frame, scene_roi


class FixtureTests(unittest.TestCase):
    def test_grid_has_exact_one_pixel_edges_and_distinct_corners(self):
        grid = make_frame(440, 380)
        self.assertEqual(grid.dtype, np.uint8)
        self.assertEqual(grid.shape, (380, 440, 3))
        np.testing.assert_array_equal(grid, make_frame(440, 380))
        corners = [tuple(grid[y, x]) for y, x in ((0, 0), (0, -1), (-1, 0), (-1, -1))]
        self.assertEqual(len(set(corners)), 4)
        for edge, adjacent in [(grid[0, 1:-1], grid[1, 1:-1]), (grid[-1, 1:-1], grid[-2, 1:-1]),
                               (grid[1:-1, 0], grid[1:-1, 1]), (grid[1:-1, -1], grid[1:-1, -2])]:
            self.assertTrue(np.all(edge == edge[0]))
            self.assertTrue(np.any(adjacent != edge))
        self.assertEqual(scene_roi(440, 380), (110, 95, 420, 360))
        self.assertEqual(tuple(grid[155, 155]), (213, 43, 67))

    def test_blank_is_solid_and_text_uses_catalog_pixels(self):
        records = json.loads(Path(__file__).with_name('catalog.json').read_text(encoding='utf-8'))
        record, = (entry for entry in records if entry['key'] == 'q020')
        self.assertEqual(Path(record['image_path']), Q020_PATH)
        self.assertEqual(record['file_sha256'], Q020_SHA256)
        self.assertTrue(np.all(make_frame(12, 10, 'blank') == BLANK_RGB))
        frame = make_frame(1250, 900, 'text')
        left, top, right, bottom = scene_roi(1250, 900, 'text')
        self.assertEqual((left, top, right, bottom), TEXT_ROI)
        with Image.open(Q020_PATH) as image:
            np.testing.assert_array_equal(frame[top:bottom, left:right], np.asarray(image))
        frame[top:bottom, left:right] = BLANK_RGB
        self.assertTrue(np.all(frame == BLANK_RGB))
        with self.assertRaises(ValueError):
            make_frame(1099, 860, 'text')

    def test_widget_paints_native_pixels_into_dpr_matched_image(self):
        app = QApplication.instance() or QApplication([])
        widget = FixtureWidget(1250, 900, 'text')
        try:
            dpr = widget.devicePixelRatioF()
            widget.resize(round(1250 / dpr), round(900 / dpr))
            target = QImage(1250, 900, QImage.Format.Format_RGB888)
            target.setDevicePixelRatio(dpr)
            widget.render(target)
            pixels = np.frombuffer(target.constBits(), np.uint8).reshape(900, target.bytesPerLine())
            pixels = pixels[:, :1250 * 3].reshape(900, 1250, 3)
            left, top, right, bottom = TEXT_ROI
            expected = make_frame(1250, 900, 'text')
            np.testing.assert_array_equal(pixels[top:bottom, left:right], expected[top:bottom, left:right])
            self.assertTrue(np.all(pixels[300, :left] == BLANK_RGB))
            self.assertFalse(np.array_equal(pixels[15, 20], BLANK_RGB))
        finally:
            widget.close()
        self.assertIsNotNone(app)


if __name__ == '__main__':
    unittest.main()
