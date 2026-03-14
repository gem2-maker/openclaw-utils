#!/usr/bin/env python3
"""
Code statistics tool - count lines, files, language distribution.
Similar to cloc but simpler.
"""
import os
import sys
import argparse
from collections import defaultdict
from pathlib import Path

# Extension -> Language name mapping
LANG_MAP = {
    '.py': 'Python',
    '.js': 'JavaScript',
    '.ts': 'TypeScript',
    '.jsx': 'JSX',
    '.tsx': 'TSX',
    '.java': 'Java',
    '.c': 'C',
    '.h': 'C/C++ Header',
    '.cpp': 'C++',
    '.hpp': 'C++ Header',
    '.cs': 'C#',
    '.go': 'Go',
    '.rs': 'Rust',
    '.rb': 'Ruby',
    '.php': 'PHP',
    '.swift': 'Swift',
    '.kt': 'Kotlin',
    '.scala': 'Scala',
    '.r': 'R',
    '.m': 'Objective-C',
    '.sh': 'Shell',
    '.bash': 'Bash',
    '.ps1': 'PowerShell',
    '.bat': 'Batch',
    '.cmd': 'Batch',
    '.sql': 'SQL',
    '.html': 'HTML',
    '.htm': 'HTML',
    '.css': 'CSS',
    '.scss': 'SCSS',
    '.sass': 'Sass',
    '.less': 'Less',
    '.xml': 'XML',
    '.json': 'JSON',
    '.yaml': 'YAML',
    '.yml': 'YAML',
    '.toml': 'TOML',
    '.md': 'Markdown',
    '.txt': 'Text',
    '.rst': 'reStructuredText',
    '.tex': 'LaTeX',
    '.vue': 'Vue',
    '.svelte': 'Svelte',
    '.lua': 'Lua',
    '.pl': 'Perl',
    '.ex': 'Elixir',
    '.exs': 'Elixir',
    '.erl': 'Erlang',
    '.clj': 'Clojure',
    '.dart': 'Dart',
    '.mjs': 'JavaScript',
    '.cjs': 'JavaScript',
}

# Directories to skip
SKIP_DIRS = {
    'node_modules', '.git', '__pycache__', 'vendor', 'dist', 'build',
    '.venv', 'venv', '.tox', 'target', '.idea', '.vscode', 'bin', 'obj',
    'tmp', 'temp', 'coverage', '.pytest_cache', 'site-packages'
}

def count_lines(path):
    """Count lines in a file, ignoring binary files."""
    try:
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            return sum(1 for _ in f)
    except (IOError, OSError):
        return 0

def is_skip_dir(parts):
    """Check if any part of path matches skip dirs."""
    return any(part in SKIP_DIRS for part in parts)

def main():
    parser = argparse.ArgumentParser(description='Code statistics')
    parser.add_argument('path', nargs='?', default='.', help='Directory to scan')
    parser.add_argument('--top', type=int, default=10, help='Number of top files to show')
    args = parser.parse_args()

    root = Path(args.path).resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        sys.exit(1)

    print(f"\nCode Statistics: {root}\n" + "="*60)

    files = []
    by_lang = defaultdict(lambda: {'files': 0, 'lines': 0})
    total_files = 0
    total_lines = 0

    # Walk the tree
    for dirpath, dirnames, filenames in os.walk(root):
        # Modify dirnames in-place to skip directories (os.walk respects that)
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]

        for fname in filenames:
            fpath = Path(dirpath) / fname
            rel_parts = fpath.relative_to(root).parts
            if any(part in SKIP_DIRS for part in rel_parts[:-1]):
                continue

            ext = fpath.suffix.lower()
            lang = LANG_MAP.get(ext, ext.lstrip('.') or 'unknown')

            lines = count_lines(fpath)

            total_files += 1
            total_lines += lines

            by_lang[lang]['files'] += 1
            by_lang[lang]['lines'] += lines

            files.append({
                'path': str(fpath.relative_to(root)),
                'lang': lang,
                'lines': lines,
                'size': fpath.stat().st_size if fpath.exists() else 0
            })

    # Summary
    print(f"Total Files: {total_files}")
    print(f"Total Lines: {total_lines}")
    print()

    # Language breakdown
    print("Language Breakdown:")
    print("-"*60)
    print(f"{'Language':<20} {'Files':>8} {'Lines':>10} {'%':>8}")
    print("-"*60)

    sorted_langs = sorted(by_lang.items(), key=lambda kv: kv[1]['lines'], reverse=True)
    for lang, info in sorted_langs:
        pct = (info['lines'] / total_lines * 100) if total_lines > 0 else 0
        print(f"{lang:<20} {info['files']:>8} {info['lines']:>10} {pct:>7.1f}%")

    print()

    # Top files
    print(f"Top {args.top} Files by Lines:")
    print("-"*60)
    top_files = sorted(files, key=lambda f: f['lines'], reverse=True)[:args.top]
    for tf in top_files:
        print(f"{tf['lines']:>6} lines | {tf['path']}")

    print("\n" + "="*60 + "\n")

if __name__ == '__main__':
    main()
