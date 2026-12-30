"""Bound system resolver waiting without pretending to cancel libc calls."""

import socket
import time
from concurrent.futures import Future
from threading import BoundedSemaphore, Thread

MAX_RESOLVERS = 10
_slots = BoundedSemaphore(MAX_RESOLVERS)


def resolve(host, port, deadline):
    slots = _slots
    remaining = deadline - time.monotonic()
    if remaining <= 0 or not slots.acquire(timeout=remaining):
        raise TimeoutError("Citation DNS deadline exceeded")
    if time.monotonic() >= deadline:
        slots.release()
        raise TimeoutError("Citation DNS deadline exceeded")
    result = Future()

    def lookup():
        try:
            if time.monotonic() >= deadline:
                raise TimeoutError("Citation DNS deadline exceeded")
            addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            if time.monotonic() >= deadline:
                raise TimeoutError("Citation DNS deadline exceeded")
            result.set_result(addresses)
        except BaseException as error:
            result.set_exception(error)
        finally:
            slots.release()

    try:
        Thread(target=lookup, daemon=True, name="citation-dns").start()
    except BaseException:
        slots.release()
        raise
    addresses = result.result(timeout=max(0, deadline - time.monotonic()))
    if time.monotonic() >= deadline:
        raise TimeoutError("Citation DNS deadline exceeded")
    return addresses
