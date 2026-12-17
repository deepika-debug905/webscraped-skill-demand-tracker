"""
Legacy integration-test entry point.

The canonical test suite now lives in tests/ (pytest). This script simply
delegates to it so `python scripts/test_api.py` still works.

Run:  python scripts/test_api.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "tests"), "-q"]))
