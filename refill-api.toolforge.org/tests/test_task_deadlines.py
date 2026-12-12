import unittest

import celeryconfig


class TestFreezeRegression(unittest.TestCase):
    def test_task_deadlines(self):
        assert 360 < celeryconfig.task_soft_time_limit < celeryconfig.task_time_limit
        assert celeryconfig.task_track_started is True
