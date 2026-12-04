"""Shape selection and height regressions, without hardware. / 无硬件的形状选择与高度回归测试。"""
import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from xiaoy_robot.config import AppSettings, VisionSettings, MotionSettings
from xiaoy_robot.automation import make_pick_plan
from xiaoy_robot.vision import detect_targets, auto_tune_red, synthetic_scene


def scene(angle=0, color=(25,30,220)):
    """Place a red square beside a red circle. / 在红色圆形旁放一个红色正方形。"""
    frame=np.full((480,800,3),215,np.uint8)
    corners=cv2.boxPoints(((260,230),(130,130),angle)).astype(np.int32)
    cv2.fillConvexPoly(frame,corners,color)
    cv2.circle(frame,(600,230),65,color,-1)
    return frame


class ShapeTests(unittest.TestCase):
    def test_rotations_select_only_requested_shape(self):
        """Reject the other shape across rotations. / 在不同旋转角度下排除另一种形状。"""
        for angle in (0,15,30,45,75):
            for shape,x in (("square",260),("circle",600)):
                with self.subTest(angle=angle,shape=shape):
                    detections,_,_=detect_targets(scene(angle),VisionSettings(mode='red_'+shape))
                    self.assertEqual(len(detections),1)
                    self.assertEqual(detections[0].shape,shape)
                    self.assertAlmostEqual(detections[0].x,x,delta=2)
                    self.assertAlmostEqual(detections[0].y,230,delta=2)

    def test_glare_does_not_shift_square_center(self):
        """Use outer geometry rather than the bright hole. / 使用外轮廓，不被反光孔洞移动中心。"""
        frame=scene(20)
        cv2.circle(frame,(247,211),17,(255,255,255),-1)
        found,_,_=detect_targets(frame,VisionSettings(mode='red_square'))
        self.assertEqual(len(found),1)
        self.assertAlmostEqual(found[0].x,260,delta=2)

    def test_square_rejects_nonred_rectangle_triangle_and_clipping(self):
        """Reject unsupported objects instead of inventing a target. / 拒绝不支持的物体，不猜测目标。"""
        for kind in ('nonred','rectangle','triangle','clipped','empty'):
            with self.subTest(kind=kind):
                frame=np.full((400,600,3),210,np.uint8)
                if kind=='nonred': cv2.rectangle(frame,(150,130),(280,260),(220,20,20),-1)
                if kind=='rectangle': cv2.rectangle(frame,(120,130),(420,260),(20,20,220),-1)
                if kind=='triangle': cv2.fillConvexPoly(frame,np.array([[150,130],[290,130],[220,280]]),(20,20,220))
                if kind=='clipped': cv2.rectangle(frame,(0,100),(110,230),(20,20,220),-1)
                self.assertEqual(detect_targets(frame,VisionSettings(mode='red_square'))[0],[])

    def test_auto_tune_preserves_square_selection(self):
        """Fit pale red squares without selecting adjacent circles. / 针对浅红方块调参，不选择旁边的圆块。"""
        frame=scene(25,(185,185,210))
        original=VisionSettings(mode='red_square')
        fitted,count=auto_tune_red(frame,original)
        self.assertEqual(fitted.mode,'red_square')
        self.assertEqual(count,1)
        self.assertEqual(original.red_sat_min,50)
        self.assertEqual(detect_targets(frame,fitted)[0][0].shape,'square')
        self.assertEqual((fitted.min_radius_px,fitted.max_radius_px),(50,500))

    def test_square_tuning_rejects_circle_only(self):
        """No square means no tuning profile. / 没有方块时不产生调参结果。"""
        frame=np.full((400,600,3),210,np.uint8)
        cv2.circle(frame,(220,220),70,(20,20,220),-1)
        with self.assertRaises(ValueError): auto_tune_red(frame,VisionSettings(mode='red_square'))

    def test_size_limits_and_invalid_mode(self):
        """Respect configured size and reject unknown modes. / 遵守尺寸配置并拒绝未知模式。"""
        self.assertEqual(detect_targets(scene(),VisionSettings(mode='red_square',min_radius_px=90))[0],[])
        with self.assertRaises(ValueError): detect_targets(scene(),VisionSettings(mode='unknown'))

    def test_simulator_has_both_shapes(self):
        """Both selector choices yield a demonstration. / 两种选择都有模拟示例。"""
        for width,height in ((960,540),(1280,720)):
            frame=synthetic_scene(width,height)
            self.assertEqual(len(detect_targets(frame,VisionSettings())[0]),3)
            self.assertEqual(len(detect_targets(frame,VisionSettings(mode='red_square'))[0]),1)

    def test_instructor_photo(self):
        """Check the supplied real image if present. / 如实拍照片存在，则检查该照片。"""
        path=Path(__file__).resolve().parents[2]/'data/reference/red_blocks.png'
        if not path.exists(): self.skipTest('Classroom reference photograph not included')
        frame=cv2.imdecode(np.fromfile(path,np.uint8),cv2.IMREAD_COLOR)
        for shape in ('circle','square'):
            found,_,_=detect_targets(frame,VisionSettings(mode='red_'+shape))
            self.assertEqual(len(found),1,shape)
            self.assertEqual(found[0].shape,shape)

    def test_height_default_plan_and_persistence(self):
        """Use 15 mm by default but preserve saved measurements. / 默认15毫米，同时保留已保存的实测值。"""
        self.assertEqual(MotionSettings().block_height,15)
        plan=make_pick_plan(0,205,1,MotionSettings())
        self.assertIn('G1 Z-90.000 F60.000',plan.commands)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'settings.json'
            settings=AppSettings()
            settings.vision.mode='red_square'
            settings.motion.block_height=8
            settings.save(path)
            restored=AppSettings.load(path)
            self.assertEqual(restored.vision.mode,'red_square')
            self.assertEqual(restored.motion.block_height,8)
            path.write_text(json.dumps({'schema_version':2,'motion':{}}),encoding='utf-8')
            self.assertEqual(AppSettings.load(path).motion.block_height,15)
