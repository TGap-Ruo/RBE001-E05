import json
import tempfile
import unittest
from pathlib import Path

from xiaoy_robot.config import AppSettings


class ConfigTests(unittest.TestCase):
    def test_new_defaults_match_requested_detection_profile(self):
        settings = AppSettings()
        self.assertEqual(settings.vision.min_radius_px, 50)
        self.assertEqual(settings.vision.max_radius_px, 500)
        self.assertEqual(settings.vision.circularity, 0.9)
        self.assertEqual(settings.vision.red_sat_min, 50)
        self.assertEqual(settings.motion.max_blocks, 2)

    def test_repairs_impossible_saved_radius_range(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(
                json.dumps({"vision": {"min_radius_px": 10, "max_radius_px": 5}}),
                encoding="utf-8",
            )
            settings = AppSettings.load(path)
            self.assertEqual(settings.vision.min_radius_px, 50)
            self.assertEqual(settings.vision.max_radius_px, 500)
            self.assertEqual(settings.vision.circularity, 0.9)
            self.assertEqual(settings.vision.red_sat_min, 50)
            self.assertEqual(settings.motion.max_blocks, 2)

    def test_schema_two_preserves_custom_values(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "vision": {
                            "min_radius_px": 60,
                            "max_radius_px": 400,
                            "circularity": 0.92,
                            "red_sat_min": 45,
                        },
                        "motion": {"max_blocks": 4},
                    }
                ),
                encoding="utf-8",
            )
            settings = AppSettings.load(path)
            self.assertEqual(settings.vision.min_radius_px, 60)
            self.assertEqual(settings.vision.max_radius_px, 400)
            self.assertEqual(settings.motion.max_blocks, 4)


if __name__ == "__main__":
    unittest.main()
