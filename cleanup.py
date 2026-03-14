#!/usr/bin/env python3
"""System cleanup script — removes temp files, caches, and old logs.

Usage:
    python scripts/cleanup.py              # Dry run (shows what would be deleted)
    python scripts/cleanup.py --execute    # Actually delete files
    python scripts/cleanup.py --execute --keep-days 14  # Keep files newer than 14 days

Targets:
    1. OpenClaw temp files (tmp/, *.tmp, screenshots)
    2. Python cache (__pycache__/, *.pyc)
    3. npm cache (optional, via --npm flag)
    4. Old webfetch cache entries
    5. Old log files
    6. System temp directory (user's AppData/Temp)
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Generator


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
WORKSPACE = SCRIPT_DIR.parent

DEFAULT_KEEP_DAYS = 7
BYTE_MULTIPLIER = {"B": 1, "KB": 1024, "MB": 1024**2, "GB": 1024**3}


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class CleanupItem:
    """A file or directory to be cleaned."""
    path: Path
    reason: str
    size: int = 0
    is_dir: bool = False


@dataclass
class CleanupResult:
    """Summary of cleanup operation."""
    items: list[CleanupItem] = field(default_factory=list)
    total_size: int = 0
    deleted: int = 0
    errors: int = 0

    def add(self, item: CleanupItem) -> None:
        self.items.append(item)
        self.total_size += item.size

    @property
    def total_human(self) -> str:
        return human_size(self.total_size)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def human_size(size: int) -> str:
    """Convert bytes to human-readable string."""
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024  # type: ignore
    return f"{size:.1f} TB"


def file_age_days(path: Path) -> float:
    """Return age of file in days."""
    try:
        mtime = path.stat().st_mtime
        return (time.time() - mtime) / 86400
    except OSError:
        return 0


def is_old_enough(path: Path, keep_days: int) -> bool:
    """Check if a file is old enough to be deleted."""
    return file_age_days(path) > keep_days


def iter_files(root: Path, patterns: list[str]) -> Generator[Path, None, None]:
    """Iterate files matching glob patterns under root."""
    for pattern in patterns:
        if pattern.startswith("**"):
            yield from root.glob(pattern)
        else:
            yield from root.rglob(pattern)


# ---------------------------------------------------------------------------
# Cleanup targets
# ---------------------------------------------------------------------------

def find_tmp_files(workspace: Path, keep_days: int) -> Generator[CleanupItem, None, None]:
    """Find temp files in workspace tmp/ directory."""
    tmp_dir = workspace / "tmp"
    if not tmp_dir.exists():
        return

    for item in tmp_dir.rglob("*"):
        if not item.is_file():
            continue
        if is_old_enough(item, keep_days):
            yield CleanupItem(
                path=item,
                reason="tmp/ stale file",
                size=item.stat().st_size,
            )


def find_screenshot_files(workspace: Path, keep_days: int) -> Generator[CleanupItem, None, None]:
    """Find old screenshot files."""
    patterns = ["*.png", "*.jpg", "*.jpeg"]
    # Screenshots in workspace root
    for ext in patterns:
        for f in workspace.glob(ext):
            if is_old_enough(f, keep_days) and f.stat().st_size > 50_000:  # >50KB likely screenshot
                yield CleanupItem(
                    path=f,
                    reason="old screenshot",
                    size=f.stat().st_size,
                )


def find_python_cache(workspace: Path) -> Generator[CleanupItem, None, None]:
    """Find __pycache__ directories and .pyc files."""
    for pycache in workspace.rglob("__pycache__"):
        if pycache.is_dir():
            size = sum(f.stat().st_size for f in pycache.rglob("*") if f.is_file())
            yield CleanupItem(
                path=pycache,
                reason="Python cache (__pycache__)",
                size=size,
                is_dir=True,
            )

    for pyc in workspace.rglob("*.pyc"):
        if pyc.is_file():
            yield CleanupItem(
                path=pyc,
                reason="compiled Python (.pyc)",
                size=pyc.stat().st_size,
            )


def find_webfetch_cache(keep_days: int) -> Generator[CleanupItem, None, None]:
    """Find expired webfetch cache entries."""
    cache_dir = Path.home() / ".openclaw" / "webfetch-cache"
    if not cache_dir.exists():
        return

    for item in cache_dir.glob("*.json"):
        if is_old_enough(item, keep_days):
            yield CleanupItem(
                path=item,
                reason="expired webfetch cache",
                size=item.stat().st_size,
            )


def find_old_logs(workspace: Path, keep_days: int) -> Generator[CleanupItem, None, None]:
    """Find old log files."""
    for log_file in workspace.rglob("*.log"):
        if log_file.is_file() and is_old_enough(log_file, keep_days):
            yield CleanupItem(
                path=log_file,
                reason="old log file",
                size=log_file.stat().st_size,
            )


def find_system_temp(keep_days: int) -> Generator[CleanupItem, None, None]:
    """Find old files in system temp directory."""
    temp_dir = Path(os.environ.get("TEMP", os.environ.get("TMP", "")))
    if not temp_dir.exists():
        return

    count = 0
    max_items = 200  # Safety limit

    for item in temp_dir.iterdir():
        if count >= max_items:
            break
        try:
            if item.is_file() and is_old_enough(item, keep_days):
                yield CleanupItem(
                    path=item,
                    reason="system temp file",
                    size=item.stat().st_size,
                )
                count += 1
        except (OSError, PermissionError):
            continue


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def scan(keep_days: int, include_system: bool = False) -> CleanupResult:
    """Scan for files to clean."""
    result = CleanupResult()

    # Workspace temp files
    for item in find_tmp_files(WORKSPACE, keep_days):
        result.add(item)

    # Screenshots
    for item in find_screenshot_files(WORKSPACE, keep_days):
        result.add(item)

    # Python cache
    for item in find_python_cache(WORKSPACE):
        result.add(item)

    # Webfetch cache
    for item in find_webfetch_cache(keep_days):
        result.add(item)

    # Old logs
    for item in find_old_logs(WORKSPACE, keep_days):
        result.add(item)

    # System temp (optional)
    if include_system:
        for item in find_system_temp(keep_days):
            result.add(item)

    return result


def execute_cleanup(result: CleanupResult, dry_run: bool = True) -> CleanupResult:
    """Execute the cleanup, deleting files."""
    for item in result.items:
        if dry_run:
            continue
        try:
            if item.is_dir:
                shutil.rmtree(item.path, ignore_errors=True)
            else:
                item.path.unlink(missing_ok=True)
            result.deleted += 1
        except (OSError, PermissionError) as e:
            print(f"  ⚠ Failed to delete {item.path}: {e}", file=sys.stderr)
            result.errors += 1

    return result


def print_report(result: CleanupResult, dry_run: bool) -> None:
    """Print cleanup report."""
    mode = "DRY RUN" if dry_run else "EXECUTED"
    print(f"\n{'='*60}")
    print(f"  System Cleanup Report — [{mode}]")
    print(f"{'='*60}\n")

    if not result.items:
        print("  ✨ Nothing to clean! System is tidy.")
        print()
        return

    # Group by reason
    from collections import defaultdict
    groups: dict[str, list[CleanupItem]] = defaultdict(list)
    for item in result.items:
        groups[item.reason].append(item)

    for reason, items in sorted(groups.items()):
        total = sum(i.size for i in items)
        print(f"  📁 {reason} ({len(items)} items, {human_size(total)})")
        # Show first 3 examples
        for item in items[:3]:
            name = item.path.name if len(item.path.name) < 50 else item.path.name[:47] + "..."
            print(f"     • {name} ({human_size(item.size)})")
        if len(items) > 3:
            print(f"     ... and {len(items) - 3} more")
        print()

    print(f"  {'─'*56}")
    print(f"  Total: {len(result.items)} items, {result.total_human}")
    if not dry_run:
        print(f"  Deleted: {result.deleted} | Errors: {result.errors}")
    print(f"{'='*60}\n")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    # Fix Windows console encoding for emoji output
    if sys.platform == "win32":
        import io
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Clean up temp files, caches, and old logs.",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Actually delete files (default is dry run).",
    )
    parser.add_argument(
        "--keep-days",
        type=int,
        default=DEFAULT_KEEP_DAYS,
        help=f"Keep files newer than N days (default: {DEFAULT_KEEP_DAYS}).",
    )
    parser.add_argument(
        "--system",
        action="store_true",
        help="Also clean system temp directory.",
    )

    args = parser.parse_args(argv)

    print(f"🔍 Scanning (keeping files from last {args.keep_days} days)...\n")
    result = scan(keep_days=args.keep_days, include_system=args.system)

    if not args.execute:
        print_report(result, dry_run=True)
        print("  ℹ️  Run with --execute to actually delete these files.")
        return 0

    print(f"🗑️  Deleting {len(result.items)} items...\n")
    execute_cleanup(result, dry_run=False)
    print_report(result, dry_run=False)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
