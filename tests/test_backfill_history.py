import copy
import json
from pathlib import Path

import pytest

from scripts import backfill_history
from scripts import build_history
from validation.validate_feed import FeedValidationError
from validation.validate_feed import validate_feed


CATEGORIES = [
    "EB-1",
    "EB-2",
    "EB-3",
    "EB-3 Other Workers",
    "EB-4",
    "EB-4 Certain Religious Workers",
    "EB-5 Unreserved",
    "EB-5 Rural",
    "EB-5 High Unemployment",
    "EB-5 Infrastructure",
]

COUNTRIES = [
    "China",
    "India",
    "Mexico",
    "Philippines",
    "Rest of World",
]


def make_feed(
    bulletin_month: str,
    *,
    eb2_india_final_action: str = "2013-09-01",
    generated_at: str = "2026-07-29T20:30:00Z",
    retrieved_at: str = "2026-07-29T20:25:00Z",
) -> dict:
    entries = []

    for category in CATEGORIES:
        for country in COUNTRIES:
            final_action_date = "2021-01-01"
            filing_date = "2021-02-01"

            if category == "EB-1" and country == "Rest of World":
                final_action_date = "C"
                filing_date = "C"

            if category == "EB-4" and country == "Mexico":
                final_action_date = "U"
                filing_date = "U"

            if category == "EB-2" and country == "India":
                final_action_date = eb2_india_final_action
                filing_date = "2015-01-15"

            entries.append(
                {
                    "bulletinMonth": bulletin_month,
                    "category": category,
                    "country": country,
                    "finalActionDate": final_action_date,
                    "filingDate": filing_date,
                }
            )

    return {
        "schemaVersion": 1,
        "generatedAt": generated_at,
        "source": {
            "publisher": "U.S. Department of State",
            "bulletinType": "Employment-Based Visa Bulletin",
            "sourceURL": "https://travel.state.gov/example.html",
            "retrievedAt": retrieved_at,
        },
        "entries": entries,
    }


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    path.write_text(
        json.dumps(
            payload,
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


def configure_backfill_paths(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> tuple[Path, Path]:
    root_directory = tmp_path / "repo"
    archive_directory = root_directory / "feeds" / "archive"
    latest_file = root_directory / "feeds" / "latest.json"

    latest_file.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    latest_file.write_text(
        "production latest sentinel\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        backfill_history,
        "ROOT_DIRECTORY",
        root_directory,
    )
    monkeypatch.setattr(
        backfill_history,
        "ARCHIVE_DIRECTORY",
        archive_directory,
    )
    monkeypatch.setattr(
        backfill_history,
        "FIXTURE_DIRECTORY",
        root_directory / "tests" / "fixtures" / "visa-bulletins",
    )
    monkeypatch.setattr(
        backfill_history,
        "LATEST_FILE",
        latest_file,
    )

    return archive_directory, latest_file


def test_historical_generation_never_writes_latest_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    archive_directory, latest_file = configure_backfill_paths(
        monkeypatch,
        tmp_path,
    )
    original_latest = latest_file.read_text(encoding="utf-8")
    bulletin = backfill_history.BulletinBackfill(
        month="2026-06",
        url="https://travel.state.gov/example.html",
    )

    monkeypatch.setattr(
        backfill_history,
        "generate_archive_payload",
        lambda _: make_feed("2026-06-01"),
    )

    backfill_history.process_bulletin(
        bulletin,
        replace_existing=False,
    )

    assert latest_file.read_text(encoding="utf-8") == original_latest
    assert (archive_directory / "2026-06.json").exists()


def test_archive_contains_one_matching_bulletin_month() -> None:
    feed = make_feed("2026-06-01")

    backfill_history.validate_bulletin_payload(
        feed,
        "2026-06-01",
        Path("feeds/archive/2026-06.json"),
    )

    months = {
        entry["bulletinMonth"]
        for entry in feed["entries"]
    }

    assert months == {"2026-06-01"}


def test_filename_month_must_match_bulletin_month() -> None:
    feed = make_feed("2026-05-01")

    with pytest.raises(ValueError, match="must contain only bulletinMonth 2026-06-01"):
        backfill_history.validate_bulletin_payload(
            feed,
            "2026-06-01",
            Path("feeds/archive/2026-06.json"),
        )


def test_duplicate_category_country_month_fails_validation() -> None:
    feed = make_feed("2026-06-01")
    feed["entries"][1] = copy.deepcopy(feed["entries"][0])

    with pytest.raises(FeedValidationError, match="Duplicate"):
        validate_feed(feed)


@pytest.mark.parametrize(
    ("replace_existing", "expected_final_action"),
    [
        (False, "2013-09-01"),
        (True, "2014-01-01"),
    ],
)
def test_existing_archive_identical_is_skipped_and_replacement_is_explicit(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    replace_existing: bool,
    expected_final_action: str,
) -> None:
    archive_directory, _ = configure_backfill_paths(
        monkeypatch,
        tmp_path,
    )
    archive_path = archive_directory / "2026-06.json"
    existing_feed = make_feed(
        "2026-06-01",
        eb2_india_final_action="2013-09-01",
    )
    generated_feed = make_feed(
        "2026-06-01",
        eb2_india_final_action=expected_final_action,
        generated_at="2026-08-01T20:30:00Z",
        retrieved_at="2026-08-01T20:25:00Z",
    )
    bulletin = backfill_history.BulletinBackfill(
        month="2026-06",
        url="https://travel.state.gov/example.html",
    )

    write_json(archive_path, existing_feed)
    before = archive_path.read_text(encoding="utf-8")

    monkeypatch.setattr(
        backfill_history,
        "generate_archive_payload",
        lambda _: generated_feed,
    )

    backfill_history.process_bulletin(
        bulletin,
        replace_existing=replace_existing,
    )

    payload = json.loads(archive_path.read_text(encoding="utf-8"))
    matching = [
        entry
        for entry in payload["entries"]
        if entry["category"] == "EB-2" and entry["country"] == "India"
    ]

    if replace_existing:
        assert matching[0]["finalActionDate"] == "2014-01-01"
    else:
        assert archive_path.read_text(encoding="utf-8") == before


def test_existing_archive_with_different_content_fails_without_replace(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    archive_directory, _ = configure_backfill_paths(
        monkeypatch,
        tmp_path,
    )
    archive_path = archive_directory / "2026-06.json"
    bulletin = backfill_history.BulletinBackfill(
        month="2026-06",
        url="https://travel.state.gov/example.html",
    )

    write_json(
        archive_path,
        make_feed(
            "2026-06-01",
            eb2_india_final_action="2013-09-01",
        ),
    )
    monkeypatch.setattr(
        backfill_history,
        "generate_archive_payload",
        lambda _: make_feed(
            "2026-06-01",
            eb2_india_final_action="2014-01-01",
        ),
    )

    with pytest.raises(ValueError, match="already exists with different"):
        backfill_history.process_bulletin(
            bulletin,
            replace_existing=False,
        )


def test_history_contains_each_archived_month_once_and_is_sorted(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    archive_directory = tmp_path / "archive"
    monkeypatch.setattr(
        build_history,
        "ARCHIVE_DIRECTORY",
        archive_directory,
    )

    write_json(
        archive_directory / "2026-06.json",
        make_feed("2026-06-01"),
    )
    write_json(
        archive_directory / "2026-04.json",
        make_feed("2026-04-01"),
    )

    history = build_history.build_history()
    keys = [
        (
            entry["bulletinMonth"],
            entry["category"].casefold(),
            entry["country"].casefold(),
        )
        for entry in history
    ]

    assert len(history) == 100
    assert len(keys) == len(set(keys))
    assert keys == sorted(keys)
    assert {
        entry["bulletinMonth"]
        for entry in history
    } == {"2026-04-01", "2026-06-01"}
    assert all(
        sum(
            1
            for entry in history
            if (
                entry["bulletinMonth"] == month
                and entry["category"] == category
                and entry["country"] == country
            )
        )
        == 1
        for month in {"2026-04-01", "2026-06-01"}
        for category in CATEGORIES
        for country in COUNTRIES
    )


def test_build_history_rejects_duplicate_entries_across_archives(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    archive_directory = tmp_path / "archive"
    monkeypatch.setattr(
        build_history,
        "ARCHIVE_DIRECTORY",
        archive_directory,
    )

    write_json(
        archive_directory / "2026-06-a.json",
        make_feed("2026-06-01"),
    )
    write_json(
        archive_directory / "2026-06-b.json",
        make_feed("2026-06-01"),
    )

    with pytest.raises(ValueError, match="Duplicate history entry"):
        build_history.build_history()


def test_build_history_reports_malformed_archive_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    archive_directory = tmp_path / "archive"
    monkeypatch.setattr(
        build_history,
        "ARCHIVE_DIRECTORY",
        archive_directory,
    )
    archive_directory.mkdir(
        parents=True,
        exist_ok=True,
    )
    (archive_directory / "broken.json").write_text(
        "{not json",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Invalid JSON"):
        build_history.build_history()


def test_write_history_is_deterministic(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    archive_directory = tmp_path / "archive"
    output_file = tmp_path / "feeds" / "history.json"
    monkeypatch.setattr(
        build_history,
        "ARCHIVE_DIRECTORY",
        archive_directory,
    )
    monkeypatch.setattr(
        build_history,
        "OUTPUT_FILE",
        output_file,
    )

    write_json(
        archive_directory / "2026-06.json",
        make_feed("2026-06-01"),
    )

    history = build_history.build_history()
    build_history.write_history(history)
    first_write = output_file.read_text(encoding="utf-8")
    build_history.write_history(history)
    second_write = output_file.read_text(encoding="utf-8")

    assert second_write == first_write


def test_cutoff_values_remain_valid() -> None:
    feed = make_feed("2026-06-01")
    cutoff_values = {
        value
        for entry in feed["entries"]
        for value in (
            entry["finalActionDate"],
            entry["filingDate"],
        )
    }

    validate_feed(feed)

    assert "C" in cutoff_values
    assert "U" in cutoff_values
    assert "2021-01-01" in cutoff_values


def test_eb2_india_can_be_retrieved_from_generated_history(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    archive_directory = tmp_path / "archive"
    monkeypatch.setattr(
        build_history,
        "ARCHIVE_DIRECTORY",
        archive_directory,
    )
    write_json(
        archive_directory / "2026-06.json",
        make_feed("2026-06-01"),
    )

    history = build_history.build_history()
    matching = [
        entry
        for entry in history
        if (
            entry["bulletinMonth"] == "2026-06-01"
            and entry["category"] == "EB-2"
            and entry["country"] == "India"
        )
    ]

    assert matching == [
        {
            "bulletinMonth": "2026-06-01",
            "category": "EB-2",
            "country": "India",
            "finalActionDate": "2013-09-01",
            "filingDate": "2015-01-15",
        }
    ]
