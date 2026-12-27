"""Read a bounded offline JSON scenario and print a deterministic trace."""
import argparse
import json
import sys
from pathlib import Path

from .matcher import InputError, replay


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError("Duplicate JSON key")
        result[key] = value
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", type=Path)
    parser.add_argument("--compact", action="store_true", help="Compact JSON output")
    args = parser.parse_args(argv)
    try:
        with args.scenario.open("rb") as stream:
            raw = stream.read(1_000_001)
        if len(raw) > 1_000_000:
            raise InputError("Scenario exceeds 1 MB")
        data = json.loads(raw, object_pairs_hook=unique_pairs)
        print(json.dumps(replay(data), sort_keys=True, indent=None if args.compact else 2))
    except (OSError, UnicodeError, ValueError, RecursionError) as err:
        print(f"Invalid scenario: {err.__class__.__name__}", file=sys.stderr)
        return 2
    return 0
