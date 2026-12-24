"""Run all Level 01 checks, including optional graph tests when installed."""
import tempfile
import unittest
from pathlib import Path

if __name__ == "__main__":
    # macOS TMPDIR commonly begins with /var, a symlink to /private/var.
    # Canonicalize the test workspace without relaxing the evidence reader.
    tempfile.tempdir = str(Path(tempfile.gettempdir()).resolve())
    suite = unittest.defaultTestLoader.discover(str(Path(__file__).parent / "tests"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
