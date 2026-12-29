"""Check a paired desktop checkout and prepare or score the six supervised tasks."""

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import sys

import check_checkout as gate


TASKS = ("intake", "protect", "subtitle", "recover", "hold", "verify")
FIELDS = ("revision", "receipt", "participant", "view", "task", "outcome",
          "seconds", "edition_correct", "release_correct", "stop", "evidence")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(data, head):
    require(head["clean"] is True and head["commit"] and data["source"] == head,
            "Use the clean checkout that produced the receipt.")
    require(data["format"] == "restoration-studio-checkout-v1"
            and all(data[k] is True for k in ("technicalOnly", "requireClean", "suite", "passed"))
            and "current" not in data and data["finished"], "Incomplete qualification.")
    browsers = ("chrome", "msedge")
    rows = data["checks"]
    gate.check_groups(rows, browsers)
    expected = {name for name, _, _ in gate.checks(browsers, True, True)}
    require({row["test"] for row in rows} == expected, "Unexpected checkout group.")
    for row in rows:
        gate.check_evidence(row)
    index = {row["test"]: row for row in rows}
    for journey in ("practice", "projects", "review"):
        baseline = None
        for browser in browsers:
            case = index[browser+"-"+journey]
            require(case["version"], "Missing browser version.")
            if journey == "review":
                require(case["browserRecovery"] is True and case["studioRecovery"] is True
                        and case["views"] == ["Easy", "Advanced"]
                        and case["widths"] == [320, 360, 390, 768, 1024, 1440]
                        and case["jobs"] == ["ui","notes","audio","stall","takes","callback","markers","offsets"],
                        "Missing Review recovery or playback evidence.")
            else:
                require(case["layouts"] == 5 * len(case["screens"]), "Missing or repeated screen layout.")
            for view in ("Easy", "Advanced"):
                observed = [r[1:] for r in case["actions"] if r[0] == view]
                if baseline is None:
                    baseline = observed
                require(observed and observed == baseline, "Views or browsers disagree on " + journey)


def schedule():
    for group in ("new", "experienced"):
        for number in range(1, 6):
            views = ("Easy", "Advanced")
            if (number % 2 == 0) != (group == "experienced"):
                views = views[::-1]
            for view in views:
                for task in TASKS:
                    yield (f"{group}-{number}", view, task)


def score(rows, revision, receipt):
    expected = set(schedule())
    counts = Counter()
    for row in rows:
        require(set(row) == set(FIELDS) and all(isinstance(v, str) for v in row.values()),
                "Each observation must contain exactly the original columns.")
        require(row["revision"] == revision and row["receipt"] == receipt,
                "Wrong build or checkout evidence.")
        key = row["participant"], row["view"], row["task"]
        require(key in expected, "Unknown or duplicate observation.")
        expected.remove(key)
        require(row["stop"] == "no" and row["edition_correct"] == "yes"
                and row["release_correct"] == "yes", "Stop and investigate the observation " + str(key))
        require(row["outcome"] in ("unaided", "assisted", "failed") and row["seconds"].isdecimal()
                and int(row["seconds"]) > 0 and row["evidence"].strip(), "Incomplete observation " + str(key))
        counts[(key[0].split("-")[0], *key[1:])] += row["outcome"] == "unaided"
    require(not expected, "Missing observations.")
    missed = ["/".join(key) for key, value in counts.items() if value < 4]
    require(not missed, "Below four unaided completions in " + ", ".join(missed))
    return len(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--create", type=Path)
    action.add_argument("--score", type=Path)
    args = parser.parse_args()
    try:
        raw = args.checkout.read_bytes()
        head = gate.source()
        verify(json.loads(raw), head)
        revision = head["commit"]
        digest = hashlib.sha256(raw).hexdigest()
        print("Paired desktop checks passed for", revision)
        if args.create:
            dest = args.create.resolve()
            require(not dest.is_relative_to(gate.APP), "Keep observations outside the repository.")
            with dest.open("x", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(FIELDS)
                for key in schedule():
                    writer.writerow((revision, digest, *key, "pending", "", "", "", "", ""))
            print("Created 120 unscored observations. Check local prerequisites before inviting participants.")
        if args.score:
            with args.score.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                require(reader.fieldnames == list(FIELDS), "Use the original columns.")
                print(score(reader, revision, digest), "task groups meet the proposed usability threshold.")
        print("Technical screen only. Live provider, hardware, editorial and production decisions remain separate.")
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, csv.Error) as exc:
        print("Hold the trial.", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
