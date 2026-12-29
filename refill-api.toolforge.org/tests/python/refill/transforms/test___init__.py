import unittest

from refill.transforms import FillExternal, FillRef, MergeRef
from refill.transforms.fillexternal import FillExternal as FillExternalImpl
from refill.transforms.fillref import FillRef as FillRefImpl
from refill.transforms.mergeref import MergeRef as MergeRefImpl


class TestTransformExports(unittest.TestCase):
    def test_public_transforms_are_reexported(self):
        self.assertIs(FillExternal, FillExternalImpl)
        self.assertIs(FillRef, FillRefImpl)
        self.assertIs(MergeRef, MergeRefImpl)
