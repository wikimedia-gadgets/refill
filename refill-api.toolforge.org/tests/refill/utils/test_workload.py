import unittest
from unittest.mock import patch

import mwparserfromhell
from refill.utils.workload import WorkloadLimitError, check_work_items


class TestFreezeRegression(unittest.TestCase):
    def test_named_uses_and_empty_refs_count_toward_limit(self):
        with patch("refill.utils.workload.MAX_WORK_ITEMS", 2):
            check_work_items(mwparserfromhell.parse('<ref name="a"/><ref></ref>'))
            with self.assertRaises(WorkloadLimitError):
                check_work_items(
                    mwparserfromhell.parse('<ref name="a"/><ref></ref><ref>A</ref>')
                )
