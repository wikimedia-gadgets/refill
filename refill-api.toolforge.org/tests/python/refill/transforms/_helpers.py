import unittest

from refill.models import Context


class ContextTestCase(unittest.TestCase):
    def setUp(self):
        self.context = Context()
        self.addCleanup(self.context.executor.shutdown, wait=True)

    def apply(self, transform, text):
        self.context.transforms = [transform]
        self.context.applyTransforms(text)
        return str(self.context.wikicode)
