"""9×6 内角点棋盘格内参标定。Camera intrinsics, separate from robot coordinates."""

import hashlib
import cv2
import numpy as np
from common import DATA, read, write, save_image, invalidate_calibration, tr, shortcut_key
from camera import open_selected, choose

PATTERN = (9, 6)  # Inner corners, therefore 10 by 7 printed squares.
SQUARE_MM = 25.0


def corners(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    ok, points = cv2.findChessboardCornersSB(
        gray, PATTERN, cv2.CALIB_CB_NORMALIZE_IMAGE
    )
    return points if ok else None


# Generate 54 planar inner corners in millimetres, not 70 square centers.
# 生成 54 个共面内角点的毫米坐标，不是 70 个格子中心。
def object_points(square_mm=SQUARE_MM):
    if not np.isfinite(square_mm) or square_mm <= 0:
        raise ValueError("Square size must be positive millimetres")
    points = np.zeros((54, 3), np.float32)
    points[:, :2] = np.mgrid[0:9, 0:6].T.reshape(-1, 2) * square_mm
    return points


# Fit the lens model from diverse views; reprojection RMS is measured in pixels.
# 用不同视角拟合镜头模型；重投影 RMS 的单位是像素。
def solve(image_points, size, square_mm=SQUARE_MM):
    if len(image_points) < 12:
        raise ValueError(
            tr(
                "至少采集 12 张不同姿态的清晰棋盘格。",
                "Capture at least 12 sharp views at different board poses.",
            )
        )
    arrays = [np.asarray(p, np.float32).reshape(54, 1, 2) for p in image_points]
    if not all(np.isfinite(p).all() for p in arrays):
        raise ValueError("Non-finite image point")
    # Repeated identical images do not constrain a camera model sufficiently.
    descriptors = np.array(
        [np.r_[p[:, 0, :].mean(axis=0), np.ptp(p[:, 0, :], axis=0)] for p in arrays]
    )
    if len(np.unique(np.round(descriptors, 1), axis=0)) < 8:
        raise ValueError(
            tr(
                "姿态重复过多，请改变棋盘格的位置、距离和倾斜角。",
                "Too many repeated views: vary position, distance and tilt.",
            )
        )
    objects = [object_points(square_mm) for _ in arrays]
    rms, K, dist, rvecs, tvecs = cv2.calibrateCamera(
        objects, arrays, tuple(size), None, None
    )
    errors = []
    for obj, p, r, t in zip(objects, arrays, rvecs, tvecs):
        projected, _ = cv2.projectPoints(obj, r, t, K, dist)
        errors.append(float(np.sqrt(np.mean(np.sum((p - projected) ** 2, axis=2)))))
    if not np.isfinite(K).all() or not np.isfinite(dist).all() or rms > 1.0:
        raise ValueError(
            tr(
                "重投影误差过大；删除模糊/反光照片，重新采集。",
                "Reprojection error too large; recapture blurred or reflective views.",
            )
        )
    return {
        "valid": True,
        "matrix": K.tolist(),
        "distortion": dist.tolist(),
        "size": list(size),
        "square_mm": square_mm,
        "pattern": list(PATTERN),
        "rms_px": float(rms),
        "per_view_px": errors,
    }


def capture(cfg):
    print(
        tr(
            "棋盘格：9×6 内角点，25 mm 方格。不要用屏幕上未知尺寸的图片代替打印板。",
            "Board: 9x6 inner corners, 25 mm squares. Use a printed board at its actual size.",
        )
    )
    print(
        tr(
            "窗口 S 采集，F 计算，C 换相机并清空本轮样本，Q 退出。",
            "S captures, F fits, C changes camera and clears this session, Q exits.",
        )
    )
    cap = open_selected(cfg)
    samples = []
    size = None
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError("No camera frame")
            now = (frame.shape[1], frame.shape[0])
            if size is not None and size != now:
                raise ValueError(
                    "Resolution changed during calibration; restart capture"
                )
            points = corners(frame)
            view = frame.copy()
            if points is not None:
                cv2.drawChessboardCorners(view, PATTERN, points, True)
            cv2.putText(
                view,
                f"{len(samples)} views | S capture | F fit | C camera | Q quit",
                (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (0, 0, 255),
                2,
            )
            cv2.imshow("Camera calibration", view)
            key = shortcut_key(cv2.waitKey(30))
            if key == ord("q"):
                break
            if key == ord("c"):
                cap.release()
                cv2.destroyAllWindows()
                cfg = choose(cfg)
                samples = []
                size = None
                cap = open_selected(cfg)
            if key == ord("s"):
                if points is None:
                    print(
                        tr(
                            "未找到全部 54 个角点，未保存。",
                            "All 54 corners not found; not saved.",
                        )
                    )
                    continue
                if any(
                    np.mean(np.linalg.norm(p - points, axis=2)) < 5 for p in samples
                ):
                    print(
                        tr(
                            "与已有照片太相似，请移动或倾斜棋盘格。",
                            "View too similar; move or tilt the board.",
                        )
                    )
                    continue
                size = now
                samples.append(points.copy())
                save_image(DATA / "board_views" / f"view-{len(samples):02}.png", frame)
            if key == ord("f"):
                try:
                    result = solve(samples, size)
                    result["camera"] = cfg["camera"]
                    invalidate_calibration(
                        "New camera intrinsics: repeat eye-in-hand calibration."
                    )
                    write(DATA / "intrinsics.json", result)
                    print(
                        tr(
                            "内参已保存，RMS（像素）：",
                            "Intrinsics saved; RMS (pixels):",
                        ),
                        result["rms_px"],
                    )
                    break
                except ValueError as error:
                    print(error)
    finally:
        cap.release()
        cv2.destroyAllWindows()


def model_for(cfg):
    # Classroom exercises use raw images unless explicitly configured otherwise.
    # 课堂默认使用原始画面；只有明确启用时才采用旧的内参校正。
    if not cfg.get("use_intrinsics", False):
        return None
    file = DATA / "intrinsics.json"
    if not file.exists():
        return None
    model = read(file)
    if not model.get("valid") or model.get("camera") != cfg["camera"]:
        return None
    return model


def image_space(cfg):
    model = model_for(cfg)
    if model is None:
        return "raw"
    # Fingerprint locks the robot mapping to exactly the same undistortion model.
    import json

    return (
        "undistorted:"
        + hashlib.sha256(json.dumps(model, sort_keys=True).encode()).hexdigest()
    )


# Undistortion uses compatible intrinsics; robot XY mapping is a separate model.
# 去畸变使用匹配的内参；机器人 XY 映射是另一层模型。
def correct(frame, cfg):
    model = model_for(cfg)
    if model is None:
        return frame
    if [frame.shape[1], frame.shape[0]] != model["size"]:
        raise ValueError(
            tr(
                "分辨率与内参不一致，请重新标定。",
                "Resolution differs from intrinsics; recalibrate.",
            )
        )
    return cv2.undistort(
        frame, np.array(model["matrix"]), np.array(model["distortion"])
    )
