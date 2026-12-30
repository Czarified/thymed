"""Tests for Journal pages: saving, loading, rebuilding and syncing."""

import json
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path

import pytest

import thymed
from thymed import ThymedError
from thymed import journal as pages
from thymed.journal import JournalPage, JournalRow, Punch


DAY = date(2026, 11, 2)


def at(hour: int, minute: int = 0, second: int = 0, day: date = DAY) -> datetime:
    """A datetime on the test day."""
    return datetime(day.year, day.month, day.day, hour, minute, second)


@pytest.fixture
def journal_env(tmp_path: Path) -> Iterator[Path]:
    """Point Thymed at throwaway data, charges and journal files."""
    data_file = tmp_path / "data.dat"
    charges_file = tmp_path / "charges.json"
    journal_file = tmp_path / "journal.json"
    data_file.write_text("{}")
    charges_file.write_text(
        json.dumps(
            {
                str(i): {
                    "name": n,
                    "description": "",
                    "id": i,
                    "__type__": "ChargeCode",
                }
                for i, n in ((1, "One"), (2, "Two"))
            }
        )
    )
    orig = (thymed._DATA, thymed._CHARGES, thymed._JOURNAL)
    thymed._DATA, thymed._CHARGES, thymed._JOURNAL = (
        data_file,
        charges_file,
        journal_file,
    )
    yield tmp_path
    thymed._DATA, thymed._CHARGES, thymed._JOURNAL = orig


def store(punches: dict[str, list[tuple[datetime, ...]]]) -> None:
    """Write ``{code: [(in, out?), ...]}`` straight to the punch file."""
    data = {
        code: [[moment.isoformat() for moment in times] for times in entries]
        for code, entries in punches.items()
    }
    thymed._DATA.write_text(json.dumps(data))


def stored(code: int) -> list[tuple[datetime, ...]]:
    """The punches of one code, as read back by ChargeCode."""
    charge = thymed.get_code(code)
    assert isinstance(charge, thymed.ChargeCode)
    return charge.times


# Parsing and rounding


def test_parse_and_round() -> None:
    """Parsing accepts both formats and rounding goes to the nearest minute."""
    assert pages.parse_time(" ") is None
    assert pages.parse_time("0815") == pages.parse_time("08:15")
    with pytest.raises(ValueError, match="Invalid time"):
        pages.parse_time("2561")
    assert pages.parse_date("20261102") == DAY
    with pytest.raises(ValueError, match="Invalid date"):
        pages.parse_date("2026-13-01")
    assert pages.round_minute(at(9, 59, 45)) == at(10)
    assert pages.round_minute(at(10, 0, 29)) == at(10)
    assert pages.round_minute(at(10, 0, 30)) == at(10, 1)


# The Journal file


def test_page_round_trip(journal_env: Path) -> None:
    """Pages survive saving and loading, minus trailing blank rows."""
    page = JournalPage(
        DAY,
        "08:00",
        [
            JournalRow(
                "1", "mtg", "0930", ("1", at(8).isoformat(), at(9, 30).isoformat())
            ),
            JournalRow(None, "", "1000"),
            JournalRow(),
            JournalRow(),
        ],
    )
    assert pages.load_page(DAY) is None
    pages.save_page(page)

    loaded = pages.load_page(DAY)
    assert loaded == JournalPage(DAY, "08:00", page.rows[:2])
    assert JournalPage.from_dict(DAY, page.to_dict()) == loaded
    # The write went through a temp file that is gone now.
    assert [p.name for p in journal_env.iterdir() if "journal" in p.name] == [
        "journal.json"
    ]

    # Another day is kept separately.
    pages.save_page(JournalPage(date(2026, 11, 3), "09:00"))
    assert set(pages.read_journal()) == {"2026-11-02", "2026-11-03"}

    # A blank page removes its day; deleting twice is harmless.
    pages.save_page(JournalPage(DAY, "", [JournalRow()]))
    assert pages.load_page(DAY) is None
    pages.delete_page(DAY)
    assert set(pages.read_journal()) == {"2026-11-03"}


def test_blank_page_never_creates_the_file(journal_env: Path) -> None:
    """Opening and leaving an empty day doesn't litter the folder."""
    pages.save_page(JournalPage(DAY))
    pages.delete_page(DAY)
    assert not thymed._JOURNAL.exists()


def test_bad_journal_files(journal_env: Path) -> None:
    """A corrupt file is reported, never overwritten."""
    assert pages.read_journal() == {}
    thymed._JOURNAL.write_text("  ")
    assert pages.read_journal() == {}

    thymed._JOURNAL.write_text("{not json")
    with pytest.raises(ThymedError, match="valid JSON"):
        pages.load_page(DAY)
    with pytest.raises(ThymedError, match="valid JSON"):
        pages.save_page(JournalPage(DAY, "08:00"))
    assert thymed._JOURNAL.read_text() == "{not json"

    thymed._JOURNAL.write_text("[]")
    with pytest.raises(ThymedError, match="not a Thymed Journal"):
        pages.read_journal()

    thymed._JOURNAL.write_text(json.dumps({DAY.isoformat(): {"version": 99}}))
    with pytest.raises(ThymedError, match="version 99"):
        pages.load_page(DAY)

    # A day that isn't a page is ignored.
    thymed._JOURNAL.write_text(json.dumps({DAY.isoformat(): "junk"}))
    assert pages.load_page(DAY) is None


# Reading the database


def test_day_punches(journal_env: Path) -> None:
    """Only punches that clocked in on the day count, sorted by time."""
    store(
        {
            "2": [(at(13), at(14))],
            "1": [
                (at(9), at(10)),
                # Previous day, ending this day: belongs to yesterday.
                (at(23, day=date(2026, 11, 1)), at(1)),
                (at(15),),
            ],
        }
    )
    punches = pages.day_punches(DAY)
    assert punches == [
        Punch("1", at(9), at(10)),
        Punch("2", at(13), at(14)),
        Punch("1", at(15), None),
    ]


def test_day_punches_bad_data(journal_env: Path) -> None:
    """Blank, missing and malformed data gives no punches instead of failing."""
    thymed._DATA.write_text("")
    assert pages.day_punches(DAY) == []
    assert pages.day_punches(DAY, journal_env / "missing.dat") == []
    thymed._DATA.write_text("[1, 2]")
    assert pages.day_punches(DAY) == []
    thymed._DATA.write_text(
        json.dumps({"1": [["nonsense"], [], [at(9).isoformat()]], "2": "x"})
    )
    assert pages.day_punches(DAY) == [Punch("1", at(9), None)]


# Building a page from the database


def test_build_empty_day() -> None:
    """No punches is a blank page, not an error."""
    result = pages.build_page(DAY, [])
    assert result.page == JournalPage(DAY)
    assert result.warnings == [] and result.overlaps == []


def test_build_chains_and_breaks() -> None:
    """Back-to-back punches chain; gaps become break rows."""
    punches = [
        # Stored newest first: still sorted.
        Punch("1", at(13), at(15, 30)),
        Punch("2", at(10), at(12)),
        Punch("1", at(8), at(10)),
    ]
    result = pages.build_page(DAY, punches, {"1": "One", "2": "Two"})
    page = result.page
    assert page is not None
    assert result.warnings == []
    assert page.start == "08:00"
    assert [(r.code, r.out) for r in page.rows] == [
        ("1", "10:00"),
        ("2", "12:00"),
        (None, "13:00"),
        ("1", "15:30"),
    ]
    assert page.rows[0].origin == punches[2].origin
    assert page.rows[2].origin is None
    # Every punch is accounted for.
    assert pages.unaccounted(page, punches) == []


def test_build_rounds_seconds() -> None:
    """CLI punches have seconds; the page rounds but keeps the exact origin."""
    punches = [
        Punch("1", at(8, 0, 12), at(9, 59, 45)),
        # Starts 20 seconds after the last ended: no break row.
        Punch("2", at(10, 0, 5), at(11, 0, 40)),
    ]
    page = pages.build_page(DAY, punches).page
    assert page is not None
    assert page.start == "08:00"
    assert [(r.code, r.out) for r in page.rows] == [("1", "10:00"), ("2", "11:01")]
    assert page.rows[0].origin == ("1", "2026-11-02T08:00:12", "2026-11-02T09:59:45")


def test_build_open_punch_last() -> None:
    """A punch still running becomes the last row, with no Out."""
    punches = [Punch("1", at(8), at(9)), Punch("2", at(9), None)]
    page = pages.build_page(DAY, punches).page
    assert page is not None
    assert [(r.code, r.out) for r in page.rows] == [("1", "09:00"), ("2", "")]
    assert page.rows[1].origin == ("2", at(9).isoformat(), None)


@pytest.mark.parametrize(
    "punches",
    [
        # Two codes at the same time.
        [Punch("1", at(8), at(10)), Punch("2", at(9), at(11))],
        # The same punch stored twice.
        [Punch("1", at(8), at(10)), Punch("1", at(8), at(10))],
        # An open punch that isn't the last one.
        [Punch("1", at(8), None), Punch("2", at(9), at(10))],
        # Contained inside a longer punch.
        [
            Punch("1", at(8), at(17)),
            Punch("2", at(9), at(10)),
            Punch("2", at(12), at(13)),
        ],
    ],
)
def test_build_refuses_overlaps(punches: list[Punch]) -> None:
    """Overlapping punches can't be one timeline, so no page is built."""
    result = pages.build_page(DAY, punches)
    assert result.page is None
    assert result.overlaps
    involved = {p for pair in result.overlaps for p in pair}
    assert punches[-1] in involved


def test_overlap_tolerates_seconds() -> None:
    """Punches that only overlap by seconds round to back-to-back."""
    punches = [Punch("1", at(8), at(10, 0, 20)), Punch("2", at(10, 0, 10), at(11))]
    assert pages.find_overlaps(punches) == []
    assert pages.build_page(DAY, punches).page is not None


def test_build_skips_what_a_page_cant_show() -> None:
    """Midnight-crossing and sub-minute punches are left out, with a warning."""
    punches = [
        Punch("1", at(8), at(9)),
        Punch("1", at(9, 30), at(9, 30, 20)),
        Punch("2", at(22), at(1, day=date(2026, 11, 3))),
    ]
    result = pages.build_page(DAY, punches)
    assert result.page is not None
    assert [(r.code, r.out) for r in result.page.rows] == [("1", "09:00")]
    assert any("under a minute" in w for w in result.warnings)
    assert any("past midnight" in w for w in result.warnings)
    # They aren't flagged as missing from the page, or Rebuild would never go away.
    assert pages.unaccounted(result.page, punches) == []


def test_build_deleted_code() -> None:
    """A punch on a deleted code still shows, once, with a warning."""
    punches = [Punch("9", at(8), at(9)), Punch("9", at(9), at(10))]
    result = pages.build_page(DAY, punches, {"1": "One"})
    assert result.page is not None
    assert [r.code for r in result.page.rows] == ["9", "9"]
    assert result.warnings == ["Code 9 is no longer in the database."]


def test_unaccounted_finds_later_punches() -> None:
    """A punch logged from the CLI after the page was saved is spotted."""
    first = Punch("1", at(8), at(9))
    page = pages.build_page(DAY, [first]).page
    assert page is not None
    later = Punch("2", at(14), at(15))
    assert pages.unaccounted(page, [first, later]) == [later]


# Rows into entries


def test_page_entries_validation() -> None:
    """Rows are checked the same way the grid always checked them."""
    page = JournalPage(DAY, "", [JournalRow("1", out="0900")])
    with pytest.raises(ValueError, match="no In time"):
        pages.page_entries(page)
    page.start = "25:00"
    with pytest.raises(ValueError, match="Row 1 In"):
        pages.page_entries(page)
    page.start = "0800"
    page.rows[0].out = ""
    with pytest.raises(ValueError, match="no Out time"):
        pages.page_entries(page)
    page.rows[0].out = "0700"
    with pytest.raises(ValueError, match="Out must be after In"):
        pages.page_entries(page)
    page.rows[0].out = "2561"
    with pytest.raises(ValueError, match="Row 1 Out"):
        pages.page_entries(page)


def test_page_entries_open_row() -> None:
    """Only an untouched open punch may be missing its Out."""
    origin = ("1", at(9).isoformat(), None)
    page = JournalPage(DAY, "0900", [JournalRow("1", out="", origin=origin)])
    assert pages.page_entries(page) == [pages.Entry(0, "1", at(9), None)]
    # Moved to another code: it needs an Out now.
    page.rows[0].code = "2"
    with pytest.raises(ValueError, match="no Out time"):
        pages.page_entries(page)


# Syncing back to the database


def sync(page: JournalPage) -> pages.SyncPlan:
    """Plan and apply a sync the way Submit does."""
    plan = pages.plan_sync(page, pages.day_punches(page.day))
    pages.apply_sync(plan, page, {"1", "2"})
    return plan


def test_sync_new_rows_then_idempotent(journal_env: Path) -> None:
    """New rows are added once; submitting again changes nothing."""
    page = JournalPage(
        DAY,
        "0800",
        [
            JournalRow("1", out="1000"),
            JournalRow(None, out="1030"),
            JournalRow("2", out="1200"),
        ],
    )
    plan = sync(page)
    assert len(plan.adds) == 2 and plan.changes == 2
    assert stored(1) == [(at(8), at(10))]
    assert stored(2) == [(at(10, 30), at(12))]
    assert page.rows[0].origin == ("1", at(8).isoformat(), at(10).isoformat())

    plan = sync(page)
    assert plan.changes == 0 and len(plan.unchanged) == 2
    assert stored(1) == [(at(8), at(10))]
    assert stored(2) == [(at(10, 30), at(12))]


def test_sync_rebuilt_page_writes_nothing(journal_env: Path) -> None:
    """Submitting a page built from the database is a no-op, seconds and all."""
    store({"1": [(at(8, 0, 12), at(9, 59, 45))], "2": [(at(10, 0, 5), at(11))]})
    before = thymed._DATA.read_text()
    page = pages.build_page(DAY, pages.day_punches(DAY)).page
    assert page is not None
    plan = sync(page)
    assert plan.changes == 0 and len(plan.unchanged) == 2
    assert thymed._DATA.read_text() == before


def test_sync_edited_out_replaces(journal_env: Path) -> None:
    """Editing a row's Out replaces its punch instead of adding another."""
    store({"1": [(at(8), at(10))], "2": [(at(10), at(12))]})
    page = pages.build_page(DAY, pages.day_punches(DAY)).page
    assert page is not None
    page.rows[1].out = "1130"
    plan = sync(page)
    assert len(plan.replaces) == 1 and len(plan.unchanged) == 1
    assert stored(2) == [(at(10), at(11, 30))]
    assert page.rows[1].origin == ("2", at(10).isoformat(), at(11, 30).isoformat())


def test_sync_chained_in_change_replaces(journal_env: Path) -> None:
    """Changing a row's Out moves the next row's In, so both are replaced."""
    store({"1": [(at(8), at(10))], "2": [(at(10), at(12))]})
    page = pages.build_page(DAY, pages.day_punches(DAY)).page
    assert page is not None
    page.rows[0].out = "0945"
    plan = sync(page)
    assert len(plan.replaces) == 2
    assert stored(1) == [(at(8), at(9, 45))]
    assert stored(2) == [(at(9, 45), at(12))]


def test_sync_code_change_moves_punch(journal_env: Path) -> None:
    """Changing a row's Code moves the punch to the new Code."""
    store({"1": [(at(7), at(7, 30)), (at(8), at(10))]})
    page = pages.build_page(DAY, pages.day_punches(DAY)).page
    assert page is not None
    page.rows[-1].code = "2"
    sync(page)
    assert stored(1) == [(at(7), at(7, 30))]
    assert stored(2) == [(at(8), at(10))]


def test_sync_never_deletes(journal_env: Path) -> None:
    """A removed row leaves its punch alone and reports it."""
    store({"1": [(at(8), at(10))], "2": [(at(10), at(12))]})
    page = pages.build_page(DAY, pages.day_punches(DAY)).page
    assert page is not None
    page.rows[1] = JournalRow()
    plan = sync(page)
    assert plan.orphaned == [Punch("2", at(10), at(12))]
    assert stored(2) == [(at(10), at(12))]


def test_sync_skips_stale_rows(journal_env: Path) -> None:
    """A row whose punch changed elsewhere isn't written over."""
    store({"1": [(at(8), at(10))]})
    page = pages.build_page(DAY, pages.day_punches(DAY)).page
    assert page is not None
    # Someone fixes the punch from another tool...
    store({"1": [(at(8), at(10, 15))]})
    # ...while the page still says 10:00, edited to 10:30.
    page.rows[0].out = "1030"
    plan = sync(page)
    assert len(plan.stale) == 1 and plan.changes == 0
    assert stored(1) == [(at(8), at(10, 15))]
    assert plan.orphaned == [Punch("1", at(8), at(10, 15))]


def test_sync_keeps_open_punch_last(journal_env: Path) -> None:
    """Closed punches go before a code's open punch, so the next punch closes it."""
    store({"1": [(at(6), at(7)), (at(16),)]})
    page = JournalPage(DAY, "0800", [JournalRow("1", out="0900")])
    sync(page)
    times = stored(1)
    assert times[:2] == [(at(6), at(7)), (at(8), at(9))]
    assert times[-1] == (at(16),)


def test_sync_closes_open_punch(journal_env: Path) -> None:
    """Giving an open row an Out closes that punch; untouched, it stays open."""
    store({"1": [(at(8), at(9))], "2": [(at(9),)]})
    page = pages.build_page(DAY, pages.day_punches(DAY)).page
    assert page is not None
    assert sync(page).changes == 0
    assert stored(2) == [(at(9),)]

    page.rows[1].out = "1100"
    plan = sync(page)
    assert len(plan.replaces) == 1
    assert stored(2) == [(at(9), at(11))]


def test_sync_missing_code_writes_nothing(journal_env: Path) -> None:
    """A row on a deleted Code stops the whole Submit."""
    page = JournalPage(
        DAY, "0800", [JournalRow("1", out="0900"), JournalRow("9", out="1000")]
    )
    plan = pages.plan_sync(page, [])
    with pytest.raises(ThymedError, match="9"):
        pages.apply_sync(plan, page, {"1", "2"})
    assert stored(1) == []
    assert page.rows[0].origin is None


def test_set_journal_file(journal_env: Path, tmp_path: Path) -> None:
    """The Journal file can be moved, and the choice is saved."""
    thymed_config = thymed._CONFIG
    thymed._CONFIG = tmp_path / "config.toml"
    options = thymed.get_options()
    before = dict(options.get("database", {}))
    try:
        new = thymed.set_journal_file(tmp_path / "sub" / "pages.json")
        assert new.read_text() == "{}"
        assert thymed._JOURNAL == new
        assert pages.journal_path() == new
        assert thymed.get_setting("database", "journal") == new.as_posix()
        (tmp_path / "bad.json").write_text("[]")
        with pytest.raises(ThymedError):
            thymed.set_journal_file(tmp_path / "bad.json")
    finally:
        thymed._CONFIG = thymed_config
        options["database"] = before
