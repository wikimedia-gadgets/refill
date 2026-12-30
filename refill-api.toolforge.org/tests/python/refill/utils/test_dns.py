import time
import unittest
from threading import Event
from unittest.mock import patch

from refill.utils import dns


class TestFreezeRegression(unittest.TestCase):
    def test_stalled_lookup_returns_before_resolver(self):
        release = Event()
        entered = Event()

        def lookup(*args, **kwargs):
            entered.set()
            release.wait(2)
            return []

        with patch.object(dns.socket, "getaddrinfo", side_effect=lookup):
            try:
                with self.assertRaises(TimeoutError):
                    dns.resolve("example.org", 443, time.monotonic() + 0.1)
                self.assertTrue(entered.is_set())
            finally:
                release.set()

    def test_saturated_pool_does_not_start_lookup(self):
        from threading import BoundedSemaphore

        with patch.object(dns, "_slots", BoundedSemaphore(1)):
            dns._slots.acquire()
            with patch.object(dns.socket, "getaddrinfo") as lookup:
                with self.assertRaises(TimeoutError):
                    dns.resolve("example.org", 443, time.monotonic() + 0.02)
                lookup.assert_not_called()
            dns._slots.release()

    def test_slot_released_after_resolver_error(self):
        from threading import BoundedSemaphore

        with patch.object(dns, "_slots", BoundedSemaphore(1)):
            with patch.object(
                dns.socket, "getaddrinfo", side_effect=OSError("offline")
            ):
                with self.assertRaises(OSError):
                    dns.resolve("example.org", 443, time.monotonic() + 1)
            with patch.object(dns.socket, "getaddrinfo", return_value=[]):
                self.assertEqual(
                    dns.resolve("example.org", 443, time.monotonic() + 1), []
                )

    def test_result_available_after_deadline_is_rejected(self):
        class ImmediateThread:
            def __init__(self, *, target, **kwargs):
                self.target = target

            def start(self):
                self.target()

        with (
            patch.object(dns.socket, "getaddrinfo", return_value=[]),
            patch.object(dns, "Thread", ImmediateThread),
            patch.object(dns.time, "monotonic", return_value=0) as clock,
        ):

            def late_result(*args, **kwargs):
                clock.return_value = 2
                return []

            with patch.object(dns.Future, "result", side_effect=late_result):
                with self.assertRaises(TimeoutError):
                    dns.resolve("example.org", 443, 1)

    def test_delayed_thread_never_starts_expired_lookup(self):
        with (
            patch.object(dns.time, "monotonic", return_value=0) as clock,
            patch.object(dns.socket, "getaddrinfo") as lookup,
        ):

            class DelayedThread:
                def __init__(self, *, target, **kwargs):
                    self.target = target

                def start(self):
                    clock.return_value = 2
                    self.target()

            with patch.object(dns, "Thread", DelayedThread):
                with self.assertRaises(TimeoutError):
                    dns.resolve("example.org", 443, 1)
            lookup.assert_not_called()
