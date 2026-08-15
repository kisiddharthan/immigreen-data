from __future__ import annotations

import argparse
import difflib
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT_DIRECTORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIRECTORY))

from parser.generate_feed import build_feed, write_feed
from parser.visa_bulletin_parser import parse_bulletin_html
from validation.validate_feed import validate_feed


ARCHIVE_DIRECTORY = ROOT_DIRECTORY / "feeds" / "archive"
FIXTURE_DIRECTORY = ROOT_DIRECTORY / "tests" / "fixtures" / "visa-bulletins"
LATEST_FILE = ROOT_DIRECTORY / "feeds" / "latest.json"
EXPECTED_ENTRY_COUNT = 50


@dataclass(frozen=True)
class BulletinBackfill:
    month: str
    url: str
    html_file: Path | None = None

    @property
    def expected_bulletin_month(self) -> str:
        return f"{self.month}-01"

    @property
    def archive_path(self) -> Path:
        return ARCHIVE_DIRECTORY / f"{self.month}.json"

    @property
    def fixture_path(self) -> Path:
        return FIXTURE_DIRECTORY / f"{self.month}-official.html"


BULLETINS = {
    "2025-10": BulletinBackfill(
        month="2025-10",
        url=(
            "https://travel.state.gov/content/travel/en/legal/"
            "visa-law0/visa-bulletin/2026/"
            "visa-bulletin-for-october-2025.html"
        ),
        html_file=Path("fixtures/october-2025-official.html"),
    ),
    "2025-11": BulletinBackfill(
        month="2025-11",
        url=(
            "https://travel.state.gov/content/travel/en/legal/"
            "visa-law0/visa-bulletin/2026/"
            "visa-bulletin-for-november-2025.html"
        ),
        html_file=Path("fixtures/november-2025-official.html"),
    ),
    "2025-12": BulletinBackfill(
        month="2025-12",
        url=(
            "https://travel.state.gov/content/travel/en/legal/"
            "visa-law0/visa-bulletin/2026/"
            "visa-bulletin-for-december-2025.html"
        ),
        html_file=Path("fixtures/december-2025-official.html"),
    ),
    "2026-01": BulletinBackfill(
        month="2026-01",
        url=(
            "https://travel.state.gov/content/travel/en/legal/"
            "visa-law0/visa-bulletin/2026/"
            "visa-bulletin-for-january-2026.html"
        ),
        html_file=Path("fixtures/january-2026-official.html"),
    ),
    "2026-02": BulletinBackfill(
        month="2026-02",
        url=(
            "https://travel.state.gov/content/travel/en/legal/"
            "visa-law0/visa-bulletin/2026/"
            "visa-bulletin-for-february-2026.html"
        ),
        html_file=Path("fixtures/february-2026-official.html"),
    ),
    "2026-03": BulletinBackfill(
        month="2026-03",
        url=(
            "https://travel.state.gov/content/travel/en/legal/"
            "visa-law0/visa-bulletin/2026/"
            "visa-bulletin-for-march-2026.html"
        ),
        html_file=Path("fixtures/march-2026-official.html"),
    ),
    "2026-04": BulletinBackfill(
        month="2026-04",
        url=(
            "https://travel.state.gov/content/travel/en/legal/"
            "visa-law0/visa-bulletin/2026/"
            "visa-bulletin-for-april-2026.html"
        ),
        html_file=Path("fixtures/april-2026-official.html"),
    ),
    "2026-05": BulletinBackfill(
        month="2026-05",
        url=(
            "https://travel.state.gov/content/travel/en/legal/"
            "visa-law0/visa-bulletin/2026/"
            "visa-bulletin-for-may-2026.html"
        ),
        html_file=Path("fixtures/may-2026-official.html"),
    ),
    "2026-06": BulletinBackfill(
        month="2026-06",
        url=(
            "https://travel.state.gov/content/travel/en/legal/"
            "visa-law0/visa-bulletin/2026/"
            "visa-bulletin-for-june-2026.html"
        ),
        html_file=Path("fixtures/june-2026-official.html"),
    ),
    "2026-07": BulletinBackfill(
        month="2026-07",
        url=(
            "https://travel.state.gov/content/travel/en/legal/"
            "visa-law0/visa-bulletin/2026/"
            "visa-bulletin-for-july-2026.html"
        ),
        html_file=Path("tests/fixtures/july-2026-official.html"),
    ),
}


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def comparable_payload(payload: Any) -> Any:
    if not isinstance(payload, dict):
        return payload

    comparable = dict(payload)
    comparable.pop("generatedAt", None)

    source = comparable.get("source")

    if isinstance(source, dict):
        comparable["source"] = dict(source)
        comparable["source"].pop("retrievedAt", None)

    return comparable


def normalized_json(payload: Any) -> str:
    return json.dumps(
        comparable_payload(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def formatted_json(payload: Any) -> list[str]:
    return (
        json.dumps(
            comparable_payload(payload),
            indent=2,
            sort_keys=True,
            ensure_ascii=False,
        )
        + "\n"
    ).splitlines(keepends=True)


def diff_payloads(
    existing_payload: Any,
    generated_payload: Any,
    archive_path: Path,
) -> str:
    return "".join(
        difflib.unified_diff(
            formatted_json(existing_payload),
            formatted_json(generated_payload),
            fromfile=str(archive_path),
            tofile="generated backfill",
        )
    )


def extract_entries(
    payload: Any,
    source: Path,
) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ValueError(
            f"{source} must contain a feed object."
        )

    entries = payload.get("entries")

    if not isinstance(entries, list):
        raise ValueError(
            f"{source} must contain an entries array."
        )

    return entries


def validate_bulletin_payload(
    payload: Any,
    expected_month: str,
    source: Path,
) -> None:
    validate_feed(payload)

    entries = extract_entries(
        payload,
        source,
    )

    if len(entries) != EXPECTED_ENTRY_COUNT:
        raise ValueError(
            f"{source} must contain {EXPECTED_ENTRY_COUNT} "
            f"entries. Found {len(entries)}."
        )

    months = {
        entry.get("bulletinMonth")
        for entry in entries
    }

    if months != {expected_month}:
        formatted = ", ".join(
            sorted(str(month) for month in months)
        )

        raise ValueError(
            f"{source} must contain only bulletinMonth "
            f"{expected_month}. Found: {formatted}"
        )


def validate_html_content(
    html: str,
    bulletin: BulletinBackfill,
    source: Path | str,
) -> None:
    bulletin_month, entries = parse_bulletin_html(html)

    if bulletin_month.isoformat() != bulletin.expected_bulletin_month:
        raise ValueError(
            f"{source} is for bulletinMonth "
            f"{bulletin_month.isoformat()}, expected "
            f"{bulletin.expected_bulletin_month}."
        )

    if len(entries) != EXPECTED_ENTRY_COUNT:
        raise ValueError(
            f"{source} must parse to {EXPECTED_ENTRY_COUNT} "
            f"employment-based entries. Found {len(entries)}."
        )


def read_verified_fixture(
    path: Path,
    bulletin: BulletinBackfill,
) -> str:
    html = path.read_text(encoding="utf-8")
    validate_html_content(
        html,
        bulletin,
        path,
    )

    return html


def resolve_html_file(
    bulletin: BulletinBackfill,
) -> Path | None:
    fixture_path = bulletin.fixture_path

    if fixture_path.exists():
        read_verified_fixture(
            fixture_path,
            bulletin,
        )

        return fixture_path

    if bulletin.html_file is not None:
        legacy_path = ROOT_DIRECTORY / bulletin.html_file

        if legacy_path.exists():
            html = read_verified_fixture(
                legacy_path,
                bulletin,
            )
            fixture_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            fixture_path.write_text(
                html,
                encoding="utf-8",
            )

            print(
                "Saved verified fixture: "
                f"{fixture_path.relative_to(ROOT_DIRECTORY)}"
            )

            return fixture_path

    print(
        "Skipping missing official fixture: "
        f"{fixture_path.relative_to(ROOT_DIRECTORY)}"
    )

    return None


def ensure_latest_not_destination(
    archive_path: Path,
) -> None:
    if archive_path.resolve() == LATEST_FILE.resolve():
        raise ValueError(
            "Backfill destination resolved to feeds/latest.json. "
            "Historical backfill may only write to feeds/archive."
        )


def generate_archive_payload(
    bulletin: BulletinBackfill,
) -> dict | None:
    html_file = resolve_html_file(bulletin)

    if html_file is None:
        return None

    print(f"Generating {bulletin.month} from {bulletin.url}")
    print(f"Using local fixture: {html_file.relative_to(ROOT_DIRECTORY)}")

    payload = build_feed(
        source_url=bulletin.url,
        html_file=html_file,
    )

    validate_bulletin_payload(
        payload,
        bulletin.expected_bulletin_month,
        Path("generated backfill"),
    )

    return payload


def process_bulletin(
    bulletin: BulletinBackfill,
    *,
    replace_existing: bool,
) -> str:
    archive_path = bulletin.archive_path
    ensure_latest_not_destination(archive_path)

    print()
    print(f"Processing {bulletin.month}")
    print(f"Destination: {archive_path.relative_to(ROOT_DIRECTORY)}")

    generated_payload = generate_archive_payload(bulletin)

    if generated_payload is None:
        return "missing_fixture"

    if archive_path.exists():
        existing_payload = load_json(archive_path)
        validate_bulletin_payload(
            existing_payload,
            bulletin.expected_bulletin_month,
            archive_path,
        )

        if normalized_json(existing_payload) == normalized_json(generated_payload):
            print(f"Archive already valid: {archive_path.name}")
            return "skipped_existing"

        difference = diff_payloads(
            existing_payload,
            generated_payload,
            archive_path,
        )

        if not replace_existing:
            raise ValueError(
                f"{archive_path.name} already exists with different "
                "content. Review the diff below and rerun with "
                "--replace-existing only if replacement is intended.\n"
                f"{difference}"
            )

        print(f"Replacing existing archive: {archive_path.name}")
        print(difference)

    write_feed(
        generated_payload,
        archive_path,
    )

    print(f"Wrote archive: {archive_path.name}")

    return "generated"


def run_python_script(
    relative_path: str,
) -> None:
    command = [
        sys.executable,
        str(ROOT_DIRECTORY / relative_path),
    ]

    print()
    print("$", " ".join(command))

    subprocess.run(
        command,
        cwd=ROOT_DIRECTORY,
        check=True,
    )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Backfill historical employment-based Visa Bulletin "
            "archives without writing feeds/latest.json."
        )
    )

    parser.add_argument(
        "months",
        nargs="*",
        choices=sorted(BULLETINS),
        help=(
            "Bulletin month(s) to backfill as YYYY-MM. "
            "Defaults to all configured FY2026 months."
        ),
    )

    parser.add_argument(
        "--replace-existing",
        action="store_true",
        help=(
            "Replace an existing archive if generated content differs. "
            "Without this flag, differences stop the backfill."
        ),
    )

    return parser.parse_args()


def selected_bulletins(
    months: list[str],
) -> list[BulletinBackfill]:
    selected_months = months or sorted(BULLETINS)

    return [
        BULLETINS[month]
        for month in selected_months
    ]


def main() -> int:
    arguments = parse_arguments()

    ARCHIVE_DIRECTORY.mkdir(
        parents=True,
        exist_ok=True,
    )

    try:
        generated_months: list[str] = []
        skipped_existing_months: list[str] = []
        missing_fixture_months: list[str] = []

        for bulletin in selected_bulletins(arguments.months):
            result = process_bulletin(
                bulletin,
                replace_existing=arguments.replace_existing,
            )

            if result == "generated":
                generated_months.append(bulletin.month)
            elif result == "skipped_existing":
                skipped_existing_months.append(bulletin.month)
            elif result == "missing_fixture":
                missing_fixture_months.append(bulletin.month)

        if generated_months or skipped_existing_months:
            run_python_script("scripts/build_history.py")
            run_python_script("scripts/validate_feeds.py")
        else:
            print()
            print("No archives were generated or verified.")

        print()
        print("HISTORICAL BACKFILL PASSED")
        print(
            "Generated archives: "
            f"{', '.join(generated_months) or 'none'}"
        )
        print(
            "Existing valid archives: "
            f"{', '.join(skipped_existing_months) or 'none'}"
        )
        print(
            "Months requiring fixtures: "
            f"{', '.join(missing_fixture_months) or 'none'}"
        )

        return 0

    except Exception as error:
        print()
        print(
            f"HISTORICAL BACKFILL FAILED: {error}",
            file=sys.stderr,
        )

        return 1


if __name__ == "__main__":
    raise SystemExit(main())
