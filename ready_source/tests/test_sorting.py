"""垃圾分类与末端切换的离线测试；不连接硬件。

Offline tests for two-bin sorting and end-effector switching.
These do not validate any physical grasp or drop.
"""

import json
import tempfile
import unittest
from pathlib import Path

from xiaoy_robot.automation import make_pick_plan, make_sort_plan
from xiaoy_robot.config import (
    TOOL_COMMANDS,
    AppSettings,
    MotionSettings,
    SortingSettings,
)
from xiaoy_robot.garbage import (
    OTHER,
    RECYCLABLE,
    decide,
    judge,
    load_table,
    normalize,
    save_table,
)


class EndEffectorTests(unittest.TestCase):
    def test_suction_uses_m13_m14(self):
        motion = MotionSettings(tool="suction")
        plan = make_pick_plan(0, 205, 0, motion)
        self.assertIn("M13", plan.commands)
        self.assertIn("M14", plan.commands)
        self.assertLess(plan.commands.index("M13"), plan.commands.index("M14"))

    def test_gripper_uses_m3_m5(self):
        motion = MotionSettings(tool="gripper")
        plan = make_pick_plan(0, 205, 0, motion)
        self.assertIn("M3", plan.commands)
        self.assertIn("M5", plan.commands)
        self.assertNotIn("M13", plan.commands)
        self.assertNotIn("M14", plan.commands)

    def test_unknown_tool_is_rejected(self):
        motion = MotionSettings(tool="suction")
        with self.assertRaises(ValueError):
            make_sort_plan(0, 205, 100, 205, -105, motion, tool="laser")

    def test_invalid_persisted_tool_is_repaired(self):
        settings = AppSettings()
        settings.motion.tool = "laser"
        settings.motion.tool_verified = True
        settings.validate()
        self.assertEqual(settings.motion.tool, "suction")
        self.assertFalse(settings.motion.tool_verified)


class SortPlanTests(unittest.TestCase):
    def setUp(self):
        self.motion = MotionSettings(tool="gripper", speed=60, safe_z=100, pick_z=-105)

    def plan(self):
        return make_sort_plan(12.0, 234.0, -140.0, 205.0, -105.0, self.motion)

    def test_grip_happens_before_release(self):
        commands = list(self.plan().commands)
        self.assertLess(commands.index("M3"), commands.index("M5"))

    def test_carries_above_the_target_before_moving_sideways(self):
        commands = list(self.plan().commands)
        pick_index = commands.index("G1 Z-105.000 F60.000")
        self.assertEqual(commands[pick_index + 1], "M3")  # 先夹住。 / Grip first.
        lift = commands[pick_index + 3]  # 夹取与停留之后抬升。 / The lift follows grip and dwell.
        self.assertTrue(lift.startswith("G1 Z100.000"))
        sideways = commands[pick_index + 4]
        self.assertIn("X-140.000", sideways)
        self.assertIn("Z100.000", sideways)

    def test_ends_at_safe_height(self):
        self.assertTrue(self.plan().commands[-1].startswith("G1 Z100.000"))

    def test_bin_coordinates_are_recorded(self):
        plan = self.plan()
        self.assertAlmostEqual(plan.bin_x, -140.0)
        self.assertAlmostEqual(plan.bin_y, 205.0)


class LabelTableTests(unittest.TestCase):
    def test_common_items_map_to_the_right_bin(self):
        table = load_table(None)
        self.assertEqual(decide("bottle", table)[0], RECYCLABLE)
        self.assertEqual(decide("Cardboard Box", table)[0], RECYCLABLE)
        self.assertEqual(decide("tissue", table)[0], OTHER)
        self.assertEqual(decide("  口罩  ", table)[0], OTHER)

    def test_unknown_label_is_refused(self):
        table = load_table(None)
        target, reason = decide("keyboard", table)
        self.assertIsNone(target)
        self.assertIn("映射表", reason)

    def test_classifier_may_return_the_bin_directly(self):
        table = load_table(None)
        self.assertEqual(decide("可回收物", table)[0], RECYCLABLE)
        self.assertEqual(decide("其他垃圾", table)[0], OTHER)

    def test_low_confidence_is_refused_even_when_the_label_matches(self):
        table = load_table(None)
        result = judge("bottle", 0.42, table, min_confidence=0.60)
        self.assertIsNone(result["bin"])
        self.assertIn("置信度", result["reason"])
        accepted = judge("bottle", 0.91, table, min_confidence=0.60)
        self.assertEqual(accepted["bin"], RECYCLABLE)

    def test_table_round_trip_keeps_added_labels(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "garbage_labels.json"
            table = load_table(None)
            table[OTHER].append("Keyboard")
            save_table(path, table)
            loaded = load_table(path)
            self.assertEqual(decide("keyboard", loaded)[0], OTHER)
            self.assertEqual(loaded[RECYCLABLE][0], normalize(loaded[RECYCLABLE][0]))

    def test_broken_table_falls_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "garbage_labels.json"
            path.write_text("{not json", encoding="utf-8")
            table = load_table(path)
            self.assertEqual(decide("bottle", table)[0], RECYCLABLE)


class SortingSettingsTests(unittest.TestCase):
    def test_defaults_are_finite_and_distinct(self):
        settings = SortingSettings()
        self.assertNotEqual(
            (settings.recyclable_x, settings.recyclable_y),
            (settings.other_x, settings.other_y),
        )

    def test_confidence_is_clamped(self):
        settings = AppSettings()
        settings.sorting.min_confidence = 42.0
        settings.validate()
        self.assertLessEqual(settings.sorting.min_confidence, 0.99)
        self.assertGreaterEqual(settings.sorting.min_confidence, 0.1)

    def test_settings_round_trip_keeps_tool_and_zones(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            settings = AppSettings()
            settings.motion.tool = "gripper"
            settings.motion.tool_verified = True
            settings.sorting.other_x = -222.5
            settings.sorting.classifier_cmd = "python classify.py {image}"
            settings.save(path)
            loaded = AppSettings.load(path)
            self.assertEqual(loaded.motion.tool, "gripper")
            self.assertTrue(loaded.motion.tool_verified)
            self.assertAlmostEqual(loaded.sorting.other_x, -222.5)
            self.assertEqual(
                loaded.sorting.classifier_cmd, "python classify.py {image}"
            )

    def test_old_settings_without_sorting_section_still_load(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(
                json.dumps({"schema_version": 2, "baudrate": 115200}), encoding="utf-8"
            )
            loaded = AppSettings.load(path)
            self.assertEqual(loaded.baudrate, 115200)
            self.assertIsInstance(loaded.sorting, SortingSettings)


if __name__ == "__main__":
    unittest.main()
