# protonmail-to-mbox

Convert a [Proton Mail export](https://proton.me/support/proton-mail-export-tool) into per-folder `.mbox` files, ready for import into Fastmail or any other email provider with an mbox importer.

Proton's official export tool (`proton-mail-export-cli`) dumps your mailbox as a flat directory of thousands of `<id>.eml` + `<id>.metadata.json` pairs — the folder structure only exists inside the metadata. This script reads that metadata, reassembles the folders, and writes one `Folder.mbox` file per folder. Your Archive stays Archive, your Sent stays Sent, and nothing lands in your new Inbox that wasn't there before.

## Usage

No dependencies — Python 3.9+ standard library only.

```bash
# with uv
uv run proton_export_to_mbox.py /path/to/proton/export

# or plain Python
python3 proton_export_to_mbox.py /path/to/proton/export
```

The export path can be the directory containing `labels.json` itself, or any ancestor of it (e.g. the `you@example.com/` directory the export tool creates) — the script finds the export inside it.

Example output:

```
Export:  /Users/you/Downloads/you@example.com/mail_20260603_180516
Found 4781 emails in 13 folders
Skipping: All Mail (2), Spam (41), Trash (627)

  Archive                   3310 -> Archive.mbox (765.7 MB)
  Drafts                      58 -> Drafts.mbox (6.9 MB)
  Inbox                       46 -> Inbox.mbox (6.4 MB)
  Sent                       592 -> Sent.mbox (147.7 MB)
  ...

Done: 4111 messages in 10 mbox files at .../mbox_out
```

### Options

| Flag | Description |
|---|---|
| `-o, --output DIR` | Output directory (default: `<export_dir>/mbox_out`) |
| `--dry-run` | Print per-folder counts only, write nothing |
| `--skip FOLDER` | Skip a folder (repeatable). Replaces the default skip list: `All Mail`, `Spam`, `Trash` |
| `--include FOLDER` | Remove a folder from the default skip list (repeatable), e.g. `--include Trash` |

## How folders are determined

A Proton email can carry multiple labels (folders + tags). Each email is filed into exactly **one** mbox file using this precedence:

1. User-created folder
2. System folder (Inbox, Sent, Archive, Drafts, …)
3. Tag/label, as a fallback
4. `Unlabeled` if nothing applies

This is the same logic as [proton-mail-export-cli-tidy](https://github.com/seborama/proton-mail-export-cli-tidy), operating directly on the raw export without copying any files.

## Importing into Fastmail

1. In the Fastmail web UI, create any custom folders that don't exist yet (folder names = mbox file names).
2. Go to **Settings → Migration → Import → upload MBOX files**.
3. Upload one mbox file at a time, choosing the matching folder in the **Destination** dropdown.
4. Start with a small folder to validate the flow; do the big ones (Archive) last.

If an upload stalls or fails, just re-upload the same file — Fastmail skips already-imported messages, so you won't get duplicates.

Notes:

- If folder names map to the same filename (for example, `Work/A` and `Work_A`), later files get a numbered suffix such as `Work_A (2).mbox`. Check the printed mapping when importing. Use a fresh output directory if the set of folders changes.
- Read/unread state is not preserved (imported mail is marked read). Message dates come from the mail headers and display correctly.
- `Trash`, `Spam`, and `All Mail` are skipped by default. `All Mail` only contains duplicates of mail filed elsewhere; Fastmail auto-purges Trash/Junk after its retention period, so importing into them is usually pointless. Use `--include` if you want them anyway.

## License

MIT
