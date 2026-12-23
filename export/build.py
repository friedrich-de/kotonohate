"""Build the dictionaries for every app and check the finished files.

    python3 export/build.py OUT_FOLDER REVISION [FORMAT ...]

REVISION is a date such as 2026.12.22, or 2026.12.22.2 for a second one on that day.
Month and day need two digits, or Yomitan can't tell which of two versions is newer.
Without a FORMAT it builds all of them: yomitan, mdict, stardict, kobo and kindle.
The last two need more than Python, see kobo.py and kindle.py. Ends with an error if a
build or a check fails.
"""
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# The slowest first. Kindle and MDict need the most memory, so MDict comes last to stay clear of Kindle.
FORMATS = ("kindle", "kobo", "stardict", "yomitan", "mdict")
HERE = Path(__file__).resolve().parent


def build(name, out, revision):
    """Build and check one format. Returns whether that worked, and what the programs said."""
    start = time.monotonic()
    said = ""
    for command in ([HERE / f"{name}.py", out, revision], [HERE / "check.py", out, name]):
        done = subprocess.run([sys.executable, *command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        said += done.stdout
        if done.returncode:
            return False, f"{said}{name}: FAILED\n"
    return True, f"{said}{name}: built and checked in {time.monotonic() - start:.0f} s\n"


def main():
    if len(sys.argv) < 3 or not set(sys.argv[3:]) <= set(FORMATS):
        sys.exit(__doc__)
    out, revision = sys.argv[1:3]
    if not re.fullmatch(r"\d{4}\.\d\d\.\d\d(\.[1-9]\d*)?", revision):
        sys.exit(f"{revision} is not a version such as 2026.12.22 or 2026.12.22.2")
    wanted = [name for name in FORMATS if name in (sys.argv[3:] or FORMATS)]
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        worked = True
        for fine, said in pool.map(lambda name: build(name, out, revision), wanted):
            print(said, flush=True)
            worked = worked and fine
    sys.exit(0 if worked else 1)


if __name__ == "__main__":
    main()
