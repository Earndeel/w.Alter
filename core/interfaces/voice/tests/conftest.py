import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

# these tests run in the door's own environment (../venv: Telethon, NTgCalls, numpy…); another runner (walter-core-test)
# skips them instead of failing on imports
try:
    import aiohttp, numpy, scipy, telethon, websockets  # noqa: F401,E401
except ImportError:
    collect_ignore_glob = ["test_*.py"]
