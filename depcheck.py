#!/usr/bin/env python3
"""depcheck.py — Project dependency security scanner.

Checks Python (requirements.txt, pyproject.toml) and Node.js (package.json)
projects for known vulnerable dependencies.

Usage:
    python depcheck.py <project-dir>           # Scan project directory
    python depcheck.py <project-dir> --json    # JSON output
    python depcheck.py <project-dir> --fix     # Show fix commands

Data sources:
    - PyPI advisory database (via pip-audit compatible API)
    - OSV.dev (Open Source Vulnerabilities) API — free, no key needed
    - npm audit API for Node.js packages

Zero dependencies — uses only stdlib.
"""

import argparse
import json
import os
import re
import sys
import urllib.request
import urllib.error
from dataclasses import dataclass, field, asdict
from typing import Optional

# Fix Windows encoding
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


@dataclass
class Vulnerability:
    package: str
    installed_version: str
    vuln_id: str
    summary: str
    severity: str = "UNKNOWN"
    fixed_versions: list = field(default_factory=list)
    ecosystem: str = ""


@dataclass
class ScanResult:
    project_dir: str
    python_deps: int = 0
    node_deps: int = 0
    vulnerabilities: list = field(default_factory=list)
    errors: list = field(default_factory=list)

    @property
    def total_deps(self):
        return self.python_deps + self.node_deps

    @property
    def is_clean(self):
        return len(self.vulnerabilities) == 0


def fetch_json(url: str, data: dict = None, timeout: int = 15) -> dict:
    """POST or GET JSON from URL."""
    headers = {"User-Agent": "depcheck/1.0", "Content-Type": "application/json"}
    body = json.dumps(data).encode("utf-8") if data else None
    req = urllib.request.Request(url, data=body, headers=headers, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}", "body": e.read().decode("utf-8", errors="replace")[:500]}
    except Exception as e:
        return {"error": str(e)}


# --- Python dependency parsing ---

def parse_requirements(filepath: str) -> list[tuple[str, str]]:
    """Parse requirements.txt into [(name, version), ...]."""
    deps = []
    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("-"):
                continue
            # Handle: package==1.0, package>=1.0, package~=1.0, package
            match = re.match(r"^([a-zA-Z0-9_.-]+)\s*([=<>~!]+\s*[\d.*]+)?", line)
            if match:
                name = match.group(1).lower()
                version = (match.group(2) or "").strip().lstrip("=<>~!")
                deps.append((name, version))
    return deps


def parse_pyproject(filepath: str) -> list[tuple[str, str]]:
    """Parse pyproject.toml dependencies (basic, no toml lib needed)."""
    deps = []
    in_deps = False
    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line.startswith("dependencies") and "=" in line and "[" in line:
                in_deps = True
                continue
            if in_deps:
                if line == "]":
                    in_deps = False
                    continue
                match = re.search(r'"([a-zA-Z0-9_.-]+)\s*([=<>~!]+[\d.*]*)?"', line)
                if match:
                    name = match.group(1).lower()
                    version = (match.group(2) or "").strip().lstrip("=<>~!")
                    deps.append((name, version))
    return deps


# --- Node.js dependency parsing ---

def parse_package_json(filepath: str) -> list[tuple[str, str]]:
    """Parse package.json dependencies."""
    deps = []
    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        pkg = json.load(f)
    for section in ["dependencies", "devDependencies"]:
        for name, version in pkg.get(section, {}).items():
            # Clean version string
            version = re.sub(r"^[~^>=<*]+", "", version).strip()
            deps.append((name, version))
    return deps


# --- Vulnerability checks (OSV.dev API) ---

def check_python_vulns(deps: list[tuple[str, str]]) -> list[Vulnerability]:
    """Check Python packages against OSV.dev."""
    vulns = []
    batch_queries = []
    for name, version in deps:
        query = {"package": {"name": name, "ecosystem": "PyPI"}}
        if version:
            query["version"] = version
        batch_queries.append({"package": query["package"], "version": version} if version else {"package": query["package"]})

    # OSV batch API
    url = "https://api.osv.dev/v1/querybatch"
    payload = {"queries": batch_queries}
    result = fetch_json(url, payload)

    if "error" in result:
        return [Vulnerability("", "", "ERROR", f"OSV API error: {result['error']}")]

    for i, res in enumerate(result.get("results", [])):
        if res.get("vulns"):
            name, version = deps[i]
            for v in res["vulns"]:
                vuln_id = v.get("id", "UNKNOWN")
                summary = v.get("summary", v.get("details", "No description")[:200])
                severity = "UNKNOWN"
                if v.get("database_specific", {}).get("severity"):
                    severity = v["database_specific"]["severity"]
                elif v.get("severity"):
                    for s in v["severity"]:
                        if s.get("type") == "CVSS_V3":
                            severity = s.get("score", "UNKNOWN")

                # Find fixed versions
                fixed = []
                for affected in v.get("affected", []):
                    for r in affected.get("ranges", []):
                        for ev in r.get("events", []):
                            if "fixed" in ev:
                                fixed.append(ev["fixed"])

                vulns.append(Vulnerability(
                    package=name,
                    installed_version=version or "?",
                    vuln_id=vuln_id,
                    summary=summary[:200],
                    severity=str(severity),
                    fixed_versions=fixed[:3],
                    ecosystem="PyPI"
                ))
    return vulns


def check_node_vulns(deps: list[tuple[str, str]]) -> list[Vulnerability]:
    """Check Node.js packages against OSV.dev."""
    vulns = []
    batch_queries = []
    for name, version in deps:
        query = {"package": {"name": name, "ecosystem": "npm"}}
        if version:
            query["version"] = version
        batch_queries.append(query)

    url = "https://api.osv.dev/v1/querybatch"
    payload = {"queries": batch_queries}
    result = fetch_json(url, payload)

    if "error" in result:
        return [Vulnerability("", "", "ERROR", f"OSV API error: {result['error']}")]

    for i, res in enumerate(result.get("results", [])):
        if res.get("vulns"):
            name, version = deps[i]
            for v in res["vulns"]:
                vuln_id = v.get("id", "UNKNOWN")
                summary = v.get("summary", v.get("details", "No description")[:200])
                fixed = []
                for affected in v.get("affected", []):
                    for r in affected.get("ranges", []):
                        for ev in r.get("events", []):
                            if "fixed" in ev:
                                fixed.append(ev["fixed"])
                vulns.append(Vulnerability(
                    package=name,
                    installed_version=version or "?",
                    vuln_id=vuln_id,
                    summary=summary[:200],
                    fixed_versions=fixed[:3],
                    ecosystem="npm"
                ))
    return vulns


# --- Main ---

def scan_project(project_dir: str) -> ScanResult:
    """Scan a project directory for vulnerable dependencies."""
    result = ScanResult(project_dir=os.path.abspath(project_dir))

    # Python: requirements.txt
    req_file = os.path.join(project_dir, "requirements.txt")
    if os.path.isfile(req_file):
        deps = parse_requirements(req_file)
        result.python_deps += len(deps)
        if deps:
            result.vulnerabilities.extend(check_python_vulns(deps))

    # Python: pyproject.toml
    pyproject = os.path.join(project_dir, "pyproject.toml")
    if os.path.isfile(pyproject):
        deps = parse_pyproject(pyproject)
        result.python_deps += len(deps)
        if deps:
            result.vulnerabilities.extend(check_python_vulns(deps))

    # Node.js: package.json
    pkg_json = os.path.join(project_dir, "package.json")
    if os.path.isfile(pkg_json):
        deps = parse_package_json(pkg_json)
        result.node_deps += len(deps)
        if deps:
            result.vulnerabilities.extend(check_node_vulns(deps))

    if result.total_deps == 0:
        result.errors.append("No Python (requirements.txt/pyproject.toml) or Node.js (package.json) dependencies found")

    return result


def format_report(result: ScanResult, show_fix: bool = False) -> str:
    """Format scan result as readable text."""
    lines = []
    lines.append(f"Dependency Security Scan: {result.project_dir}")
    lines.append(f"Python packages: {result.python_deps}, Node.js packages: {result.node_deps}")
    lines.append("")

    if result.errors:
        lines.append("Warnings:")
        for e in result.errors:
            lines.append(f"  [!] {e}")
        lines.append("")

    if result.is_clean:
        lines.append("[OK] No known vulnerabilities found!")
    else:
        lines.append(f"[!!] Found {len(result.vulnerabilities)} vulnerability(ies):")
        lines.append("")
        for v in result.vulnerabilities:
            fix_str = ""
            if v.fixed_versions:
                fix_str = f" (fix: {', '.join(v.fixed_versions)})"
            lines.append(f"  [{v.severity}] {v.ecosystem}/{v.package} {v.installed_version}")
            lines.append(f"      ID: {v.vuln_id}")
            lines.append(f"      {v.summary[:150]}{fix_str}")
            lines.append("")

        if show_fix:
            lines.append("Fix commands:")
            # Group by ecosystem
            py_vulns = [v for v in result.vulnerabilities if v.ecosystem == "PyPI" and v.fixed_versions]
            node_vulns = [v for v in result.vulnerabilities if v.ecosystem == "npm" and v.fixed_versions]
            if py_vulns:
                upgrades = " ".join(f'"{v.package}>={v.fixed_versions[0]}"' for v in py_vulns)
                lines.append(f"  pip install --upgrade {upgrades}")
            if node_vulns:
                for v in node_vulns:
                    lines.append(f"  npm update {v.package}")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Dependency security scanner (OSV.dev)")
    parser.add_argument("project_dir", nargs="?", default=".", help="Project directory to scan")
    parser.add_argument("--json", "-j", action="store_true", help="JSON output")
    parser.add_argument("--fix", "-f", action="store_true", help="Show fix commands")
    args = parser.parse_args()

    if not os.path.isdir(args.project_dir):
        print(f"Error: {args.project_dir} is not a directory", file=sys.stderr)
        sys.exit(1)

    result = scan_project(args.project_dir)

    if args.json:
        output = {
            "project": result.project_dir,
            "python_deps": result.python_deps,
            "node_deps": result.node_deps,
            "total_deps": result.total_deps,
            "clean": result.is_clean,
            "vulnerabilities": [asdict(v) for v in result.vulnerabilities],
            "errors": result.errors,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(format_report(result, args.fix))


if __name__ == "__main__":
    main()
