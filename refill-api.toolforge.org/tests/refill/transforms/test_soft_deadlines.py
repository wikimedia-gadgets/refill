import unittest
from unittest.mock import Mock

from celery.exceptions import SoftTimeLimitExceeded
from refill.transforms import FillExternal, FillRef


class TestSoftDeadlines(unittest.TestCase):
    def test_collectors_propagate_worker_soft_timeout(self):
        for transform in (FillRef(Mock()), FillExternal(Mock())):
            future = Mock()
            future.result.side_effect = SoftTimeLimitExceeded()
            with self.subTest(transform=type(transform).__name__):
                with self.assertRaises(SoftTimeLimitExceeded):
                    transform._collect(future, Mock())
