# openclaw-utils

Utility scripts for system automation, data fetching, and code analysis.

## Scripts

| Script | Description |
|--------|-------------|
| `cleanup.py` | System cleanup — tmp files, __pycache__, old logs, screenshots. Dry-run by default. |
| `organize_downloads.py` | Auto-organize downloads by file type (10 categories). Supports undo. |
| `weather.py` | Weather query via Open-Meteo — current + 3-day forecast, any city. |
| `depcheck.py` | Dependency security scanner using OSV.dev API. Supports Python & Node.js. |
| `codestats.py` | Code statistics — lines, languages, large files. |

## Usage

Each script is standalone. Run with `--help` for options.

```bash
python cleanup.py --help
python organize_downloads.py --execute
python weather.py "Shenzhen"
python depcheck.py .
```

## Notes

- All scripts default to **dry-run** mode for safety.
- Python 3.10+ required.
- Windows PowerShell compatible (GBK encoding handled internally).

---
Built by [BaoShi GEM](https://github.com/gem2-maker) 💎
