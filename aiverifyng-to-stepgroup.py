#!/usr/bin/env python3
"""
AIVerifyNG step -> containerised step group migrator.

In Verify NG, the AIVerifyNG step now runs inside a *container step group*.
This means the data-collection infrastructure that used to live inside the
step `spec` (spec.dataCollectionInfrastructure) must move up to the wrapping
stepGroup's `stepGroupInfra`. This script rewrites any old-format AIVerifyNG
step into the new containerised step-group form:

  - Wraps the AIVerifyNG step in a `stepGroup` (identifier "<id>_Group").
  - Moves `spec.dataCollectionInfrastructure.spec.{connectorRef,namespace}`
    up to `stepGroup.stepGroupInfra.spec`.
  - Moves `spec.dataCollectionInfrastructure.spec.resources` down to the
    step's `spec.resources`.
  - Converts `spec.healthSourceRefs` (list of strings) into
    `spec.healthSources` (list of {healthSourceRef: <value>}).
  - Preserves everything else (name, timeout, failureStrategies, when, ...).

Formatting, key order and comments are preserved using ruamel.yaml.

Usage:
    # Rewrite a file in place (a .bak backup is created unless --no-backup):
    python aiverifyng-to-stepgroup.py pipeline.yaml

    # Write to a new file instead of editing in place:
    python aiverifyng-to-stepgroup.py pipeline.yaml -o pipeline.fixed.yaml

    # Read from stdin, write to stdout:
    cat pipeline.yaml | python aiverifyng-to-stepgroup.py -

    # Recurse a directory and rewrite every *.yaml/*.yml in place:
    python aiverifyng-to-stepgroup.py --dir GeneralUtils/src/main/resources

    # Preview what would change without writing:
    python aiverifyng-to-stepgroup.py pipeline.yaml --dry-run
"""

import argparse
import sys
from pathlib import Path

try:
    from ruamel.yaml import YAML
    from ruamel.yaml.comments import CommentedMap, CommentedSeq
except ImportError:
    sys.stderr.write(
        "This script requires ruamel.yaml. Install it with:\n"
        "    pip install ruamel.yaml\n"
    )
    sys.exit(1)


def _new_yaml() -> YAML:
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.width = 4096  # avoid line-wrapping long expressions like <+pipeline...>
    yaml.indent(mapping=2, sequence=4, offset=2)
    return yaml


def _is_aiverifyng_step(step: object) -> bool:
    return isinstance(step, dict) and step.get("type") == "AIVerifyNG"


def _transform_step(step: CommentedMap) -> CommentedMap:
    """Return a new `stepGroup` CommentedMap wrapping the given AIVerifyNG step."""
    spec = step.get("spec", CommentedMap())

    # Pull the infra block out of the step spec.
    dci = spec.pop("dataCollectionInfrastructure", None)
    infra_type = "KubernetesDirect"
    infra_spec = CommentedMap()
    resources = None
    if isinstance(dci, dict):
        infra_type = dci.get("type", "KubernetesDirect")
        dci_spec = dci.get("spec", CommentedMap())
        if isinstance(dci_spec, dict):
            resources = dci_spec.pop("resources", None)
            # Everything remaining (connectorRef, namespace, ...) belongs to
            # the container step group's infra.
            for key, value in dci_spec.items():
                infra_spec[key] = value

    # healthSourceRefs (list[str]) -> healthSources (list[{healthSourceRef: str}])
    if "healthSourceRefs" in spec:
        refs = spec.pop("healthSourceRefs")
        health_sources = CommentedSeq()
        for ref in refs or []:
            entry = CommentedMap()
            entry["healthSourceRef"] = ref
            health_sources.append(entry)
        spec["healthSources"] = health_sources

    # resources move to the step spec (directly under spec).
    if resources is not None:
        spec["resources"] = resources

    step["spec"] = spec

    # Build the wrapping step group.
    identifier = step.get("identifier", "AIVerifyNG")
    name = step.get("name", "AI Verify")

    inner_item = CommentedMap()
    inner_item["step"] = step

    steps_seq = CommentedSeq()
    steps_seq.append(inner_item)

    infra = CommentedMap()
    infra["type"] = infra_type
    infra["spec"] = infra_spec

    step_group = CommentedMap()
    step_group["name"] = name
    step_group["identifier"] = f"{identifier}_Group"
    step_group["steps"] = steps_seq
    step_group["stepGroupInfra"] = infra

    wrapper = CommentedMap()
    wrapper["stepGroup"] = step_group
    return wrapper


def _walk(node: object, counter: list) -> None:
    """Recursively find AIVerifyNG steps in `steps`/`parallel` lists and rewrite them in place."""
    if isinstance(node, list):
        for i, item in enumerate(node):
            # A list item like {"step": {...AIVerifyNG...}}.
            if isinstance(item, dict) and _is_aiverifyng_step(item.get("step")):
                node[i] = _transform_step(item["step"])
                counter[0] += 1
            else:
                _walk(item, counter)
    elif isinstance(node, dict):
        for value in node.values():
            _walk(value, counter)


def transform_text(text: str) -> tuple:
    """Transform YAML text. Returns (new_text, count_of_changes)."""
    yaml = _new_yaml()
    from io import StringIO

    data = yaml.load(text)
    counter = [0]
    _walk(data, counter)

    if counter[0] == 0:
        return text, 0

    buf = StringIO()
    yaml.dump(data, buf)
    return buf.getvalue(), counter[0]


def process_file(path: Path, out: Path = None, dry_run: bool = False, backup: bool = True) -> int:
    original = path.read_text()
    new_text, count = transform_text(original)

    if count == 0:
        print(f"  no AIVerifyNG steps found: {path}")
        return 0

    if dry_run:
        print(f"  would migrate {count} AIVerifyNG step(s) in: {path}")
        return count

    target = out or path
    if backup and target == path:
        backup_path = path.with_suffix(path.suffix + ".bak")
        backup_path.write_text(original)
        print(f"  backup written: {backup_path}")

    target.write_text(new_text)
    print(f"  migrated {count} AIVerifyNG step(s) -> {target}")
    return count


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migrate AIVerifyNG steps into containerised step groups."
    )
    parser.add_argument(
        "input",
        nargs="?",
        help="Input YAML file, or '-' to read from stdin (writes to stdout).",
    )
    parser.add_argument("-o", "--output", help="Write result to this file instead of editing in place.")
    parser.add_argument("--dir", help="Recursively process every *.yaml/*.yml under this directory.")
    parser.add_argument("--dry-run", action="store_true", help="Report changes without writing.")
    parser.add_argument("--no-backup", action="store_true", help="Do not create a .bak backup on in-place edits.")
    args = parser.parse_args()

    if args.input == "-":
        new_text, count = transform_text(sys.stdin.read())
        sys.stdout.write(new_text)
        sys.stderr.write(f"migrated {count} AIVerifyNG step(s)\n")
        return 0

    if args.dir:
        root = Path(args.dir)
        if not root.is_dir():
            sys.stderr.write(f"Not a directory: {root}\n")
            return 1
        total = 0
        files = sorted([*root.rglob("*.yaml"), *root.rglob("*.yml")])
        print(f"Scanning {len(files)} YAML file(s) under {root} ...")
        for f in files:
            total += process_file(f, dry_run=args.dry_run, backup=not args.no_backup)
        print(f"Done. Migrated {total} AIVerifyNG step(s) across {len(files)} file(s).")
        return 0

    if not args.input:
        parser.print_help()
        return 1

    path = Path(args.input)
    if not path.is_file():
        sys.stderr.write(f"File not found: {path}\n")
        return 1

    out = Path(args.output) if args.output else None
    process_file(path, out=out, dry_run=args.dry_run, backup=not args.no_backup)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
