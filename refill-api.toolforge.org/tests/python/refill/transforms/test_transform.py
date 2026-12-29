import unittest

from refill.transforms.transform import Transform


class TestTransform(unittest.TestCase):
    def test_base_transform_is_abstract(self):
        with self.assertRaises(TypeError):
            Transform()
