import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from celery.signals import heartbeat_sent
from refill import heartbeat


class TestHeartbeat(unittest.TestCase):
    def test_celery_heartbeat_creates_and_refreshes_the_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "heartbeat"
            with patch.object(heartbeat, "HEARTBEAT_FILE", path):
                heartbeat_sent.send(sender=None)
                self.assertTrue(path.exists())
                os.utime(path, (0, 0))
                heartbeat_sent.send(sender=None)
                self.assertGreater(path.stat().st_mtime, 0)
