#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""Convert a Proton Mail export into per-folder mbox files, ready for import
into Fastmail (or any other provider with an mbox importer).

Works directly on the output of Proton's official export tool
(proton-mail-export-cli), which produces a flat directory of
``<id>.eml`` + ``<id>.metadata.json`` pairs plus a ``labels.json``.

Each email is assigned to exactly one folder using the same precedence rules
as proton-mail-export-cli-tidy:

  1. User-created folders (complex ID, Type 3)
  2. System folders such as Inbox/Sent/Archive (numeric ID, Type 3)
  3. User-created tags (complex ID, Type 1)
  4. System tags that are a real location, e.g. Archive/Inbox (numeric ID, Type 1)
  5. System tags that are an aggregate view or flag, e.g. All Mail/Starred (numeric ID, Type 1)
  6. Unknown label types
  5. "Unlabeled" if nothing applies

One ``<Folder>.mbox`` file is written per folder. Trash, Spam, and
"All Mail" are skipped by default (override with --include or --skip).

Usage:
    uv run proton_export_to_mbox.py /path/to/export
    # or plain Python (stdlib only, no dependencies):
    python3 proton_export_to_mbox.py /path/to/export

    proton_export_to_mbox.py /path/to/export --dry-run     # counts only
    proton_export_to_mbox.py /path/to/export -o ~/mbox     # custom output dir
    proton_export_to_mbox.py /path/to/export --include "All Mail"

The export path may be the directory containing labels.json itself, or any
ancestor of it (e.g. the ``you@example.com/`` directory the export tool
creates) — the script will locate the export inside it.
"""

import argparse
import json
import mailbox
import re
import sys
from collections import defaultdict
from pathlib import Path

LABEL_TYPE_TAG = 1
LABEL_TYPE_FOLDER = 3
DEFAULT_SKIP = {"Trash", "Spam", "All Mail"}
# Proton system tags that are aggregate views or flags rather than a distinct
# mailbox location (a message keeps its "real" location tag alongside these).
OVERLAY_TAG_NAMES = {"All Mail", "All Sent", "All Drafts", "All Scheduled", "Starred", "Snoozed"}


def find_export_root(path: Path) -> Path:
    """Return the directory containing labels.json, searching path and its descendants."""
    if (path / "labels.json").is_file():
        return path
    candidates = sorted(p.parent for p in path.glob("**/labels.json"))
    if not candidates:
        sys.exit(f"Error: no labels.json found under {path} — is this a proton-mail-export-cli output directory?")
    if len(candidates) > 1:
        listing = "\n".join(f"  {c}" for c in candidates)
        sys.exit(f"Error: multiple exports found under {path}, pass one of them directly:\n{listing}")
    return candidates[0]


def load_labels(export_root: Path) -> dict:
    """Map label ID -> {'name': str, 'type': int} from labels.json."""
    with open(export_root / "labels.json", encoding="utf-8") as f:
        data = json.load(f)
    labels = {}
    for label in data.get("Payload", []):
        if "ID" in label and "Name" in label and "Type" in label:
            labels[str(label["ID"])] = {"name": label["Name"], "type": label["Type"]}
    return labels


def resolve_folder(label_ids: list, labels: dict) -> str:
    """Pick a single destination folder for an email from its label IDs."""
    user_folders, system_folders, user_tags, system_tags, overlay_tags, unknown = [], [], [], [], [], []
    for label_id in label_ids:
        label_id = str(label_id)
        info = labels.get(label_id)
        if info is None:
            unknown.append(f"Unknown_Label_{label_id}")
        elif info["type"] == LABEL_TYPE_FOLDER:
            (system_folders if label_id.isdigit() else user_folders).append(info["name"])
        elif info["type"] == LABEL_TYPE_TAG:
            if not label_id.isdigit():
                user_tags.append(info["name"])
            elif info["name"] in OVERLAY_TAG_NAMES:
                overlay_tags.append(info["name"])
            else:
                system_tags.append(info["name"])
        else:
            unknown.append(f"{info['name']}_type{info['type']}")
    for bucket in (user_folders, system_folders, user_tags, system_tags, overlay_tags, unknown):
        if bucket:
            return bucket[0]
    return "Unlabeled"


def sanitize_filename(name: str) -> str:
    """Make a folder name safe to use as a file name."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(". ") or "Unlabeled"


def collect_emails(export_root: Path, labels: dict) -> dict:
    """Group eml paths by destination folder: {folder_name: [eml_path, ...]}."""
    by_folder = defaultdict(list)
    skipped = []
    for meta_path in sorted(export_root.glob("*.metadata.json")):
        eml_path = meta_path.with_name(meta_path.name.replace(".metadata.json", ".eml"))
        if not eml_path.is_file():
            skipped.append(f"{meta_path.name}: no matching .eml file")
            continue
        try:
            with open(meta_path, encoding="utf-8") as f:
                meta = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            skipped.append(f"{meta_path.name}: {e}")
            continue
        label_ids = meta.get("Payload", {}).get("LabelIDs") or meta.get("LabelIDs") or []
        by_folder[resolve_folder(label_ids, labels)].append(eml_path)
    for msg in skipped:
        print(f"warning: skipped {msg}", file=sys.stderr)
    return by_folder


def write_mbox_files(by_folder: dict, out_dir: Path) -> list:
    """Write one mbox per folder. Returns a list of error strings."""
    out_dir.mkdir(parents=True, exist_ok=True)
    errors = []
    for folder, eml_paths in sorted(by_folder.items()):
        mbox_path = out_dir / f"{sanitize_filename(folder)}.mbox"
        if mbox_path.exists():
            mbox_path.unlink()
        mbox = mailbox.mbox(mbox_path)
        count = 0
        for eml_path in eml_paths:
            try:
                mbox.add(eml_path.read_bytes())
                count += 1
            except Exception as e:
                errors.append(f"{folder}/{eml_path.name}: {e}")
        mbox.flush()
        mbox.close()
        size_mb = mbox_path.stat().st_size / 1024 / 1024
        print(f"  {folder:24s} {count:5d} -> {mbox_path.name} ({size_mb:.1f} MB)")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert a proton-mail-export-cli export into per-folder mbox files.",
        epilog='To import into Fastmail: Settings -> Migration -> Import -> upload each '
               'mbox file, choosing the matching folder in the Destination dropdown. '
               'Re-uploading a file after a failure is safe (already-imported messages are skipped).',
    )
    parser.add_argument("export_dir", type=Path,
                        help="Proton export directory (contains labels.json + .eml/.metadata.json pairs, or an ancestor of it)")
    parser.add_argument("-o", "--output", type=Path, default=None,
                        help="output directory for mbox files (default: <export_dir>/mbox_out)")
    parser.add_argument("--skip", action="append", default=None, metavar="FOLDER",
                        help=f"folder to skip, repeatable (default: {', '.join(sorted(DEFAULT_SKIP))})")
    parser.add_argument("--include", action="append", default=[], metavar="FOLDER",
                        help="remove a folder from the default skip list, repeatable")
    parser.add_argument("--dry-run", action="store_true",
                        help="only print per-folder counts, write nothing")
    args = parser.parse_args()

    export_root = find_export_root(args.export_dir.expanduser().resolve())
    out_dir = args.output.expanduser().resolve() if args.output else export_root / "mbox_out"
    skip = set(args.skip) if args.skip is not None else DEFAULT_SKIP - set(args.include)

    labels = load_labels(export_root)
    by_folder = collect_emails(export_root, labels)
    if not by_folder:
        sys.exit(f"Error: no emails found in {export_root}")

    kept = {f: emls for f, emls in by_folder.items() if f not in skip}
    skipped = {f: len(emls) for f, emls in by_folder.items() if f in skip}

    print(f"Export:  {export_root}")
    print(f"Found {sum(len(e) for e in by_folder.values())} emails in {len(by_folder)} folders")
    if skipped:
        print("Skipping: " + ", ".join(f"{f} ({n})" for f, n in sorted(skipped.items())))
    print()

    if args.dry_run:
        for folder, eml_paths in sorted(kept.items()):
            print(f"  {folder:24s} {len(eml_paths):5d}")
        print(f"\nDry run: would write {sum(len(e) for e in kept.values())} messages "
              f"to {len(kept)} mbox files in {out_dir}")
        return

    errors = write_mbox_files(kept, out_dir)
    print(f"\nDone: {sum(len(e) for e in kept.values()) - len(errors)} messages "
          f"in {len(kept)} mbox files at {out_dir}")

    if errors:
        print(f"\n{len(errors)} errors:", file=sys.stderr)
        for err in errors:
            print(f"  {err}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
