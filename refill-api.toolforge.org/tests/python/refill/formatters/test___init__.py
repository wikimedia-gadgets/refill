import unittest

from refill.formatters import CiteTemplate, Plainlink
from refill.formatters.citetemplate import CiteTemplate as CiteTemplateImpl
from refill.formatters.plainlink import Plainlink as PlainlinkImpl


class TestFormatterExports(unittest.TestCase):
    def test_public_formatters_are_reexported(self):
        self.assertIs(CiteTemplate, CiteTemplateImpl)
        self.assertIs(Plainlink, PlainlinkImpl)
