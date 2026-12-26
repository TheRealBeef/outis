"""Raising waits: poll a page expression or a Python callable until it holds."""

import time


POLL_TIMEOUT = 10.0
POLL_INTERVAL = 0.1
_ANY = object()


def _pause(page, interval):
    if page is not None:
        page.wait_for_timeout(int(interval * 1000))
    else:
        time.sleep(interval)


def _poll_fail(what, timeout, last, message):
    head = message or "condition not met"
    raise AssertionError(f"{head} within {timeout:g}s: {what} (last: {last!r})")


def poll(page, js, arg=None, *, timeout=POLL_TIMEOUT, interval=POLL_INTERVAL, message=None):
    """Evaluate ``js`` until truthy; return the value, raise AssertionError on timeout.

    Uses page.evaluate in a loop: app CSP forbids wait_for_function's eval.
    """
    deadline = time.monotonic() + timeout
    while True:
        value = page.evaluate(js, arg)
        if value:
            return value
        if time.monotonic() >= deadline:
            _poll_fail(" ".join(str(js).split())[:300], timeout, value, message)
        _pause(page, interval)


def poll_py(page, fn, want=_ANY, *, timeout=POLL_TIMEOUT, interval=POLL_INTERVAL, message=None):
    """Call ``fn()`` until truthy (or ``== want``); return the value, raise on timeout.

    ``page`` may be None (plain sleep between calls).
    """
    deadline = time.monotonic() + timeout
    while True:
        value = fn()
        if (value == want) if want is not _ANY else value:
            return value
        if time.monotonic() >= deadline:
            what = getattr(fn, "__name__", "fn") + ("" if want is _ANY else f" == {want!r}")
            _poll_fail(what, timeout, value, message)
        _pause(page, interval)
