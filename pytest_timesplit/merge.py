"""Combine the per-shard timing files from one CI run into the master file.

Each shard writes `.test-durations.shard<N>.json`, holding only the tests that
ran on that machine. Merging them back into `.test-durations.json` keeps the
timings fresh from the runs you already pay for, instead of leaving a file that
someone has to regenerate by hand.

Usage:
    python -m pytest_timesplit.merge [directory]
    pytest-timesplit-merge [directory]
"""

import json
import sys
from pathlib import Path

MASTER = ".test-durations.json"
SHARD_GLOB = ".test-durations.shard*.json"


def merge_durations(old, shard_dicts):
    """Overlay each shard's timings on `old`; the newest value wins.

    A test that ran this time gets its new duration. A test that did not run
    (a filtered run, or a shard that never started) keeps the duration it had,
    so a partial run can never wipe out the rest of the file.
    """
    merged = dict(old)      # a copy: never mutate the caller's dict
    for shard in shard_dicts:
        merged.update(shard)
    return merged


def find_duplicates(shard_dicts):
    """Tests reported by more than one shard.

    Splitting assigns every test to exactly one shard, so this should always be
    empty. If it isn't, two machines ran the same test and the split is broken.
    """
    seen, duplicates = set(), set()
    for shard in shard_dicts:
        duplicates |= seen & shard.keys()
        seen |= shard.keys()
    return duplicates


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    root = Path(argv[0]) if argv else Path.cwd()

    shard_paths = sorted(root.glob(SHARD_GLOB))
    if not shard_paths:
        print(f"no {SHARD_GLOB} files found in {root}", file=sys.stderr)
        return 1

    shard_dicts = []
    for path in shard_paths:
        with open(path) as f:
            shard_dicts.append(json.load(f))

    master_path = root / MASTER
    old = {}
    if master_path.exists():
        with open(master_path) as f:
            old = json.load(f)

    duplicates = find_duplicates(shard_dicts)
    if duplicates:
        print(f"warning: {len(duplicates)} test(s) ran on more than one shard, "
              f"e.g. {sorted(duplicates)[0]}", file=sys.stderr)

    merged = merge_durations(old, shard_dicts)
    with open(master_path, "w") as f:
        json.dump(merged, f, indent=2)

    measured = set().union(*shard_dicts)
    print(f"merged {len(shard_paths)} shard file(s) into {master_path}")
    print(f"  {len(measured)} tests measured, "
          f"{len(measured - old.keys())} new, "
          f"{len(old.keys() - measured)} kept from the previous file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
