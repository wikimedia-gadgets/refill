import unittest
from unittest.mock import patch

from refill.models import Context


class TestFreezeRegression(unittest.TestCase):
    def test_date_format_cache_is_invalidated(self):
        context = Context()
        try:
            with patch.object(
                context, "_detectDateFormat", return_value="mdy"
            ) as detect:
                assert context.getDateFormat() == "mdy"
                assert context.getDateFormat() == "mdy"
                detect.assert_called_once()
                context.setPreferences({"dateFormat": {"en": "dmy"}})
                context.getDateFormat()
                assert detect.call_count == 2
                context.applyTransforms("text")
                context.getDateFormat()
                assert detect.call_count == 3
        finally:
            context.executor.shutdown()
