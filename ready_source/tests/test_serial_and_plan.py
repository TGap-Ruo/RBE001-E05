import unittest

from PySide6.QtCore import QCoreApplication

from xiaoy_robot.automation import make_pick_plan
from xiaoy_robot.config import MotionSettings
from xiaoy_robot.serial_controller import LineThrottle, SerialController


class LineThrottleTests(unittest.TestCase):
    """夹爪固件每秒打印约 19 次 autodo，日志不能被它刷爆。"""

    def test_repeats_inside_the_window_are_collapsed(self):
        throttle = LineThrottle(window=1.0)
        shown = [
            throttle.feed("autodo", index * 0.05)
            for index in range(40)  # 两秒内 40 次。 / 40 repeats across two seconds.
        ]
        visible = [item for item in shown if item is not None]
        self.assertEqual(len(visible), 2)
        self.assertEqual(visible[0], "autodo")
        self.assertIn("×20", visible[1])

    def test_distinct_lines_are_never_delayed(self):
        throttle = LineThrottle()
        self.assertEqual(throttle.feed("ok", 0.0), "ok")
        self.assertEqual(throttle.feed("INFO: M3 CLOSE | 15 | 70.00", 0.01), "INFO: M3 CLOSE | 15 | 70.00")

    def test_window_expiry_reports_the_hidden_count(self):
        throttle = LineThrottle(window=0.5)
        self.assertEqual(throttle.feed("autodo", 0.0), "autodo")
        for step in range(1, 10):
            self.assertIsNone(throttle.feed("autodo", step * 0.01))
        self.assertEqual(throttle.feed("autodo", 1.0), "autodo  ×10")



class SerialAndPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def test_simulator_understands_relative_jog(self):
        controller = SerialController()
        self.assertTrue(controller.connect_device("SIMULATOR"))
        controller.send_program(["G91", "G1 X5 Y-2 Z1 F60", "G90"])
        while controller.busy:
            controller._next_send = 0
            controller._poll()
        self.assertEqual(controller.position, (5.0, 203.0, 181.0))
        controller.disconnect_device()

    def test_pick_plan_order_and_stack_height(self):
        motion = MotionSettings(stack_base_z=-110, block_height=7.5)
        plan = make_pick_plan(12.0, 234.0, 2, motion)
        commands = list(plan.commands)
        self.assertLess(commands.index("M13"), commands.index("M14"))
        self.assertIn("G1 Z-95.000 F60.000", commands)
        self.assertTrue(commands[-1].startswith("G1 Z100.000"))


if __name__ == "__main__":
    unittest.main()
