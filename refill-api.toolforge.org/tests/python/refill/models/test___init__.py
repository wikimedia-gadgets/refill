import unittest

from refill.models import Citation, Context
from refill.models.citation import Citation as CitationImpl
from refill.models.context import Context as ContextImpl


class TestModelExports(unittest.TestCase):
    def test_public_models_are_reexported(self):
        self.assertIs(Citation, CitationImpl)
        self.assertIs(Context, ContextImpl)
