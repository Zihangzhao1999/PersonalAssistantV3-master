from __future__ import annotations

import os
import unittest

from common import bus


class BusTests(unittest.TestCase):
    def setUp(self) -> None:
        self._original_env = {
            "REDIS_URL": os.getenv("REDIS_URL"),
            "PREFER_REDIS": os.getenv("PREFER_REDIS"),
        }
        bus.reset_bus(recreate=True)

    def tearDown(self) -> None:
        for key, value in self._original_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        bus.reset_bus(recreate=True)

    def test_reset_bus_recreates_singleton_from_current_env(self):
        os.environ.pop("REDIS_URL", None)
        os.environ["PREFER_REDIS"] = "false"
        first = bus.reset_bus(recreate=True)

        os.environ["REDIS_URL"] = "redis://127.0.0.1:6379/15"
        os.environ["PREFER_REDIS"] = "true"
        second = bus.reset_bus(recreate=True)

        self.assertIs(second, bus.get_bus())
        self.assertIsNot(first, second)


if __name__ == "__main__":
    unittest.main()
