import unittest
from unittest.mock import Mock, patch

from refill.models import Context


class TestProgressPayload(unittest.TestCase):
    def test_throttling_preserves_full_snapshot(self):
        context = Context()
        self.addCleanup(context.executor.shutdown)
        task = Mock()
        context.attachTask(task)
        context.origWikicode = "original"
        with patch("refill.models.context.monotonic", side_effect=[0, 1, 2]):
            context._updateState(force=True)
            context._updateState()
            context._updateState()
        self.assertEqual(task.update_state.call_count, 2)
        self.assertEqual(
            task.update_state.call_args.kwargs["meta"]["origWikicode"], "original"
        )
        self.assertIn("markedWikicode", task.update_state.call_args.kwargs["meta"])
