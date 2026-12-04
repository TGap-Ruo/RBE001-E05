"""Check selection and safe result naming without loading neural networks."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import yolo_models as m


class ModelChoiceTests(unittest.TestCase):
    def test_letters_numbers_and_case(self):
        for number, size in zip('1234', 'smlx'):
            for value in [number, size, size.upper(), ' '+size+' ']:
                self.assertEqual(m.normalize_size(value), size)

    def test_invalid(self):
        for value in ['', '5', '0', '../other.pt', 'n', None]:
            with self.assertRaises(ValueError):
                m.normalize_size(value)

    def test_default(self):
        with patch('builtins.input', return_value=''), patch('builtins.print'):
            self.assertEqual(m.choose_size(), 's')

    def test_cancel(self):
        with patch('builtins.input', return_value='Q'), patch('builtins.print'):
            self.assertIsNone(m.choose_size())

    def test_invalid_then_valid(self):
        with patch('builtins.input', side_effect=['oops', '3']), patch('builtins.print'):
            self.assertEqual(m.choose_size(), 'l')

    def test_missing_model_does_not_download(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(m, 'ROOT', Path(temp)):
            with self.assertRaises(FileNotFoundError):
                m.weights_path('x')

    def test_four_bundled_sizes(self):
        self.assertEqual(list(m.MODELS), list('smlx'))
        for size, meta in m.MODELS.items():
            self.assertEqual(m.weights_path(size).stat().st_size, meta['bytes'])

    def test_saved_runs_are_distinct(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(m, 'datetime') as clock:
                clock.now.return_value.strftime.return_value = 'same_time'
                a = m.new_run_folder(root, 'comparison')
                b = m.new_run_folder(root, 'comparison')
            self.assertNotEqual(a, b)
            self.assertTrue(a.is_dir() and b.is_dir())


if __name__ == '__main__':
    unittest.main()
