"""Row level provenance checks for alternative data pipelines: source URL, read time, license and opt out.

    python provenance.py demo                                  no key, free: checks a live SpecStream sample end to end
    python provenance.py check rows.csv --as-of 2026-12-01     checks any CSV or JSON rows, writes accepted and rejected files
    python provenance.py hash suppression.txt > optout.sha256  turns your own opt out list into one way SHA-256 hashes

Each check maps to a question in a FISD style alternative data due diligence questionnaire (provenance and personal data):
  source   every row names an http(s) page it was read from
  time     every row carries a read time (or the delivery states one), not in the future, not older than --max-age-days
  license  the row or the delivery names its license
  opt out  no email, website or phone in the row matches a hash on your suppression list
  lineage  each accepted row gets a SHA-256 of its content, so a later copy can be proved unchanged

Standard library only.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.specstream.ai"
USER_AGENT = "specstream-provenance-kit/1.0"
SOURCE_COLUMNS = ("source_url", "Source", "Source page", "source", "url")
TIME_COLUMNS = ("last_verified_utc", "Read (UTC)", "read_at", "fetched_at", "retrieved_at")
LICENCE_COLUMNS = ("Licence", "License", "licence", "license")
EMAIL_COLUMNS = ("Email", "email")
WEBSITE_COLUMNS = ("Website", "website", "Domain", "domain", "subprocessor_domain", "provider_domain")
PHONE_COLUMNS = ("Phone", "phone")


def normalize(kind: str, value: str) -> str:
    value = (value or "").strip()
    if kind == "email":
        return value.lower()
    if kind == "website":
        host = urllib.parse.urlsplit(value if "//" in value else "//" + value).hostname or ""
        return host.lower().removeprefix("www.")
    if kind == "phone":
        digits = re.sub(r"\D", "", value)
        return ("+" + digits) if digits else ""
    raise ValueError(kind)


def key(kind: str, value: str) -> str | None:
    """One way hash of one identifier: SHA-256 of kind, a zero byte and the normalized value."""
    norm = normalize(kind, value)
    return hashlib.sha256(f"{kind}\x00{norm}".encode()).hexdigest() if norm else None


def _first(row: dict, names: tuple[str, ...]) -> str:
    for name in names:
        if row.get(name):
            return str(row[name])
    return ""


def _parse_time(text: str) -> dt.datetime | None:
    text = text.strip()
    if not text:
        return None
    try:
        when = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=dt.timezone.utc)


def check_row(row: dict, *, as_of: dt.datetime | None, licence: str, max_age_days: int, optout: set[str], now: dt.datetime) -> list[str]:
    problems = []
    source = _first(row, SOURCE_COLUMNS)
    parts = urllib.parse.urlsplit(source)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        problems.append("source: no http(s) source URL")
    when = _parse_time(_first(row, TIME_COLUMNS)) or as_of
    if when is None:
        problems.append("time: no read time on the row and no --as-of for the delivery")
    elif when > now + dt.timedelta(minutes=5):
        problems.append(f"time: read time {when.isoformat()} is in the future")
    elif (now - when).days > max_age_days:
        problems.append(f"time: read {(now - when).days} days ago, over {max_age_days}")
    if not (_first(row, LICENCE_COLUMNS) or licence):
        problems.append("license: no license on the row and no --license for the delivery")
    for kind, columns in (("email", EMAIL_COLUMNS), ("website", WEBSITE_COLUMNS), ("phone", PHONE_COLUMNS)):
        for name in columns:
            k = key(kind, str(row.get(name) or ""))
            if k and k in optout:
                problems.append(f"opt out: {name} matches the suppression list")
    return problems


def row_hash(row: dict) -> str:
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def run(rows: list[dict], *, out: Path, as_of: dt.datetime | None = None, licence: str = "", max_age_days: int = 400,
        optout: set[str] | None = None) -> dict:
    now = dt.datetime.now(dt.timezone.utc)
    accepted, rejected, reasons = [], [], {}
    for row in rows:
        problems = check_row(row, as_of=as_of, licence=licence, max_age_days=max_age_days, optout=optout or set(), now=now)
        if problems:
            rejected.append({**row, "_problems": "; ".join(problems)})
            for check in {p.split(":")[0] for p in problems}:
                reasons[check] = reasons.get(check, 0) + 1
        else:
            accepted.append({**row, "_row_sha256": row_hash(row)})
    out.mkdir(parents=True, exist_ok=True)
    _write(out / "accepted.csv", accepted)
    _write(out / "rejected.csv", rejected)
    manifest = {
        "checked_at": now.isoformat(timespec="seconds"),
        "rows": len(rows), "accepted": len(accepted), "rejected": len(rejected), "rejected_by_check": reasons,
        "accepted_file_sha256": hashlib.sha256((out / "accepted.csv").read_bytes()).hexdigest(),
        "source_hosts": sorted({urllib.parse.urlsplit(_first(r, SOURCE_COLUMNS)).hostname or "" for r in accepted} - {""})[:50],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def _write(path: Path, rows: list[dict]) -> None:
    columns = list(dict.fromkeys(k for r in rows for k in r)) or ["empty"]
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)


def load_rows(path: Path) -> list[dict]:
    if path.suffix == ".json":
        data = json.loads(path.read_text())
        return data["rows"] if isinstance(data, dict) else data
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def load_optout(path: Path | None) -> set[str]:
    if not path:
        return set()
    return {ln.strip() for ln in path.read_text().splitlines() if re.fullmatch(r"[0-9a-f]{64}", ln.strip())}


def _sample(page: str) -> dict:
    url = f"{API}/v1/data/lists/sample?" + urllib.parse.urlencode({"page": page})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=60) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as error:
        raise SystemExit(f"HTTP {error.code} on the sample call: {error.read()[:200].decode(errors='replace')}") from None


def demo() -> None:
    data = _sample("/data/manufacturers/country/germany")
    rows = [{k: v for k, v in r.items() if not k.startswith("_")} for r in data["rows"]]
    release = _parse_time(rows[0].get("Overture release date", "")) if rows else None
    # Suppose the company in the first row asked to be left out: its website goes on your list as a hash only.
    optout = {key("website", rows[0]["Website"])} if rows and rows[0].get("Website") else set()
    manifest = run(rows, out=Path("checked"), as_of=release, optout=optout)
    print(f"{data['title']}: {manifest['rows']} rows checked, {manifest['accepted']} accepted, {manifest['rejected']} rejected {manifest['rejected_by_check']}")
    print(f"read time from the delivery: {release.date() if release else 'none'}; accepted file SHA-256 {manifest['accepted_file_sha256'][:16]}...")
    print("files: checked/accepted.csv, checked/rejected.csv, checked/manifest.json")


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]

    def opt(name: str) -> str:
        return args[args.index(name) + 1] if name in args else ""

    if cmd == "demo":
        demo()
    elif cmd == "hash":
        for line in Path(args[0]).read_text().splitlines():
            value = line.strip()
            if not value or value.startswith("#"):
                continue
            kind = "email" if "@" in value else "phone" if re.fullmatch(r"[+\d\s().]{6,}", value) else "website"
            print(key(kind, value))
    elif cmd == "check":
        as_of = _parse_time(opt("--as-of")) if opt("--as-of") else None
        optout = load_optout(Path(opt("--optout"))) if opt("--optout") else set()
        manifest = run(load_rows(Path(args[0])), out=Path(opt("--out") or "checked"), as_of=as_of, licence=opt("--license"),
                       max_age_days=int(opt("--max-age-days") or 400), optout=optout)
        print(json.dumps(manifest, indent=2))
        return 0 if manifest["rejected"] == 0 else 1
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
