"""What review.py and drafts.py both need: the run folders, GitHub, and how to stop."""

import json
import re
import subprocess
import sys
from pathlib import Path

import settings

SETTINGS = settings.load()
RUNS = Path(SETTINGS["runs"])
SCRIPT = str(Path(__file__).with_name("dual_review.sh"))


def script(*args, **kwargs):
    return subprocess.run(["bash", SCRIPT, *map(str, args)], check=False, text=True, **kwargs)


def stop(message):
    sys.stdout.flush()
    sys.exit(message)


def gh(*args):
    done = subprocess.run(["gh", *args], check=False, text=True, capture_output=True)
    if done.returncode:
        stop(f"gh {' '.join(args[:3])}: {done.stderr.strip()} {done.stdout.strip()}")
    return done.stdout


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False)


def start_time(folder):
    """When a run started, `YYYYmmdd-HHMMSS`: its folder's name says so."""
    return re.search(r"\d{8}-\d{6}", folder.name)[0]
