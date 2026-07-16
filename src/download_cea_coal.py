"""
Downloads the CEA Daily Coal Stock Report from npp.gov.in for a range of dates.

WHY THIS EXISTS
----------------
npp.gov.in publishes one file per day at a predictable URL. There is no
bulk-download or API — this script just loops over dates and fetches each
file. The report format has changed over time (.xlsx recently, .xls or
.pdf for older dates), so for each date we try xlsx, then xls, then pdf.

WHAT YOU GET
------------
- raw_downloads/<date>.xlsx (or .xls/.pdf) — the untouched files, one per day
- a log at the end telling you which dates succeeded, failed, or were skipped

WHAT THIS DOES NOT DO
----------------------
This script only downloads and saves raw files. It does NOT parse them into
a clean table yet — the internal sheet layout needs to be inspected first
(open 2-3 files by hand and check column names / header row before writing
a parser, since gov report formats are rarely consistent day to day).

HOW TO RUN
----------
    python download_cea_coal.py --start 2026-04-01 --end 2026-07-10

Adjust --start/--end to the window you actually need (recommend starting
with ~30-60 recent days, since those are most likely to be clean .xlsx).

NOTE: this must be run on YOUR machine with normal internet access.
It cannot be run inside Claude's sandbox — that environment blocks
npp.gov.in at the network level (confirmed via curl: HTTP 403,
x-deny-reason: host_not_allowed), which is unrelated to whether the
files actually exist. Don't reuse a "not_found" result that came from
inside the sandbox as evidence the archive doesn't go back that far.

Requires: pip install requests
"""

import argparse
import time
from datetime import datetime, timedelta
from pathlib import Path

import requests

BASE_URL = "https://npp.gov.in/public-reports/cea/daily/fuel"
OUTPUT_DIR = Path("raw_downloads")
# Be a polite scraper: gov servers are not built for hammering.
DELAY_BETWEEN_REQUESTS_SEC = 1.0
TIMEOUT_SEC = 20
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
}


def build_url(date: datetime, ext: str) -> str:
    """
    URL pattern observed on npp.gov.in:
      .../fuel/{DD-MM-YYYY}/dailyCoal1-{YYYY-MM-DD}.{ext}
    Example:
      .../fuel/10-07-2026/dailyCoal1-2026-07-10.xlsx
    """
    date_path = date.strftime("%d-%m-%Y")
    filename = f"dailyCoal1-{date.strftime('%Y-%m-%d')}.{ext}"
    return f"{BASE_URL}/{date_path}/{filename}"


def try_download(date: datetime, out_dir: Path) -> tuple[str, str]:
    """
    Tries xlsx, then xls, then pdf for a given date.
    Returns (status, detail) where status is one of:
      "ok", "not_found", "error"
    """
    for ext in ("xlsx", "xls", "pdf"):
        url = build_url(date, ext)
        try:
            resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT_SEC)
        except requests.RequestException as exc:
            # Network hiccup — treat as retryable error, don't count as "not found"
            return "error", f"{ext}: {exc}"

        if resp.status_code == 200 and len(resp.content) > 500:
            # crude sanity check: a real report file should be more than 500 bytes
            out_path = out_dir / f"{date.strftime('%Y-%m-%d')}.{ext}"
            out_path.write_bytes(resp.content)
            return "ok", ext
        # 404 or too-small response -> try the next extension silently

    return "not_found", "tried xlsx/xls/pdf, none worked"


def daterange(start: datetime, end: datetime):
    days = (end - start).days
    for i in range(days + 1):
        yield start + timedelta(days=i)


def main():
    parser = argparse.ArgumentParser(description="Download CEA daily coal reports")
    parser.add_argument("--start", required=True, help="YYYY-MM-DD")
    parser.add_argument("--end", required=True, help="YYYY-MM-DD")
    parser.add_argument("--out", default=str(OUTPUT_DIR), help="output directory")
    args = parser.parse_args()

    start = datetime.strptime(args.start, "%Y-%m-%d")
    end = datetime.strptime(args.end, "%Y-%m-%d")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    results = {"ok": [], "not_found": [], "error": []}

    for date in daterange(start, end):
        status, detail = try_download(date, out_dir)
        results[status].append((date.strftime("%Y-%m-%d"), detail))
        print(f"{date.strftime('%Y-%m-%d')}: {status} ({detail})")
        time.sleep(DELAY_BETWEEN_REQUESTS_SEC)

    print("\n=== SUMMARY ===")
    print(f"Downloaded: {len(results['ok'])}")
    print(f"Not found:  {len(results['not_found'])}")
    print(f"Errors:     {len(results['error'])}")

    if results["not_found"]:
        print("\nDates with no file found (check manually / archive may not go this far back):")
        for d, _ in results["not_found"][:10]:
            print(f"  - {d}")
        if len(results["not_found"]) > 10:
            print(f"  ... and {len(results['not_found']) - 10} more")

    if results["error"]:
        print("\nDates that errored (network issue — rerun the script for just these):")
        for d, detail in results["error"][:10]:
            print(f"  - {d}: {detail}")


if __name__ == "__main__":
    main()
