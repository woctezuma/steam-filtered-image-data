#!/usr/bin/env python3
"""Verify and regenerate the appID lists under data/.

Source files (produced by external pipelines, never regenerated here):
  data/download-queries/app_ids.txt
  data/download-queries/delta_20201125.txt
  data/logos/app_ids_logos.txt
  data/logos/duplicates_0.json
  data/logos/duplicate_logos_to_remove.txt
  data/banners/app_ids_banners.txt
  data/banners/duplicates_0.json
  data/banners/duplicate_banners_to_remove.txt

Derived files (recomputed from the sources above):
  data/logos/duplicate_logos.txt
  data/banners/duplicate_banners.txt
  data/merge/app_ids.txt
  data/merge/app_ids_strict.txt

Usage:
  python3 scripts/verify_data.py           # verify everything, exit 1 on failure
  python3 scripts/verify_data.py --write   # regenerate the derived files
  python3 scripts/verify_data.py --stats   # print dataset statistics as Markdown
"""

import argparse
import json
import sys
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

APP_ID_FILES = [
    "download-queries/app_ids.txt",
    "download-queries/delta_20201125.txt",
    "logos/app_ids_logos.txt",
    "logos/duplicate_logos.txt",
    "logos/duplicate_logos_to_remove.txt",
    "banners/app_ids_banners.txt",
    "banners/duplicate_banners.txt",
    "banners/duplicate_banners_to_remove.txt",
    "merge/app_ids.txt",
    "merge/app_ids_strict.txt",
]

KINDS = ["logos", "banners"]


def load_app_ids(relative_path):
    path = DATA_DIR / relative_path
    with open(path, "r") as f:
        return [int(line.strip()) for line in f if line.strip()]


def write_app_ids(relative_path, app_ids):
    path = DATA_DIR / relative_path
    with open(path, "w") as f:
        for app_id in app_ids:
            f.write("{}\n".format(app_id))


def load_duplicates_json(kind):
    with open(DATA_DIR / kind / "duplicates_0.json", "r") as f:
        raw = json.load(f)
    return {
        int(fname.split(".")[0]): [int(match.split(".")[0]) for match in matches]
        for fname, matches in raw.items()
    }


def find_components(duplicates):
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    for app_id, matches in duplicates.items():
        for match in matches:
            union(app_id, match)

    components = {}
    for app_id in parent:
        components.setdefault(find(app_id), set()).add(app_id)
    return list(components.values())


def compute_derived():
    derived = {}
    duplicates_per_kind = {}
    for kind in KINDS:
        duplicates = load_duplicates_json(kind)
        duplicates_per_kind[kind] = duplicates
        derived["{}/duplicate_{}.txt".format(kind, kind)] = sorted(
            app_id for app_id, matches in duplicates.items() if matches
        )

    logos = set(load_app_ids("logos/app_ids_logos.txt"))
    banners = set(load_app_ids("banners/app_ids_banners.txt"))
    intersection = logos & banners
    all_duplicates = set()
    for kind in KINDS:
        all_duplicates |= set(derived["{}/duplicate_{}.txt".format(kind, kind)])

    derived["merge/app_ids.txt"] = sorted(intersection)
    derived["merge/app_ids_strict.txt"] = sorted(intersection - all_duplicates)
    return derived, duplicates_per_kind


def collect_errors():
    errors = []

    for relative_path in APP_ID_FILES:
        app_ids = load_app_ids(relative_path)
        if app_ids != sorted(app_ids):
            errors.append("{}: not sorted in numeric order".format(relative_path))
        if len(app_ids) != len(set(app_ids)):
            num_duplicates = len(app_ids) - len(set(app_ids))
            errors.append(
                "{}: {} duplicate entries".format(relative_path, num_duplicates)
            )

    queried = set(load_app_ids("download-queries/app_ids.txt"))
    for kind in KINDS:
        app_ids = set(load_app_ids("{}/app_ids_{}.txt".format(kind, kind)))
        if not app_ids <= queried:
            errors.append(
                "{}/app_ids_{}.txt: {} appIDs absent from download-queries/app_ids.txt".format(
                    kind, kind, len(app_ids - queried)
                )
            )

    derived, duplicates_per_kind = compute_derived()
    for relative_path, expected in derived.items():
        recorded = load_app_ids(relative_path)
        if recorded != expected:
            errors.append(
                "{}: does not match the value recomputed from sources "
                "({} recorded vs {} expected)".format(
                    relative_path, len(recorded), len(expected)
                )
            )

    for kind in KINDS:
        duplicates = duplicates_per_kind[kind]
        duplicate_app_ids = set(derived["{}/duplicate_{}.txt".format(kind, kind)])
        to_remove = set(load_app_ids("{}/duplicate_{}_to_remove.txt".format(kind, kind)))
        app_ids = set(load_app_ids("{}/app_ids_{}.txt".format(kind, kind)))

        if not to_remove <= duplicate_app_ids:
            errors.append(
                "{}/duplicate_{}_to_remove.txt: {} appIDs are not duplicates".format(
                    kind, kind, len(to_remove - duplicate_app_ids)
                )
            )
        if not duplicate_app_ids <= app_ids:
            errors.append(
                "{}/duplicate_{}.txt: {} appIDs absent from app_ids_{}.txt".format(
                    kind, kind, len(duplicate_app_ids - app_ids), kind
                )
            )
        for component in find_components(duplicates):
            if len(component) > 1 and component <= to_remove:
                errors.append(
                    "{}: duplicate group {} would be entirely removed".format(
                        kind, sorted(component)
                    )
                )

    return errors


def print_stats():
    queried = set(load_app_ids("download-queries/app_ids.txt"))
    logos = set(load_app_ids("logos/app_ids_logos.txt"))
    banners = set(load_app_ids("banners/app_ids_banners.txt"))
    both = logos & banners
    strict = set(load_app_ids("merge/app_ids_strict.txt"))

    def row(label, count):
        return "| {} | {:,} | {:.1f}% |".format(
            label, count, 100.0 * count / len(queried)
        )

    lines = [
        "| Stage | AppIDs | % of queried |",
        "| --- | ---: | ---: |",
        row("Queried (unique)", len(queried)),
        row("With a logo", len(logos)),
        row("With a banner", len(banners)),
        row("With both", len(both)),
        row("Strict (both, without duplicates)", len(strict)),
        "",
        "| Image kind | Duplicates | Safe to remove |",
        "| --- | ---: | ---: |",
    ]
    for kind in KINDS:
        duplicates = load_app_ids("{}/duplicate_{}.txt".format(kind, kind))
        to_remove = load_app_ids("{}/duplicate_{}_to_remove.txt".format(kind, kind))
        lines.append("| {} | {:,} | {:,} |".format(kind.capitalize(), len(duplicates), len(to_remove)))
    print("\n".join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="regenerate the derived files from the source files",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="print dataset statistics as a Markdown table",
    )
    args = parser.parse_args()

    if args.stats:
        print_stats()
        return 0

    if args.write:
        derived, _ = compute_derived()
        for relative_path, app_ids in derived.items():
            write_app_ids(relative_path, app_ids)
            print("wrote {} ({} appIDs)".format(relative_path, len(app_ids)))

    errors = collect_errors()
    if errors:
        for error in errors:
            print("ERROR: {}".format(error), file=sys.stderr)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
