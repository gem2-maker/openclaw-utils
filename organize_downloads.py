#!/usr/bin/env python3
"""
Download Folder Auto-Organizer
Sorts files in a directory into categorized subfolders by file type.

Usage:
    python organize_downloads.py                  # dry run on default Downloads folder
    python organize_downloads.py --execute        # actually move files
    python organize_downloads.py /path/to/folder  # specify folder
    python organize_downloads.py --execute --folder C:\\Users\\Admin\\Downloads
    python organize_downloads.py --undo           # undo last run (moves files back)
"""

import argparse
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

# File type categories
CATEGORIES = {
    "Images":      [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".webp", ".ico", ".tiff", ".heic"],
    "Videos":      [".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".3gp"],
    "Audio":       [".mp3", ".flac", ".wav", ".aac", ".ogg", ".wma", ".m4a", ".opus"],
    "Documents":   [".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md", ".rtf", ".odt", ".csv"],
    "Archives":    [".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tar.gz", ".tar.bz2"],
    "Executables": [".exe", ".msi", ".dmg", ".deb", ".rpm", ".appimage", ".bat", ".cmd", ".sh"],
    "Code":        [".py", ".js", ".ts", ".java", ".cpp", ".c", ".h", ".go", ".rs", ".rb", ".php",
                    ".html", ".css", ".json", ".xml", ".yaml", ".yml", ".toml", ".sql", ".sh", ".bat",
                    ".ipynb", ".vue", ".svelte"],
    "Torrents":    [".torrent"],
    "Fonts":       [".ttf", ".otf", ".woff", ".woff2", ".eot"],
    "ISOs":        [".iso", ".img", ".vhd", ".vhdx"],
}

# Reverse lookup: extension -> category
EXT_MAP = {}
for cat, exts in CATEGORIES.items():
    for ext in exts:
        EXT_MAP[ext] = cat

HISTORY_FILE = "organize_history.json"


def get_category(filepath: Path) -> str:
    """Determine category for a file based on extension."""
    suffixes = filepath.suffixes
    if not suffixes:
        return "Other"

    # Check compound extensions first (.tar.gz, etc.)
    if len(suffixes) >= 2:
        compound = "".join(suffixes[-2:]).lower()
        if compound in EXT_MAP:
            return EXT_MAP[compound]

    ext = suffixes[-1].lower()
    return EXT_MAP.get(ext, "Other")


def format_size(size_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} TB"


def organize(folder: Path, execute: bool = False) -> dict:
    """Organize files in folder. Returns summary dict."""
    if not folder.is_dir():
        print(f"Error: {folder} is not a directory")
        sys.exit(1)

    # Collect moves
    moves = []  # (src, dst)
    stats = {}  # category -> count

    for item in sorted(folder.iterdir()):
        if item.is_dir():
            # Skip category folders we might have created
            if item.name in CATEGORIES or item.name == "Other":
                continue
            continue

        if item.name == HISTORY_FILE:
            continue

        category = get_category(item)
        dest_dir = folder / category
        dest = dest_dir / item.name

        # Handle name conflicts
        if dest.exists():
            stem = item.stem
            suffix = item.suffix
            counter = 1
            while dest.exists():
                dest = dest_dir / f"{stem}_{counter}{suffix}"
                counter += 1

        moves.append((item, dest))
        stats[category] = stats.get(category, 0) + 1

    if not moves:
        print("No files to organize!")
        return {"moves": 0}

    # Print plan
    print(f"\n{'=' * 60}")
    print(f"  Download Organizer — {'EXECUTE' if execute else 'DRY RUN'}")
    print(f"  Folder: {folder}")
    print(f"{'=' * 60}\n")

    total_size = 0
    for src, dst in moves:
        size = src.stat().st_size
        total_size += size
        action = "MOVE" if execute else "  "
        print(f"  [{dst.parent.name:12s}] {src.name:40s} ({format_size(size)})")

    print(f"\n  Total: {len(moves)} files, {format_size(total_size)}")
    print(f"  Categories: {', '.join(f'{k}({v})' for k, v in sorted(stats.items()))}")

    if execute:
        history = []
        for src, dst in moves:
            dst.parent.mkdir(exist_ok=True)
            shutil.move(str(src), str(dst))
            history.append({"src": str(src), "dst": str(dst)})

        # Save history for undo
        history_path = folder / HISTORY_FILE
        with open(history_path, "w", encoding="utf-8") as f:
            json.dump({
                "date": datetime.now().isoformat(),
                "moves": history
            }, f, indent=2, ensure_ascii=False)

        print(f"\n  [OK] Done! History saved to {HISTORY_FILE} (for --undo)")
    else:
        print(f"\n  [i]  Dry run. Use --execute to actually move files.")

    return {"moves": len(moves), "stats": stats, "total_size": total_size}


def undo(folder: Path):
    """Undo last organize run using saved history."""
    history_path = folder / HISTORY_FILE
    if not history_path.exists():
        print(f"No history file found at {history_path}")
        print("Cannot undo — no previous organize run recorded.")
        sys.exit(1)

    with open(history_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    moves = data.get("moves", [])
    if not moves:
        print("History is empty — nothing to undo.")
        return

    print(f"\n{'=' * 60}")
    print(f"  Undoing organize from {data.get('date', 'unknown')}")
    print(f"  {len(moves)} files to restore")
    print(f"{'=' * 60}\n")

    restored = 0
    failed = 0
    for move in reversed(moves):
        src = Path(move["dst"])  # current location
        dst = Path(move["src"])  # original location

        if not src.exists():
            print(f"  [!]  Missing: {src.name}")
            failed += 1
            continue

        # Handle conflicts
        if dst.exists():
            stem = dst.stem
            suffix = dst.suffix
            counter = 1
            while dst.exists():
                dst = dst.parent / f"{stem}_restored_{counter}{suffix}"
                counter += 1

        shutil.move(str(src), str(dst))
        print(f"  <-  {src.name} -> {dst.parent.name}/")
        restored += 1

    # Clean up history
    history_path.unlink()
    # Remove empty category dirs
    for cat in CATEGORIES:
        cat_dir = folder / cat
        if cat_dir.is_dir() and not any(cat_dir.iterdir()):
            cat_dir.rmdir()

    print(f"\n  [OK] Restored {restored} files, {failed} skipped")


def main():
    parser = argparse.ArgumentParser(
        description="Auto-organize download folder by file type",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Categories:
  Images, Videos, Audio, Documents, Archives,
  Executables, Code, Torrents, Fonts, ISOs, Other

Examples:
  python organize_downloads.py                          # dry run
  python organize_downloads.py --execute                # actually move
  python organize_downloads.py --folder D:\\Downloads    # custom folder
  python organize_downloads.py --undo                   # undo last run
        """
    )
    parser.add_argument("--folder", "-f", default=None,
                        help="Folder to organize (default: user Downloads)")
    parser.add_argument("--execute", "-x", action="store_true",
                        help="Actually move files (default: dry run)")
    parser.add_argument("--undo", "-u", action="store_true",
                        help="Undo last organize run")

    args = parser.parse_args()

    # Determine folder
    if args.folder:
        folder = Path(args.folder)
    else:
        # Default Downloads folder
        home = Path.home()
        folder = home / "Downloads"
        if not folder.is_dir():
            # Fallback for this setup
            folder = Path("D:/openclaw/workspace/tmp/downloads-test")
            folder.mkdir(parents=True, exist_ok=True)
            print(f"Downloads folder not found. Using test folder: {folder}")

    if args.undo:
        undo(folder)
    else:
        organize(folder, execute=args.execute)


if __name__ == "__main__":
    main()
