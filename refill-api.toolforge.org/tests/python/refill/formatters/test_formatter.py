import unittest

from refill.formatters.formatter import Formatter


class TestFormatter(unittest.TestCase):
    def test_formatter_base_is_abstract(self):
        with self.assertRaises(TypeError):
            Formatter()
