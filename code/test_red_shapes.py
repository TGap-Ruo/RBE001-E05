"""Offline tests; these do not validate camera or robot operation. / 离线测试不证明相机或实机运行效果。"""
import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path
import cv2
import numpy as np
from red_shapes import detect
from common import ROOT


class RedShapeTests(unittest.TestCase):
    """Check the teaching detector without opening a device. / 不打开设备，检查教学识别器。"""

    def scene(self, shape, color=(0, 0, 190)):
        """Draw one synthetic object. / 绘制一个合成物体。"""
        frame = np.full((480, 640, 3), 245, np.uint8)
        if shape == 'circle':
            cv2.circle(frame, (320, 240), 55, color, -1)
        elif shape == 'square':
            cv2.rectangle(frame, (265, 185), (375, 295), color, -1)
        elif shape == 'long':
            cv2.rectangle(frame, (180, 220), (440, 260), color, -1)
        elif shape == 'triangle':
            cv2.fillPoly(frame, [np.array([[250, 300], [390, 300], [320, 180]])], color)
        return frame

    def test_shapes(self):
        """Accept circles and squares only. / 只接受圆形与正方形。"""
        for shape in ('circle', 'square'):
            found, _ = detect(self.scene(shape), {})
            self.assertEqual([t['shape'] for t in found], [shape])
            np.testing.assert_allclose([found[0]['u'], found[0]['v']], [320, 240], atol=1)

    def test_reject_unsupported_and_nonred(self):
        """Reject empty, elongated, triangular and non-red inputs. / 排除空场景、长条、三角及非红色。"""
        for shape in ('blank', 'long', 'triangle'):
            self.assertEqual(detect(self.scene(shape), {})[0], [])
        for color in ((0, 190, 0), (190, 0, 0), (130, 130, 130)):
            self.assertEqual(detect(self.scene('square', color), {})[0], [])

    def test_rotated_squares(self):
        """Rotation in the image plane should preserve the square label. / 平面内旋转后仍应识别正方形。"""
        for angle in (15, 30, 45, 70):
            matrix = cv2.getRotationMatrix2D((320, 240), angle, 1)
            image = cv2.warpAffine(self.scene('square'), matrix, (640, 480), borderValue=(245, 245, 245))
            self.assertEqual([t['shape'] for t in detect(image, {})[0]], ['square'])

    def test_both_red_hue_ends(self):
        """Red crosses both ends of OpenCV hue. / 红色横跨 OpenCV 色相两端。"""
        for hue in (0, 5, 175, 179):
            color = cv2.cvtColor(np.uint8([[[hue, 160, 190]]]), cv2.COLOR_HSV2BGR)[0, 0]
            self.assertEqual(len(detect(self.scene('circle', tuple(map(int, color))), {})[0]), 1)

    def test_actual_reference_and_brightness(self):
        """Check the supplied photo and modest brightness changes. / 检查提供的实拍图及适度亮度变化。"""
        image = cv2.imdecode(np.fromfile(str(ROOT/'data/reference/red_blocks.png'), dtype=np.uint8), 1)
        for gain in (0.65, 0.85, 1.0, 1.15):
            variant = np.clip(image.astype(float)*gain, 0, 255).astype(np.uint8)
            found, _ = detect(variant, {})
            self.assertEqual([t['shape'] for t in found], ['square', 'circle'], gain)

    def test_offline_mapping_has_no_hardware(self):
        """Demo output cannot depend on a camera or serial connection. / 演示不能依赖相机或串口连接。"""
        from offline_mapping import generate
        with tempfile.TemporaryDirectory() as directory:
            with patch('cv2.VideoCapture', side_effect=AssertionError('Camera opened')), patch('serial.Serial', side_effect=AssertionError('Serial opened')):
                result = generate(directory)
            self.assertFalse(result['physical_motion'])
            np.testing.assert_allclose(result['target_xy'], [20, 198.3333333333333])
            self.assertTrue((Path(directory)/'explanation.html').exists())

    def test_raw_images_ignore_old_intrinsics(self):
        """No hidden undistortion in the default lesson. / 默认课程不偷偷执行去畸变。"""
        from intrinsics import model_for
        self.assertIsNone(model_for({'camera': 0, 'use_intrinsics': False}))

    def test_tuning_saves_same_frame_and_two_settings(self):
        """Simulate GUI keys without opening a camera or window. / 模拟窗口按键，不打开真实相机或窗口。"""
        import vision
        from unittest.mock import MagicMock
        from contextlib import ExitStack
        cfg={'camera':2,'width':640,'height':480,'red_hue_width':12,'red_s_min':55}
        cap=MagicMock();cap.read.return_value=(True,self.scene('circle'))
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            stack.enter_context(patch.object(vision,'DATA',Path(directory)))
            stack.enter_context(patch.object(vision,'settings',return_value=cfg.copy()))
            stack.enter_context(patch.object(vision,'open_selected',return_value=cap))
            saved=stack.enter_context(patch.object(vision,'save_settings'))
            trackbars=stack.enter_context(patch('cv2.createTrackbar'))
            for name in ('namedWindow','setTrackbarMin','imshow','destroyAllWindows'):
                stack.enter_context(patch('cv2.'+name))
            stack.enter_context(patch('cv2.getTrackbarPos',side_effect=lambda name,window:14 if name=='Red tolerance' else 60))
            stack.enter_context(patch('cv2.waitKey',side_effect=[ord('S'),ord('Q')]))
            vision.preview('tune')
            self.assertEqual(trackbars.call_count,2)
            self.assertEqual(saved.call_args.args[0]['red_hue_width'],14)
            self.assertEqual(saved.call_args.args[0]['red_s_min'],60)
            self.assertEqual({p.name for p in Path(directory).glob('*.png')},{'frame.png','mask.png','detection.png'})
            cap.release.assert_called_once()


if __name__ == '__main__':
    unittest.main()
