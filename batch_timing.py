"""In-process elapsed times, without parameter values or authentication data."""
from time import monotonic_ns
from functools import wraps


class Timings:
    def __init__(self):
        self.start = monotonic_ns()
        self.calls = {}

    def wrap(self, backend, fn):
        @wraps(fn)
        def timed(name, args):
            start = monotonic_ns()
            try:
                return fn(name, args)
            finally:
                key = backend + "." + name
                count, ns = self.calls.get(key, (0, 0))
                self.calls[key] = count + 1, ns + monotonic_ns() - start
        return timed

    def finish(self, result):
        total = monotonic_ns() - self.start
        result["server_ms"] = round(total / 1e6)
        result["timing"] = {k: {"count": n, "ms": round(ns / 1e6, 1)}
                            for k, (n, ns) in self.calls.items()}
        result["other_ms"] = round((total - sum(ns for _, ns in self.calls.values())) / 1e6, 1)
        return result
