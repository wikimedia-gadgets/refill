import unittest

from refill.dataparsers import DefaultChain


class TestParserChain(unittest.TestCase):
    def test_chain_downloads_before_parsing_title(self):
        names = [type(parser).__name__ for parser in DefaultChain]
        self.assertLess(names.index("ParseURL"), names.index("Download"))
        self.assertLess(names.index("Download"), names.index("Title"))
        self.assertLess(names.index("DOI"), names.index("RIS"))
