"""Prevent circle-only wording from returning to shape-independent UI messages. / 防止通用界面消息重新限定为圆形。"""
import ast
import inspect
import re
import string
import unittest

from xiaoy_robot import calibration,i18n,main_window


class WordingTests(unittest.TestCase):
    def test_catalog_has_unique_keys_without_shadow_overrides(self):
        """Keep one authoritative entry per message. / 每条消息只保留一个正式条目。"""
        tree=ast.parse(inspect.getsource(i18n))
        dictionary=next(node.value for node in tree.body if isinstance(node,ast.AnnAssign))
        keys=[ast.literal_eval(key) for key in dictionary.keys]
        self.assertEqual(len(keys),len(set(keys)))
        self.assertNotIn('ENGLISH.update',inspect.getsource(i18n))

    def test_generic_translations_do_not_claim_circle(self):
        """Only explicitly circular controls may mention circles. / 仅明确针对圆形的控件可以提到圆形。"""
        for chinese,english in i18n.ENGLISH.items():
            if re.search(r'circl|circular',english,re.I):
                self.assertIn('圆',chinese,(chinese,english))

    def test_translation_placeholders_match(self):
        """Preserve counts, positions and error placeholders. / 保留数量、坐标和错误占位符。"""
        parser=string.Formatter()
        for chinese,english in i18n.ENGLISH.items():
            left={field for _,field,_,_ in parser.parse(chinese) if field}
            right={field for _,field,_,_ in parser.parse(english) if field}
            self.assertEqual(left,right,chinese)

    def test_scale_error_is_shape_neutral_and_translated(self):
        """Exercise the actual failure path, not just the lookup table. / 检查真实失败路径，而不仅是翻译表。"""
        Sample=calibration.CalibrationSample
        with self.assertRaises(ValueError) as failure:
            calibration.solve_calibration(Sample(0,205,320,240),Sample(10,205,10000,240),Sample(0,215,320,10000),100,(1280,720))
        message=str(failure.exception)
        self.assertIn('同一个所选物块',message)
        english=i18n.translate('en',message)
        self.assertIn('same selected block',english)
        self.assertIsNone(re.search('[\u4e00-\u9fff]',english))

    def test_calibration_intro_explains_both_shapes_and_one_marker(self):
        """Keep the classroom sampling instructions explicit in both languages. / 双语标定说明都应明确形状与同一标记要求。"""
        source=inspect.getsource(main_window.MainWindow._build_calibration_tab)
        for phrase in ('A circle or a square','only one marker','Do not switch shapes midway','圆形、正方形都可以','同一个固定不动的物块','不变'):
            self.assertIn(phrase,source)
        self.assertNotIn('红色圆块',source)

    def test_ui_translates_the_calibration_failure_reason(self):
        """Translate the nested reason as well as the error heading. / 错误标题与内部原因都需要翻译。"""
        source=inspect.getsource(main_window.MainWindow.capture_y_and_solve)
        self.assertIn('error=self._t(str(exc))',source)
