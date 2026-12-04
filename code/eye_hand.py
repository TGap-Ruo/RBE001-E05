"""Map an end-effector camera's pixels to robot XY. / 将末端相机像素映射到机器人 XY。"""

import numpy as np  # Arrays and linear equations. / 数组与线性方程计算。


# Two independent XY displacements identify a local 2x2 pixel-motion matrix.
# 两个独立 XY 位移确定局部 2×2 像素运动矩阵。
def solve(samples, camera, size, image_space, tool):
    """Fit a mapping from three same-height [X,Y,Z,u,v] samples. / 用三个同高度采样点拟合映射。"""
    a = np.asarray(samples, dtype=float)  # Each row pairs a robot pose with the stationary marker's pixel. / 每行配对机器人位置与静止标记像素。
    if a.shape != (3, 5) or not np.isfinite(a).all():  # Reject incomplete or non-finite measurements. / 拒绝不完整或非有限测量值。
        raise ValueError("Need three finite [X,Y,Z,u,v] samples")
    if np.ptp(a[:, 2]) > 0.5:  # Height changes alter the pixel scale; allow only 0.5 mm spread. / 高度改变会影响像素比例，只容许 0.5 毫米波动。
        raise ValueError("Observation Z must be the same for all three samples")
    robot_delta = (a[1:, :2] - a[0, :2]).T  # Columns contain the two XY moves relative to the first pose. / 两列分别为相对首个位置的两次 XY 位移。
    pixel_delta = (a[1:, 3:] - a[0, 3:]).T  # Pair each move with the marker's pixel displacement. / 与标记的两次像素位移配对。
    if abs(np.linalg.det(robot_delta)) < 1e-6 or np.linalg.cond(robot_delta) > 30:  # Nearly parallel moves cannot identify two axes reliably. / 接近平行的位移无法可靠辨认两个方向。
        raise ValueError("Robot sample movements must be independent X/Y directions")
    matrix = pixel_delta @ np.linalg.inv(robot_delta)  # Solve pixel_delta = matrix @ robot_delta. / 解出机器人位移到像素位移的矩阵。
    scales = np.linalg.norm(matrix, axis=0)  # Pixels per millimetre along each robot axis. / 机器人各轴每毫米对应的像素位移长度。
    # Reject a singular, unstable or implausibly scaled fit. / 拒绝不可逆、不稳定或比例不合理的拟合。
    if (
        abs(np.linalg.det(matrix)) < 0.01
        or np.linalg.cond(matrix) > 30
        or not ((scales >= 0.15) & (scales <= 30)).all()
    ):
        raise ValueError(
            "Unreliable mapping: check sample pairing, spacing and target visibility"
        )
    return {
        "valid": True,  # A mathematical fit exists. / 已得到数学拟合。
        "validated": False,  # Physical independent checks have NOT passed yet. / 尚未通过实机独立验证。
        "matrix": matrix.tolist(),  # Store JSON-compatible rows. / 保存为 JSON 可记录的行列表。
        "reference_robot": a[0, :3].tolist(),  # Observation pose in millimetres. / 毫米单位的观察位。
        "reference_pixel": a[0, 3:].tolist(),  # Pixel aligned with the tool at that pose. / 该观察位与工具对准的像素。
        "camera": camera,  # Tie the fit to the selected camera. / 将拟合绑定到所选相机。
        "size": list(size),  # Tie it to the actual image resolution. / 绑定实际图像分辨率。
        "image_space": image_space,  # Raw and corrected pixels cannot be mixed. / 原始与校正像素不能混用。
        "tool": tool,  # A different tool can have a different offset. / 不同末端可能有不同偏移。
        "checks": [],  # Collect independent measured checks later. / 后续收集独立实测验证。
    }


def compatible(model, camera, size, image_space, tool):
    """Reject a fit made for a different setup. / 拒绝与当前配置不一致的映射。"""
    if not model.get("valid"):  # Camera/tool changes can explicitly invalidate a saved fit. / 更换相机或末端会使已保存映射失效。
        raise ValueError("Eye-in-hand mapping is invalid; repeat calibration")
    if (model["camera"], model["size"], model["image_space"], model["tool"]) != (  # Compare all setup identifiers together. / 同时比较全部配置标识。
        camera,
        list(size),
        image_space,
        tool,
    ):
        raise ValueError(
            "Camera, resolution, image space or tool changed; repeat calibration"
        )


# Eye-in-hand uses reference pixel MINUS target pixel because the camera moves.
# 末端相机随机器人移动，因此这里是基准像素减目标像素。
def transform(model, u, v):
    """Convert a target pixel at the observation pose to robot XY. / 将观察位中的目标像素换算为机器人 XY。"""
    if not model.get("valid") or not np.isfinite([u, v]).all():  # Do not compute from invalid inputs. / 不用无效输入计算。
        raise ValueError("Invalid calibration or pixel coordinate")
    # Move the camera so the target reaches the reference pixel. / 移动相机，让目标落到基准像素上。
    delta = np.linalg.solve(
        np.asarray(model["matrix"]), np.asarray(model["reference_pixel"]) - [u, v]
    )
    target = np.asarray(model["reference_robot"][:2]) + delta  # Add the displacement to the observation XY. / 将位移加到观察位 XY。
    return tuple(map(float, target))  # Return ordinary Python numbers, not a movement command. / 返回普通数值，不发送运动指令。


def require_observation_pose(model, xyz):
    """Require the camera to be back at its measured observation pose. / 要求相机回到实测观察位。"""
    # A different view cannot use the same reference pixel unchanged. / 观察位改变后不能直接沿用同一基准像素。
    if (
        not np.isfinite(xyz).all()
        or np.max(np.abs(np.asarray(xyz) - model["reference_robot"])) > 0.5
    ):
        raise ValueError(
            "Return to the calibrated observation pose before identifying a target"
        )


# Validate with independently measured points, not the points used for fitting.
# 用独立实测点验证，不能用拟合样本冒充独立验证。
def check(model, u, v, measured_x, measured_y, tolerance=2):
    """Compare predicted XY with a manually measured check point. / 将预测 XY 与手动实测验证点比较。"""
    values = [u, v, measured_x, measured_y]  # Both the image and robot measurements are required. / 同时需要图像与机器人测量值。
    if not np.isfinite(values).all():  # Reject NaN and infinity. / 拒绝非数值与无穷大。
        raise ValueError("Check coordinates must be finite")
    xy = transform(model, u, v)  # Predict where the tool should align. / 预测工具应对准的位置。
    error = float(np.linalg.norm(np.array(xy) - [measured_x, measured_y]))  # Euclidean XY error in millimetres. / 毫米单位的平面距离误差。
    if error > tolerance:  # A failed check revokes earlier approval. / 验证失败会撤销此前通过状态。
        model["checks"] = []  # Discard the previous passing checks. / 清空此前通过的验证。
        model["validated"] = False  # Automatic execution must remain blocked. / 自动执行应保持禁止。
    elif all(np.hypot(u - p["u"], v - p["v"]) >= 20 for p in model["checks"]):  # Repeating the same point must not count twice. / 同一点重复验证不能算两次。
        if np.linalg.norm(np.array([u, v]) - model["reference_pixel"]) < 20:  # Avoid simply reusing the reference target. / 避免直接重用基准目标。
            raise ValueError("Use a new check position away from the reference target")
        model["checks"].append(  # Store evidence for this distinct point. / 保存此独立位置的验证记录。
            {"u": u, "v": v, "x": measured_x, "y": measured_y, "error_mm": error}
        )
        model["validated"] = len(model["checks"]) >= 2  # Two passing locations are needed. / 需要两个位置通过。
    return error  # Show the measured error to the operator. / 向操作者显示实测误差。
