"""不连接硬件的回归测试；合成数据不能证明真实抓取精度。"""

import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
import json
import numpy as np
import cv2
import eye_hand
import intrinsics
import motion
import camera
from vision import color_targets, template_target


def sample_model(tool="suction"):
    # Rotated/flipped camera, including cross-axis coupling: not merely scalar px/mm.
    J = np.array([[-3, 0.4], [0.2, 2.5]])
    r0 = np.array([0, 205, 100])
    p0 = np.array([320, 240])
    samples = [[*r0, *p0]]
    for d in ([20, 0], [0, 20]):
        samples.append([*(r0[:2] + d), 100, *(p0 + J @ d)])
    return eye_hand.solve(samples, 2, [640, 480], "raw", tool)


def config(tool="suction"):
    return dict(
        tool=tool,
        tool_verified=True,
        pick_z=0,
        drop=[50, 205, 0],
        limits=[-100, 180, 100, 300, -20, 180],
        feed=20,
    )


class RevisionTests(unittest.TestCase):
    def test_shortcuts_accept_both_cases(self):
        from common import shortcut_key

        for letter in "snqcft":
            with self.subTest(letter=letter):
                self.assertEqual(shortcut_key(ord(letter)), ord(letter))
                self.assertEqual(shortcut_key(ord(letter.upper())), ord(letter))

    def test_shortcuts_preserve_control_and_no_key(self):
        from common import shortcut_key

        for code in (13, 27, 32, 48):
            self.assertEqual(shortcut_key(code), code)
        self.assertEqual(shortcut_key(-1), 255)

    def test_eye_mapping_matches_ready_source(self):
        import sys
        from common import ROOT

        sys.path.insert(0, str(ROOT / "ready_source"))
        from xiaoy_robot.calibration import (
            CalibrationSample,
            solve_calibration,
            pixel_to_robot,
        )

        model = sample_model()
        actual = eye_hand.transform(model, 380, 260)
        ready = solve_calibration(
            CalibrationSample(0, 205, 320, 240),
            CalibrationSample(20, 205, 260, 244),
            CalibrationSample(0, 225, 328, 290),
            100,
            (640, 480),
        )
        expected = pixel_to_robot(380, 260, ready)
        np.testing.assert_allclose(actual, expected)

    def test_reference_maps_to_aligned_tool_xy(self):
        np.testing.assert_allclose(
            eye_hand.transform(sample_model(), 320, 240), [0, 205]
        )

    def test_sample_height_mismatch(self):
        with self.assertRaises(ValueError):
            eye_hand.solve(
                [
                    [0, 200, 100, 300, 200],
                    [20, 200, 102, 240, 200],
                    [0, 220, 100, 300, 260],
                ],
                0,
                [640, 480],
                "raw",
                "suction",
            )

    def test_collinear_samples(self):
        with self.assertRaises(ValueError):
            eye_hand.solve(
                [
                    [0, 200, 100, 300, 200],
                    [20, 200, 100, 240, 200],
                    [40, 200, 100, 180, 200],
                ],
                0,
                [640, 480],
                "raw",
                "suction",
            )

    def test_nan_sample(self):
        with self.assertRaises(ValueError):
            eye_hand.solve(
                [
                    [0, 200, 100, 300, 200],
                    [20, 200, 100, float("nan"), 200],
                    [0, 220, 100, 300, 260],
                ],
                0,
                [640, 480],
                "raw",
                "suction",
            )

    def test_wrong_observation_position(self):
        with self.assertRaises(ValueError):
            eye_hand.require_observation_pose(sample_model(), [1, 205, 100])

    def test_wrong_observation_height(self):
        with self.assertRaises(ValueError):
            eye_hand.require_observation_pose(sample_model(), [0, 205, 101])

    def test_all_image_compatibility_guards(self):
        model = sample_model()
        for args in [
            (3, [640, 480], "raw", "suction"),
            (2, [1280, 720], "raw", "suction"),
            (2, [640, 480], "undistorted:abc", "suction"),
            (2, [640, 480], "raw", "gripper"),
        ]:
            with self.assertRaises(ValueError):
                eye_hand.compatible(model, *args)

    def test_two_independent_checks_required(self):
        model = sample_model()
        for uv in ([370, 250], [370, 250]):
            eye_hand.check(model, *uv, *eye_hand.transform(model, *uv))
        self.assertFalse(model["validated"])
        eye_hand.check(model, 280, 280, *eye_hand.transform(model, 280, 280))
        self.assertTrue(model["validated"])

    def test_failed_check_revokes_validation(self):
        model = sample_model()
        model["validated"] = True
        eye_hand.check(model, 370, 250, 1000, 1000)
        self.assertFalse(model["validated"])

    def test_suction_commands(self):
        steps = motion.plan(config(), sample_model(), [20, 210], [0, 205, 100])
        self.assertEqual([v for a, v in steps if a == "tool"], ["M14", "M13", "M14"])

    def test_gripper_commands(self):
        steps = motion.plan(
            config("gripper"), sample_model("gripper"), [20, 210], [0, 205, 100]
        )
        self.assertEqual([v for a, v in steps if a == "tool"], ["M5", "M3", "M5"])

    def test_return_to_observation_pose(self):
        self.assertEqual(
            motion.plan(config(), sample_model(), [20, 210], [0, 205, 100])[-1],
            ("move", (0.0, 205.0, 100.0)),
        )

    def test_observation_return_never_lowers_before_travel(self):
        points = motion.observation_return(
            [40, 200, 150], [0, 205, 100], config()["limits"]
        )
        self.assertEqual(points, [(40, 200, 150), (0, 205, 150), (0, 205, 100)])

    def test_observation_return_lifts_when_below_reference(self):
        points = motion.observation_return(
            [40, 200, 20], [0, 205, 100], config()["limits"]
        )
        self.assertEqual(points, [(40, 200, 100), (0, 205, 100), (0, 205, 100)])

    def test_observation_return_rejects_unmeasured_or_invalid_route(self):
        for limits in (
            None,
            [-100, 180, 100, 300, -20, 120],
            [1, 0, 100, 300, -20, 180],
        ):
            with self.assertRaises(ValueError):
                motion.observation_return([40, 200, 150], [0, 205, 100], limits)

    def test_numpy_plan_serializes_for_offline_demo(self):
        steps = motion.plan(
            config(), sample_model(), np.array([20, 210]), np.array([0, 205, 100])
        )
        json.dumps(steps, allow_nan=False)

    def test_unverified_tool_blocked(self):
        cfg = config()
        cfg["tool_verified"] = False
        with self.assertRaises(ValueError):
            motion.plan(cfg, sample_model(), [20, 210], [0, 205, 100])

    def test_unmeasured_and_outside_blocked(self):
        cfg = config()
        cfg["pick_z"] = None
        with self.assertRaises(ValueError):
            motion.plan(cfg, sample_model(), [20, 210], [0, 205, 100])
        with self.assertRaises(ValueError):
            motion.plan(config(), sample_model(), [999, 210], [0, 205, 100])

    def test_serial_ignores_generic_ok(self):
        class Port:
            def __init__(self):
                self.written = []
                self.lines = iter(
                    [b"ok\r\n", b"CURRENT POSITION: [X:1 Y:2 Z:3 E:0]\r\n"]
                )

            def write(self, b):
                self.written.append(b)
                return len(b)

            def flush(self):
                pass

            def readline(self):
                return next(self.lines)

        arm = motion.Robot.__new__(motion.Robot)
        arm.port = Port()
        arm.homed = True
        with patch("motion.time.sleep"):
            pose, _ = arm.command("G1 X1 Y2 Z3 F20")
        self.assertEqual(pose, (1.0, 2.0, 3.0))
        self.assertEqual(arm.port.written, [b"G1 X1 Y2 Z3 F20\r", b"M114\r"])

    def test_movement_requires_home(self):
        arm = motion.Robot.__new__(motion.Robot)
        arm.homed = False
        with self.assertRaises(ValueError):
            arm.move([0, 200, 100])

    def test_partial_write_terminates(self):
        arm = motion.Robot.__new__(motion.Robot)
        arm.homed = True
        arm.port = unittest.mock.Mock()
        arm.port.write.return_value = 1
        with self.assertRaises(RuntimeError):
            arm.command("M119")
        self.assertFalse(arm.homed)

    def test_camera_selection_switches_and_saves(self):
        self._check_camera_selection("n", "s")

    def test_camera_selection_accepts_caps_lock(self):
        self._check_camera_selection("N", "S")

    def _check_camera_selection(self, switch, select):
        cfg = {"camera": 0, "width": 640, "height": 480}
        caps = [unittest.mock.Mock(), unittest.mock.Mock()]
        for cap in caps:
            cap.read.return_value = (True, np.zeros((480, 640, 3), np.uint8))
        with patch("camera.discover", return_value=[{"index": 0}, {"index": 2}]), patch(
            "builtins.input", side_effect=["0", "2"]
        ), patch("camera.open_index", side_effect=caps), patch(
            "camera.cv2.imshow"
        ), patch(
            "camera.cv2.destroyAllWindows"
        ), patch(
            "camera.cv2.waitKey", side_effect=[ord(switch), ord(select)]
        ), patch(
            "camera.save_settings"
        ) as save, patch(
            "camera.invalidate_calibration"
        ):
            selected = camera.choose(cfg)
        self.assertEqual(selected["camera"], 2)
        for cap in caps:
            cap.release.assert_called_once()
        save.assert_called_once()

    def test_camera_change_invalidates_calibration(self):
        with patch("camera.invalidate_calibration") as invalidate, patch(
            "camera.save_settings"
        ):
            camera.remember({"camera": 0, "width": 640, "height": 480}, 2, [640, 480])
            invalidate.assert_called_once()

    def test_same_camera_does_not_invalidate(self):
        with patch("camera.invalidate_calibration") as invalidate, patch(
            "camera.save_settings"
        ):
            camera.remember({"camera": 2, "width": 640, "height": 480}, 2, [640, 480])
            invalidate.assert_not_called()

    def test_camera_probe_releases_device(self):
        cap = unittest.mock.Mock()
        cap.read.return_value = (True, np.zeros((480, 640, 3), np.uint8))
        with patch("camera.open_index", return_value=cap):
            self.assertEqual(camera.probe(2)["index"], 2)
        cap.release.assert_called_once()

    def test_board_has_54_corners(self):
        image = np.full((500, 650, 3), 255, np.uint8)
        for y in range(7):
            for x in range(10):
                if (x + y) % 2 == 0:
                    cv2.rectangle(
                        image,
                        (75 + x * 50, 75 + y * 50),
                        (75 + (x + 1) * 50 - 1, 75 + (y + 1) * 50 - 1),
                        (0, 0, 0),
                        -1,
                    )
        self.assertEqual(intrinsics.corners(image).shape, (54, 1, 2))

    def test_intrinsics_synthetic_recovery(self):
        obj = intrinsics.object_points()
        K = np.array([[800.0, 0, 640], [0, 805, 360], [0, 0, 1]])
        views = []
        for i in range(14):
            r = np.array([0.08 * (i % 4) - 0.12, 0.1 * (i % 5) - 0.2, 0.03 * i])
            t = np.array([-110.0 + (i % 3) * 25, -70.0 + (i % 4) * 12, 650.0 + i * 15])
            p, _ = cv2.projectPoints(obj, r, t, K, np.zeros(5))
            views.append(p)
        model = intrinsics.solve(views, [1280, 720])
        np.testing.assert_allclose(np.array(model["matrix"]), K, atol=0.2)
        self.assertLess(model["rms_px"], 0.001)

    def test_too_few_and_duplicate_board_views(self):
        with self.assertRaises(ValueError):
            intrinsics.solve([], [1280, 720])
        with self.assertRaises(ValueError):
            intrinsics.solve([np.zeros((54, 1, 2), np.float32)] * 12, [1280, 720])

    def test_color_center(self):
        frame = np.full((200, 300, 3), 255, np.uint8)
        cv2.rectangle(frame, (100, 80), (140, 120), (0, 0, 180), -1)
        cfg = {"red_hue_width": 12, "red_s_min": 55}
        targets, _ = color_targets(frame, cfg)
        self.assertEqual(len(targets), 1)
        self.assertEqual((targets[0]["u"], targets[0]["v"]), (120, 100))


if __name__ == "__main__":
    unittest.main(verbosity=2)
