from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .config import CalibrationData


@dataclass(frozen=True)
class CalibrationSample:
    robot_x: float
    robot_y: float
    pixel_x: float
    pixel_y: float


def solve_calibration(
    reference: CalibrationSample,
    x_sample: CalibrationSample,
    y_sample: CalibrationSample,
    reference_z: float,
    image_size: tuple[int, int],
) -> CalibrationData:
    """Solve pixel displacement per millimetre from three eye-in-hand samples."""
    robot_delta = np.array(
        [
            [
                x_sample.robot_x - reference.robot_x,
                y_sample.robot_x - reference.robot_x,
            ],
            [
                x_sample.robot_y - reference.robot_y,
                y_sample.robot_y - reference.robot_y,
            ],
        ],
        dtype=float,
    )
    pixel_delta = np.array(
        [
            [
                x_sample.pixel_x - reference.pixel_x,
                y_sample.pixel_x - reference.pixel_x,
            ],
            [
                x_sample.pixel_y - reference.pixel_y,
                y_sample.pixel_y - reference.pixel_y,
            ],
        ],
        dtype=float,
    )
    if abs(np.linalg.det(robot_delta)) < 1e-6:
        raise ValueError("两个标定移动方向不独立，请分别沿 X 与 Y 移动。")
    pixel_per_robot = pixel_delta @ np.linalg.inv(robot_delta)
    det = float(np.linalg.det(pixel_per_robot))
    if abs(det) < 0.01:
        raise ValueError("像素变化太小或样本重合，请增大标定移动距离。")
    scale_x = float(np.linalg.norm(pixel_per_robot[:, 0]))
    scale_y = float(np.linalg.norm(pixel_per_robot[:, 1]))
    if not (0.15 <= scale_x <= 30.0 and 0.15 <= scale_y <= 30.0):
        raise ValueError("标定比例不合理，请确认每次都识别到同一个所选物块。")
    return CalibrationData(
        valid=True,
        reference_pixel=[reference.pixel_x, reference.pixel_y],
        reference_robot=[reference.robot_x, reference.robot_y, float(reference_z)],
        pixel_per_robot=pixel_per_robot.tolist(),
        image_size=[int(image_size[0]), int(image_size[1])],
        note=f"scale_x={scale_x:.3f}px/mm, scale_y={scale_y:.3f}px/mm",
    )


def pixel_to_robot(
    pixel_x: float, pixel_y: float, calibration: CalibrationData
) -> tuple[float, float]:
    """Map a target pixel to robot XY for an eye-in-hand camera at its reference pose."""
    if not calibration.valid:
        raise ValueError("视觉标定尚未完成。")
    matrix = np.asarray(calibration.pixel_per_robot, dtype=float)
    reference_pixel = np.asarray(calibration.reference_pixel, dtype=float)
    reference_robot = np.asarray(calibration.reference_robot[:2], dtype=float)
    # Move so that the target arrives at the reference pixel.
    delta_robot = np.linalg.solve(
        matrix, reference_pixel - np.array([pixel_x, pixel_y])
    )
    target = reference_robot + delta_robot
    return float(target[0]), float(target[1])


def pixel_to_robot_at(
    pixel_x: float,
    pixel_y: float,
    current_x: float,
    current_y: float,
    calibration: CalibrationData,
    offset: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Map a pixel seen at the CURRENT pose to robot XY.

    端点相机随臂一起平移，所以「目标 = 当前 XY + 像素位移换算出的位移」。
    pixel_to_robot 假设从标定观察位出发，本函数用于扫描途中任意位置。

    offset 是摄像头与夹爪的装配偏差修正（毫米），正值表示机械臂要多走一点。
    The offset compensates for camera-to-gripper assembly error; positive means
    the arm must travel further along that axis.
    """
    if not calibration.valid:
        raise ValueError("视觉标定尚未完成。")
    matrix = np.asarray(calibration.pixel_per_robot, dtype=float)
    reference_pixel = np.asarray(calibration.reference_pixel, dtype=float)
    delta = np.linalg.solve(matrix, reference_pixel - np.array([pixel_x, pixel_y]))
    return (
        float(current_x + delta[0] + offset[0]),
        float(current_y + delta[1] + offset[1]),
    )
