import unittest

import cv2
import numpy as np

from xiaoy_robot.config import VisionSettings
from xiaoy_robot.vision import auto_tune_red, detect_circles, synthetic_scene


class VisionTests(unittest.TestCase):
    def test_auto_tuning_keeps_bright_and_pale_targets_together(self):
        frame = np.full((400, 600, 3), 120, np.uint8)
        cv2.circle(frame, (170, 180), 60, (20, 20, 220), -1)
        cv2.circle(frame, (370, 180), 60, (185, 185, 210), -1)
        fitted, count = auto_tune_red(frame, VisionSettings())
        self.assertEqual(count, 2)
        self.assertEqual(len(detect_circles(frame, fitted)[0]), 2)

    def test_touching_and_unequal_circles_keep_individual_centers(self):
        for radii, distance in (((65, 65), 130), ((65, 65), 122), ((55, 80), 135)):
            with self.subTest(radii=radii, distance=distance):
                frame = np.full((400, 600, 3), 210, np.uint8)
                cv2.circle(frame, (180, 200), radii[0], (25, 30, 220), -1)
                cv2.circle(frame, (180 + distance, 200), radii[1], (25, 30, 220), -1)
                found, _, _ = detect_circles(frame, VisionSettings())
                self.assertEqual(len(found), 2)
                for item, expected_x, radius in zip(
                    sorted(found, key=lambda d: d.x), (180, 180 + distance), radii
                ):
                    self.assertAlmostEqual(item.x, expected_x, delta=3)
                    self.assertAlmostEqual(item.y, 200, delta=3)
                    self.assertAlmostEqual(item.radius, radius, delta=3)

    def test_auto_tuning_recovers_hue_shift_pale_and_dark_targets(self):
        settings = VisionSettings()
        for hsv in ((18, 80, 180), (175, 32, 210), (0, 100, 40)):
            with self.subTest(hsv=hsv):
                color = cv2.cvtColor(np.uint8([[hsv]]), cv2.COLOR_HSV2BGR)[
                    0, 0
                ].tolist()
                frame = np.full((400, 600, 3), 120, np.uint8)
                cv2.circle(frame, (250, 180), 70, color, -1)
                self.assertEqual(len(detect_circles(frame, settings)[0]), 0)
                fitted, count = auto_tune_red(frame, settings)
                self.assertEqual(count, 1)
                self.assertEqual(len(detect_circles(frame, fitted)[0]), 1)
                self.assertEqual(
                    (fitted.min_radius_px, fitted.max_radius_px), (50, 500)
                )
                self.assertEqual(settings, VisionSettings())

    def test_auto_tuning_rejects_empty_background_and_rectangle(self):
        for rectangle in (False, True):
            frame = np.full((400, 600, 3), 180, np.uint8)
            if rectangle:
                cv2.rectangle(frame, (100, 100), (450, 280), (25, 30, 210), -1)
            with self.assertRaises(ValueError):
                auto_tune_red(frame, VisionSettings())

    def test_detects_three_red_circles_in_simulated_scene(self):
        frame = synthetic_scene(960, 540)
        detections, annotated, mask = detect_circles(frame, VisionSettings())
        self.assertEqual(len(detections), 3)
        self.assertEqual(annotated.shape, frame.shape)
        self.assertEqual(mask.shape, frame.shape[:2])

    def test_rejects_red_rectangle(self):
        frame = np.full((400, 600, 3), 220, np.uint8)
        cv2.rectangle(frame, (180, 150), (420, 240), (20, 20, 220), -1)
        detections, _, _ = detect_circles(frame, VisionSettings(max_radius_px=160))
        self.assertEqual(detections, [])

    def test_detects_large_pale_red_circle_with_jagged_edge(self):
        rng = np.random.default_rng(7)
        frame = np.full((720, 1280, 3), (115, 150, 160), np.uint8)
        cv2.circle(frame, (640, 260), 126, (142, 151, 220), -1, cv2.LINE_AA)
        # Add thin background-colored cuts to emulate moire and a broken threshold edge.
        for angle in range(0, 360, 7):
            rad = np.deg2rad(angle)
            start = (round(640 + 118 * np.cos(rad)), round(260 + 118 * np.sin(rad)))
            end = (round(640 + 130 * np.cos(rad)), round(260 + 130 * np.sin(rad)))
            cv2.line(frame, start, end, (115, 150, 160), 1)
        noise = rng.normal(0, 3, frame.shape).astype(np.int16)
        frame = np.clip(frame.astype(np.int16) + noise, 0, 255).astype(np.uint8)
        detections, _, _ = detect_circles(frame, VisionSettings())
        self.assertEqual(len(detections), 1)
        self.assertAlmostEqual(detections[0].radius, 126, delta=5)


if __name__ == "__main__":
    unittest.main()
