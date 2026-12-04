"""统一摄像头选择与采集。Shared camera selection for every vision exercise."""

import json
import platform
import subprocess
import sys
import time
import cv2
from common import ROOT, settings, save_settings, invalidate_calibration, tr, shortcut_key


# DirectShow exists only on Windows; macOS needs AVFoundation for the same index.
# DirectShow 只存在于 Windows；macOS 的同一编号需要用 AVFoundation 打开。
def backend():
    """Return the native camera API for this operating system. / 返回当前系统的原生相机接口。"""
    system = platform.system()  # Windows, Darwin or Linux. / Windows、Darwin 或 Linux。
    if system == "Windows":
        return cv2.CAP_DSHOW  # The backend used when the handouts were written. / 手册编写时使用的接口。
    if system == "Darwin":
        return cv2.CAP_AVFOUNDATION  # Required for a USB camera on macOS. / macOS 上打开 USB 相机需要它。
    return cv2.CAP_ANY  # Let OpenCV choose elsewhere. / 其它系统交给 OpenCV 选择。


def open_index(index):
    # Name the backend explicitly so an unusable index fails instead of hanging.
    # 显式指定接口，使不可用的编号直接失败而不是挂起。
    cap = cv2.VideoCapture(int(index), backend())
    if not cap.isOpened():
        cap.release()
        raise RuntimeError(
            tr(
                "无法打开摄像头，关闭占用它的其他程序后重试。",
                "Cannot open camera. Close other camera applications and retry.",
            )
        )
    return cap


def probe(index):
    """Run only in a child process: an unresponsive camera driver cannot freeze the menu."""
    try:
        cap = open_index(index)
        try:
            ok, frame = cap.read()
            return {
                "index": index,
                "ok": bool(ok),
                "size": [frame.shape[1], frame.shape[0]] if ok else None,
            }
        finally:
            cap.release()
    except Exception:
        return {"index": index, "ok": False}


# Probe each device with a timeout; never assume camera 0 is the USB camera.
# 逐个限时探测设备，不假设 0 号就是 USB 摄像头。
def discover(limit=10, timeout=3):
    """Probe indices 0..9 by default. DirectShow indices are not permanent device IDs."""
    found = []
    for index in range(limit):
        print(tr("正在探测摄像头", "Probing camera"), index, flush=True)
        try:
            result = subprocess.run(
                [sys.executable, str(ROOT / "code/camera.py"), str(index)],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            record = json.loads(result.stdout.strip().splitlines()[-1])
            if record.get("ok"):
                found.append(record)
        except (subprocess.TimeoutExpired, ValueError, IndexError):
            continue
    return found


# Camera or size changes invalidate calibration rather than silently reusing it.
# 相机或尺寸改变会使标定失效，不能偷偷继续使用旧矩阵。
def remember(cfg, index, size):
    changed = (cfg.get("camera"), cfg.get("width"), cfg.get("height")) != (index, *size)
    if changed:
        invalidate_calibration("Camera or resolution changed; recalibrate.")
    cfg.update(camera=int(index), width=int(size[0]), height=int(size[1]))
    save_settings(cfg)
    return cfg


def choose(cfg=None):
    """List available indices, show the real picture, and save only after pressing S."""
    cfg = cfg or settings()
    found = discover()
    print(tr("可用摄像头：", "Available cameras:"), found)
    print(
        tr(
            "输入编号预览；可输入列表外编号。窗口按 S 选用，N 换一个，Q 取消。",
            "Enter an index to preview (including unlisted indices). S selects, N switches, Q cancels.",
        )
    )
    while True:
        value = input(
            tr("摄像头编号（回车取消）：", "Camera index (Enter cancels): ")
        ).strip()
        if not value:
            return cfg
        try:
            index = int(value)
            if index < 0:
                raise ValueError("Index must be non-negative")
            cap = open_index(index)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg["width"])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg["height"])
            try:
                while True:
                    ok, frame = cap.read()
                    if not ok:
                        raise RuntimeError(
                            tr(
                                "无法取得画面，请更换编号。",
                                "No frame received; try another index.",
                            )
                        )
                    size = [frame.shape[1], frame.shape[0]]
                    cv2.putText(
                        frame,
                        f"Camera {index} | S: select | N: another | Q: cancel",
                        (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.65,
                        (0, 0, 255),
                        2,
                    )
                    cv2.imshow("Select camera", frame)
                    key = shortcut_key(cv2.waitKey(30))
                    if key == ord("s"):
                        remember(cfg, index, size)
                        print(
                            tr(
                                "已保存相机选择，可以继续图像实验。后续实机联调时，更换相机或安装位置后须重新做三点映射与验证。",
                                "Camera saved; continue the image exercise. For later robot integration, repeat three-point mapping and checks after changing the camera or its mount.",
                            )
                        )
                        return cfg
                    if key == ord("n"):
                        break
                    if key == ord("q"):
                        return cfg
            finally:
                cap.release()
                cv2.destroyAllWindows()
        except (ValueError, RuntimeError) as error:
            print(error)


def open_selected(cfg=None):
    cfg = cfg or settings()
    if cfg.get("camera") is None:
        cfg = choose(cfg)
    if cfg.get("camera") is None:
        raise ValueError(tr("尚未选择摄像头。", "No camera selected."))
    cap = open_index(cfg["camera"])
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg["width"])
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg["height"])
    return cap


# Capture a fresh frame and release the device even if acquisition fails.
# 采集新图像；即使采集失败也释放设备，避免占用相机。
def snapshot(cfg):
    cap = open_selected(cfg)
    try:
        deadline = time.monotonic() + 5
        for _ in range(15):
            ok, frame = cap.read()
            if time.monotonic() > deadline:
                break
        if not ok or frame is None:
            raise RuntimeError(tr("摄像头未返回画面。", "Camera returned no frame."))
        return frame
    finally:
        cap.release()


if __name__ == "__main__":
    print(json.dumps(probe(int(sys.argv[1]))))
