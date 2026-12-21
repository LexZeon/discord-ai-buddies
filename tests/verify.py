"""Run the entire offline suite with fake identities and a fresh data directory."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent


def main():
    for key in tuple(os.environ):
        if key.startswith("BUDDIES_") or key == "DEEPSEEK_MODEL":
            os.environ.pop(key)
    with TemporaryDirectory(prefix="buddies-tests-") as home:
        os.environ["BUDDIES_HOME"] = home
        sys.path[:0] = [str(ROOT / "app"), str(TESTS)]
        import settings
        settings.GUILD_ID = 91001
        settings.GENERAL_CHANNEL_ID = 91002
        settings.ROLES_CHANNEL_ID = 91003
        settings.TEST_CHANNEL_ID = 91004
        settings.APP_IDS = tuple(range(92001, 92007))
        settings.HOME = Path(home) / "test-server"
        suite = unittest.defaultTestLoader.discover(str(TESTS))
        result = unittest.TextTestRunner(verbosity=1).run(suite)
        return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
