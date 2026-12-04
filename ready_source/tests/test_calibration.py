import unittest

import numpy as np

from xiaoy_robot.calibration import CalibrationSample, pixel_to_robot, solve_calibration


class CalibrationTests(unittest.TestCase):
    def test_three_point_solution_and_mapping(self):
        reference_robot = np.array([10.0, 210.0])
        reference_pixel = np.array([600.0, 360.0])
        jacobian = np.array([[-2.4, 0.18], [0.12, 2.25]])
        step = 20.0

        ref = CalibrationSample(*reference_robot, *reference_pixel)
        x_pixel = reference_pixel + jacobian @ np.array([step, 0.0])
        y_pixel = reference_pixel + jacobian @ np.array([0.0, step])
        sx = CalibrationSample(reference_robot[0] + step, reference_robot[1], *x_pixel)
        sy = CalibrationSample(reference_robot[0], reference_robot[1] + step, *y_pixel)

        result = solve_calibration(ref, sx, sy, 100.0, (1280, 720))
        np.testing.assert_allclose(result.pixel_per_robot, jacobian, atol=1e-9)

        desired_delta = np.array([18.0, -9.0])
        target_pixel = reference_pixel - jacobian @ desired_delta
        target_robot = pixel_to_robot(*target_pixel, result)
        np.testing.assert_allclose(
            target_robot, reference_robot + desired_delta, atol=1e-8
        )

    def test_rejects_collinear_robot_samples(self):
        ref = CalibrationSample(0, 0, 100, 100)
        sx = CalibrationSample(10, 0, 80, 100)
        sy = CalibrationSample(20, 0, 60, 100)
        with self.assertRaises(ValueError):
            solve_calibration(ref, sx, sy, 100, (640, 480))


if __name__ == "__main__":
    unittest.main()
