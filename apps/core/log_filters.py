"""
Logging filters.
"""
import logging
import threading
import time


class HourlyLimit(logging.Filter):
    """Let a few records per hour through in each worker, so that no request
    repeated by a stranger can fill the admins' inbox or use up the SMTP quota.
    Kept in memory: it also works when the error is about Redis."""

    def __init__(self, limit=5):
        super().__init__()
        self.limit = limit
        self.lock = threading.Lock()
        self.sent = []

    def filter(self, record):
        with self.lock:
            now = time.monotonic()
            self.sent = [t for t in self.sent if now - t < 3600]
            if len(self.sent) >= self.limit:
                return False
            self.sent.append(now)
            return True
