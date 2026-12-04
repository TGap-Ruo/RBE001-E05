"""全自动分拣的离线测试：网格、坐标换算、候选筛选、标记识别。

Offline tests for the automatic run. No camera, no serial, no physical motion.
"""

import unittest

import cv2
import numpy as np

from xiaoy_robot import markers
from xiaoy_robot.autosort import build_candidates, grid_points, place_markers
from xiaoy_robot.calibration import CalibrationData, pixel_to_robot_at
from xiaoy_robot.config import TOOL_COMMANDS


def calibration():
    """Camera looking down, 2.3 px per millimetre on both axes. / 俯视相机，2.3 像素/毫米。"""
    return CalibrationData(
        valid=True,
        reference_pixel=[640.0, 360.0],
        reference_robot=[0.0, 205.0, 180.0],
        pixel_per_robot=[[-2.3, 0.0], [0.0, 2.3]],
        image_size=[1280, 720],
    )


class PixelToRobotAtTests(unittest.TestCase):
    def test_moves_from_the_current_pose_not_the_reference(self):
        # 目标在基准像素右侧 230 px，换算成 100 mm 的 +X 位移。
        # 230 px right of the reference pixel equals 100 mm along +X.
        x, y = pixel_to_robot_at(870.0, 360.0, 0.0, 205.0, calibration())
        self.assertAlmostEqual(x, 100.0, places=3)
        self.assertAlmostEqual(y, 205.0, places=3)

    def test_current_pose_is_added(self):
        x, y = pixel_to_robot_at(870.0, 360.0, 50.0, 300.0, calibration())
        self.assertAlmostEqual(x, 150.0, places=3)
        self.assertAlmostEqual(y, 300.0, places=3)

    def test_offset_compensates_for_assembly_error(self):
        x, y = pixel_to_robot_at(870.0, 360.0, 0.0, 205.0, calibration(), (5.0, -3.0))
        self.assertAlmostEqual(x, 105.0, places=3)
        self.assertAlmostEqual(y, 202.0, places=3)

    def test_invalid_calibration_is_rejected(self):
        with self.assertRaises(ValueError):
            pixel_to_robot_at(0, 0, 0, 0, CalibrationData(valid=False))

    def test_marker_placement_uses_the_frames_own_pose(self):
        found = {"recyclable": {"u": 870.0, "v": 360.0, "box": [0, 0, 10, 10], "area": 1}}
        placed = place_markers(found, 20.0, 210.0, calibration())
        self.assertAlmostEqual(placed["recyclable"][0], 120.0, places=3)
        self.assertAlmostEqual(placed["recyclable"][1], 210.0, places=3)


class GridTests(unittest.TestCase):
    def test_count_and_bounds(self):
        points = grid_points(0, 100, 0, 100, 50)
        self.assertEqual(len(points), 9)  # 3 × 3 / 三乘三
        self.assertEqual(points[0], (0.0, 0.0))
        self.assertEqual(max(p[0] for p in points), 100.0)
        self.assertEqual(max(p[1] for p in points), 100.0)

    def test_serpentine_order_avoids_a_return_trip(self):
        points = grid_points(0, 100, 0, 50, 50)
        self.assertEqual(points[:3], [(0.0, 0.0), (50.0, 0.0), (100.0, 0.0)])
        self.assertEqual(points[3], (100.0, 50.0))  # 第二行从右往左。 / Second row runs right to left.

    def test_bad_ranges_are_rejected(self):
        with self.assertRaises(ValueError):
            grid_points(100, 0, 0, 100, 50)
        with self.assertRaises(ValueError):
            grid_points(0, 100, 0, 100, 0)


class CandidateTests(unittest.TestCase):
    def setUp(self):
        self.zones = {
            "unclassified": (0.0, 205.0),
            "recyclable": (150.0, 205.0),
            "non_recyclable": (-150.0, 205.0),
        }
        self.table = {"recyclable": ["bottle"], "other": ["tissue"]}

    def test_label_is_mapped_to_a_bin(self):
        # u 大于基准像素 ⇒ 目标在 +X 方向；2.3 px/mm 时 u=755 对应 x≈+50。
        # u above the reference pixel means +X; at 2.3 px/mm, u=755 maps to x≈+50.
        items = build_candidates(
            [{"u": 755.0, "v": 360.0, "label": "bottle", "confidence": 0.9}],
            0.0, 205.0, calibration(), self.zones, self.table,
            min_confidence=0.6, clear_mm=40.0,
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["bin"], "recyclable")
        self.assertAlmostEqual(items[0]["x"], 50.0, places=3)

    def test_detections_on_a_marker_sheet_are_skipped(self):
        items = build_candidates(
            [{"u": 640.0, "v": 360.0, "label": "bottle", "confidence": 0.9}],
            0.0, 205.0, calibration(), self.zones, self.table,
            min_confidence=0.6, clear_mm=40.0,
        )
        self.assertEqual(items, [])  # 落在未分类区中心，是标记纸本身。 / That is the marker sheet.

    def test_low_confidence_and_unknown_labels_are_dropped(self):
        items = build_candidates(
            [
                {"u": 467.5, "v": 360.0, "label": "bottle", "confidence": 0.3},
                {"u": 467.5, "v": 360.0, "label": "keyboard", "confidence": 0.95},
            ],
            0.0, 205.0, calibration(), self.zones, self.table,
            min_confidence=0.6, clear_mm=40.0,
        )
        self.assertEqual(items, [])

    def test_nearest_to_the_unclassified_zone_comes_first(self):
        # 两个候选都在 40–110 mm 这段「既不属于任何标记、又在视野内」的区间。
        # Both candidates sit in the 40-110 mm band that belongs to no marker.
        items = build_candidates(
            [
                {"u": 640.0 + 2.3 * 100, "v": 360.0, "label": "bottle", "confidence": 0.9},
                {"u": 640.0 + 2.3 * 50, "v": 360.0, "label": "tissue", "confidence": 0.9},
            ],
            0.0, 205.0, calibration(), self.zones, self.table,
            min_confidence=0.6, clear_mm=40.0,
        )
        self.assertEqual(len(items), 2)
        self.assertAlmostEqual(items[0]["x"], 50.0, places=3)

    def test_classifier_may_return_the_bin_directly(self):
        items = build_candidates(
            [{"u": 467.5, "v": 360.0, "label": "", "confidence": 0.9, "bin": "other"}],
            0.0, 205.0, calibration(), self.zones, self.table,
            min_confidence=0.6, clear_mm=40.0,
        )
        self.assertEqual(items[0]["bin"], "other")


class MarkerTests(unittest.TestCase):
    def frame(self):
        """白桌 + 空心红框 + 实心绿/蓝图，与真实标记一致。

        Solid green and blue symbols, hollow red outline: the same shapes as the printed sheets.
        """
        image = np.full((600, 1000, 3), 245, np.uint8)
        cv2.rectangle(image, (80, 200), (280, 400), (0, 0, 220), 16)     # 空心红框 / hollow red
        cv2.rectangle(image, (400, 200), (600, 400), (40, 160, 40), -1)  # 绿 / green
        cv2.rectangle(image, (720, 200), (920, 400), (220, 90, 40), -1)  # 蓝 / blue
        return image

    def test_all_three_zones_are_found(self):
        found = markers.detect(self.frame())
        self.assertEqual(set(found), {"unclassified", "recyclable", "non_recyclable"})

    def test_centres_land_inside_the_right_blocks(self):
        found = markers.detect(self.frame())
        self.assertAlmostEqual(found["unclassified"]["u"], 180.0, delta=6)
        self.assertAlmostEqual(found["recyclable"]["u"], 500.0, delta=6)
        self.assertAlmostEqual(found["non_recyclable"]["u"], 820.0, delta=6)

    def test_small_coloured_specks_are_ignored(self):
        image = self.frame()
        cv2.circle(image, (500, 520), 8, (0, 0, 220), -1)  # 小红点 / tiny red dot
        found = markers.detect(image)
        self.assertIn("unclassified", found)
        self.assertAlmostEqual(found["unclassified"]["u"], 180.0, delta=6)

    def test_blank_frame_finds_nothing(self):
        blank = np.full((480, 640, 3), 250, np.uint8)
        self.assertEqual(markers.detect(blank), {})

    def test_solid_red_object_is_not_the_marker(self):
        """红色机械臂是实心块，不能当成空心的未分类标记。"""
        image = np.full((600, 1000, 3), 245, np.uint8)
        cv2.rectangle(image, (80, 180), (280, 400), (0, 0, 220), -1)  # 实心红块 / solid red
        self.assertEqual(markers.detect(image), {})

    def test_coloured_table_is_ignored(self):
        """整屏红桌布不能算标记。"""
        table = np.full((600, 1000, 3), (0, 0, 200), np.uint8)
        self.assertEqual(markers.detect(table), {})

    def test_marker_on_a_coloured_table_is_still_found(self):
        """红桌布包住白纸时，纸上的标记仍要能找到（RETR_LIST 的作用）。"""
        image = np.full((600, 1000, 3), (0, 0, 200), np.uint8)
        cv2.rectangle(image, (420, 90), (980, 520), (250, 250, 250), -1)
        cv2.rectangle(image, (500, 150), (900, 470), (0, 0, 220), 18)
        self.assertIn("unclassified", markers.detect(image))

    def test_marker_off_the_paper_is_ignored(self):
        """空心红框直接画在彩色桌面上，不算标记。"""
        image = np.full((600, 1000, 3), (0, 0, 200), np.uint8)
        cv2.rectangle(image, (500, 150), (900, 470), (0, 0, 220), 18)
        self.assertEqual(markers.detect(image), {})


class ToolCommandTests(unittest.TestCase):
    def test_both_tools_expose_an_on_off_pair(self):
        self.assertEqual(TOOL_COMMANDS["suction"], ("M13", "M14"))
        self.assertEqual(TOOL_COMMANDS["gripper"], ("M3", "M5"))


if __name__ == "__main__":
    unittest.main()
