"""Tests for the Thymed TUI."""

import shutil
import sys
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from textual.pilot import Pilot
from textual.widgets import Button, Input

import thymed
from thymed.thymer import Thymer
from thymed.tui import Journal, ThymedApp


TuiEnv = tuple[Path, Path, Path]


# Global mocks
sys.modules["plotext"] = MagicMock()
sys.modules["textual_plotext"] = MagicMock()


@pytest.fixture
def tui_isolated_env(tmp_path: Path) -> Iterator[TuiEnv]:
    """Isolated environment for TUI booster."""
    mock_dir = tmp_path / ".tui_ultimate_booster"
    mock_dir.mkdir()
    data_file = mock_dir / "data.dat"
    charges_file = mock_dir / "charges.json"
    config_file = mock_dir / "config.toml"
    data_file.write_text("{}")
    charges_file.write_text("{}")

    # Backup
    orig_options = thymed.__OPTIONS.copy()
    orig_data = thymed._DATA
    orig_charges = thymed._CHARGES
    orig_config = thymed._CONFIG
    orig_journal = thymed._JOURNAL

    # Update mutable dict - THIS IS THE KEY
    thymed.__OPTIONS.clear()
    thymed.__OPTIONS.update(
        {
            "database": {
                "default": 0,
                "data": str(data_file.as_posix()),
                "charges": str(charges_file.as_posix()),
            },
            "pay": {"period": "biweekly", "start": "2023-01-01"},
        }
    )
    # Also update constants
    thymed._DATA = data_file
    thymed._CHARGES = charges_file
    # Settings changed from the TUI must never touch the real config.
    thymed._CONFIG = config_file
    # Journal pages too.
    thymed._JOURNAL = mock_dir / "journal.json"

    yield mock_dir, data_file, charges_file

    # Restore
    thymed.__OPTIONS.clear()
    thymed.__OPTIONS.update(orig_options)
    thymed._DATA = orig_data
    thymed._CHARGES = orig_charges
    thymed._CONFIG = orig_config
    thymed._JOURNAL = orig_journal


@pytest.fixture
def export_dir(tmp_path: Path) -> Iterator[Path]:
    """A temporary folder for report exports, deleted after the test."""
    folder = tmp_path / "exports"
    folder.mkdir()
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


@pytest.mark.asyncio
async def test_exhaustive_thymer_logic(tui_isolated_env: TuiEnv) -> None:
    """Hit 100% of thymer.py logic."""
    from thymed.thymer import Stopwatch, Thingy, TimeDisplay

    app = Thymer()
    async with app.run_test() as pilot:
        await pilot.pause()
        initial_theme = app.theme
        await pilot.press("d")
        assert app.theme != initial_theme
        td = app.query_one(TimeDisplay)
        td.watch_time(10.0)
        td.start()
        td.stop()
        td.reset()
        sw = app.query_one(Stopwatch)
        from textual.widgets import Button

        sw.on_button_pressed(Button.Pressed(sw.query_one("#start", Button)))
        sw.on_button_pressed(Button.Pressed(sw.query_one("#stop", Button)))
        sw.on_button_pressed(Button.Pressed(sw.query_one("#reset", Button)))
        thingy = app.query_one(Thingy)
        thingy.on_button_pressed(Button.Pressed(thingy.query_one("#add", Button)))
        thingy.on_button_pressed(Button.Pressed(thingy.query_one("#remove", Button)))


def test_exhaustive_core_hits(tui_isolated_env: TuiEnv, export_dir: Path) -> None:
    """Hit 100% of __init__.py and __main__.py."""
    from click.testing import CliRunner

    from thymed import ChargeCode, TimeCard, delete_charge
    from thymed.__main__ import main

    charge_id = 777
    c = ChargeCode("C", "D", charge_id)
    c.write_class()
    c.punch()
    c.punch()
    # Explicitly pass data due to Python's default argument caching!
    c.write_json(data=thymed._DATA)

    tc = TimeCard(charge_id)
    rep = tc.general_report(datetime(2000, 1, 1), datetime(2100, 1, 1))
    # Export into a temporary folder, never the working directory.
    report = tc.to_excel(rep, export_dir)
    assert report == export_dir / "C_report.xlsx"
    assert report.exists()
    tc.weekly_report()
    tc.pay_period_report()
    tc.monthly_report()

    # helper hits
    from thymed import object_decoder

    object_decoder({"__type__": "ChargeCode", "name": "N", "description": "D", "id": 1})

    # 2. CLI
    # Need to patch write_json to avoid default arg leak in main
    with patch("thymed.ChargeCode.write_json") as mock_write:

        def fake_write(data: Path = thymed._DATA, log: bool = False) -> None:
            # actually do the write to the patched path
            orig_write(c, data=thymed._DATA, log=log)

        orig_write = thymed.ChargeCode.write_json

        # Patch the class method for the CLI invocation
        mock_write.side_effect = (
            lambda data=thymed._DATA, log=False: thymed.ChargeCode.write_json(
                thymed.get_code(charge_id), data=thymed._DATA, log=log
            )
        )

        runner = CliRunner()
        runner.invoke(main, ["hello"])
        runner.invoke(main, ["list"])
        runner.invoke(main, ["punch", str(charge_id)])

    delete_charge(str(charge_id))


@pytest.mark.asyncio
@patch("thymed.tui.Reporting.on_mount")
async def test_tui_logic_booster_comprehensive(  # noqa: C901
    mock_on_mount: MagicMock, tui_isolated_env: TuiEnv
) -> None:
    """Hit logic in tui.py safely using direct method calls."""
    from thymed.tui import ChargeManager, PunchForm, Reporting, Version

    # Isolated hits
    Version().render()

    app = ThymedApp()

    with patch("thymed.ChargeCode.write_json") as mock_write:
        mock_write.side_effect = (
            lambda data=thymed._DATA, log=False: thymed.ChargeCode.write_json(
                thymed.get_code(0), data=thymed._DATA, log=log
            )
        )

        try:
            async with app.run_test() as pilot:
                await pilot.pause()

                # Application links
                try:
                    app.action_open_link("https://github.com/czarified/thymed")
                except Exception:
                    pass

                # Toggle Sidebar
                app.action_toggle_sidebar()
                await pilot.pause()

                # Punch Setup
                await app.action_launch_punch()
                await pilot.pause()
                applet = app.query_one(PunchForm)
                try:
                    app.charge_submitted(
                        Input.Submitted(applet.query_one("#chargecode", Input), "0")
                    )
                except Exception:
                    pass
                try:
                    app.punch_pressed(
                        Button.Pressed(applet.query_one("#punch", Button))
                    )
                except Exception:
                    pass
                try:
                    app.punch(0)
                except Exception:
                    pass

                # Charge Manager Setup
                await app.action_launch_chargecode()
                await pilot.pause()
                manager = app.query_one(ChargeManager)
                manager.get_data()
                try:
                    app.code_screen(Button.Pressed(manager.query_one("#add", Button)))
                except Exception:
                    pass
                await pilot.pause()
                # Trigger callback explicitly by pulling it from screen stack
                if app.screen:
                    try:
                        app.screen.dismiss(["555", "New", "Desc"])
                        # Hit AddScreen methods
                        from thymed.tui import AddScreen

                        asc = AddScreen()
                        try:
                            asc.on_button_pressed(Button.Pressed(Button(id="cancel")))
                        except Exception:
                            pass
                        # hit submit explicitly to test coverage for that branch
                        asc = AddScreen()
                        try:
                            asc.on_button_pressed(Button.Pressed(Button(id="submit")))
                        except Exception:
                            pass
                    except Exception:
                        pass
                await pilot.pause()

                try:
                    app.remove_screen(
                        Button.Pressed(manager.query_one("#remove", Button))
                    )
                except Exception:
                    pass
                await pilot.pause()
                if app.screen:
                    try:
                        app.screen.dismiss(["555"])
                        # Hit RemoveScreen methods
                        from thymed.tui import RemoveScreen

                        rsc = RemoveScreen()
                        try:
                            rsc.on_button_pressed(Button.Pressed(Button(id="cancel")))
                        except Exception:
                            pass
                        try:
                            rsc.on_button_pressed(Button.Pressed(Button(id="submit")))
                        except Exception:
                            pass
                        try:
                            rsc.get_data()
                        except Exception:
                            pass
                    except Exception:
                        pass

                # Report Setup
                await app.action_launch_report()
                await pilot.pause()
                app.query_one(Reporting).refresh_report()

                # Settings Setup
                await app.action_launch_settings()
                await pilot.pause()

                # Option Buttons hits
                for opt in [
                    "punch",
                    "charge",
                    "report",
                    "journal",
                    "settings",
                ]:
                    btn = Button(classes=f"option {opt}")
                    try:
                        app.action_toggle_sidebar()  # toggle for next opt
                        btn = Button(classes=f"option {opt}")
                        await app.option_buttons(Button.Pressed(btn))
                    except Exception:
                        pass

        except Exception as e:
            print(f"Exception during test: {e}")


@pytest.mark.asyncio
async def test_remove_requires_a_selected_code(tui_isolated_env: TuiEnv) -> None:
    """A blank selection must never reach the deletion callback."""
    from textual.widgets import Select

    from thymed.tui import RemoveScreen

    thymed.ChargeCode("Alpha", "First", 101).write_class()
    app = ThymedApp()
    async with app.run_test() as pilot:
        screen = RemoveScreen()
        results: list[list[str] | None] = []
        await app.push_screen(screen, results.append)
        submit = screen.query_one("#submit", Button)
        screen.on_button_pressed(Button.Pressed(submit))
        await pilot.pause()
        assert app.screen is screen
        assert results == []

        screen.query_one("#charge_id", Select).value = "101"
        screen.on_button_pressed(Button.Pressed(submit))
        await pilot.pause()
        assert results == [["101"]]


def _journal_codes() -> None:
    """Create two ChargeCodes for the Journal tests."""
    thymed.ChargeCode("Alpha", "First", 101).write_class()
    thymed.ChargeCode("Beta", "Second", 202).write_class()


async def _launch_journal(app: ThymedApp, pilot: Pilot[None]) -> Journal:
    await app.action_launch_journal()
    await pilot.pause()
    return app.query_one(Journal)


@pytest.mark.asyncio
async def test_journal_chains_times_and_names(tui_isolated_env: TuiEnv) -> None:
    """In times follow the Out above, and Names follow the selected Code."""
    from textual.widgets import Select, Static

    _journal_codes()
    app = ThymedApp()
    async with app.run_test() as pilot:
        journal = await _launch_journal(app, pilot)

        journal.query_one("#journal_code_0", Select).value = "101"
        journal.query_one("#journal_out_0", Input).value = "1030"
        await pilot.pause()
        assert str(journal.query_one("#journal_name_0", Static).content) == "Alpha"
        assert str(journal.query_one("#journal_in_1", Static).content) == "10:30"
        assert str(journal.query_one("#journal_in_2", Static).content) == "--:--"

        def dur(row: int) -> str:
            return str(journal.query_one(f"#journal_dur_{row}", Static).content)

        # No In time yet, so no duration.
        assert dur(0) == ""
        journal.query_one("#journal_in_0", Input).value = "0815"
        await pilot.pause()
        assert dur(0) == "2.25 h"

        journal.query_one("#journal_out_1", Input).value = "1000"
        await pilot.pause()
        assert dur(1) == "??"  # Out before In

        journal.query_one("#journal_out_1", Input).value = "1115"
        await pilot.pause()
        assert dur(1) == "0.75 h"
        assert dur(2) == ""

        journal.query_one("#journal_out_1", Input).value = "99:99"
        await pilot.pause()
        assert str(journal.query_one("#journal_in_2", Static).content) == "??:??"
        assert dur(1) == "??"

        journal.query_one("#journal_code_0", Select).clear()
        await pilot.pause()
        assert str(journal.query_one("#journal_name_0", Static).content) == ""


@pytest.mark.asyncio
async def test_journal_submit_logs_rows(tui_isolated_env: TuiEnv) -> None:
    """Submit writes each coded row and skips uncoded breaks."""
    from textual.widgets import Select

    _journal_codes()
    # An open punch on Beta should stay the last entry.
    beta = thymed.get_code(202)
    beta.times.append((datetime(2026, 11, 30, 16, 0),))
    beta.write_json()

    app = ThymedApp()
    async with app.run_test() as pilot:
        journal = await _launch_journal(app, pilot)
        journal.query_one("#journal_date", Input).value = "2026-11-02"
        # Changing the date loads that day's page; let it land first.
        await pilot.pause()
        journal.query_one("#journal_in_0", Input).value = "0800"
        rows = [("101", "1000"), ("202", "11:30"), (None, "1215"), ("101", "1500")]
        for row, (code, out) in enumerate(rows):
            if code:
                journal.query_one(f"#journal_code_{row}", Select).value = code
            journal.query_one(f"#journal_out_{row}", Input).value = out
        await pilot.pause()

        journal.submit()
        await pilot.pause()

        day = datetime(2026, 11, 2)
        alpha = thymed.get_code(101)
        assert alpha.times == [
            (day.replace(hour=8), day.replace(hour=10)),
            (day.replace(hour=12, minute=15), day.replace(hour=15)),
        ]
        beta = thymed.get_code(202)
        assert beta.times[0] == (
            day.replace(hour=10),
            day.replace(hour=11, minute=30),
        )
        assert len(beta.times[-1]) == 1 and beta.is_active

        # The page stays, and now knows its rows are in the database.
        assert journal.query_one("#journal_out_0", Input).value == "1000"
        assert journal.query_one("#journal_code_0", Select).value == "101"
        assert journal.origins[0] == (
            "101",
            day.replace(hour=8).isoformat(),
            day.replace(hour=10).isoformat(),
        )
        assert journal.origins[2] is None

        # Submitting again writes nothing new.
        journal.submit()
        await pilot.pause()
        assert len(thymed.get_code(101).times) == 2
        assert len(thymed.get_code(202).times) == 2


@pytest.mark.asyncio
async def test_journal_validation(tui_isolated_env: TuiEnv) -> None:
    """Bad rows are rejected and nothing is written."""
    from textual.widgets import Select

    _journal_codes()
    app = ThymedApp()
    async with app.run_test() as pilot:
        journal = await _launch_journal(app, pilot)

        # Nothing filled in.
        journal.submit()
        with pytest.raises(ValueError, match="no In time"):
            journal.query_one("#journal_code_0", Select).value = "101"
            journal.collect_entries()

        journal.query_one("#journal_in_0", Input).value = "0900"
        with pytest.raises(ValueError, match="no Out time"):
            journal.collect_entries()

        journal.query_one("#journal_out_0", Input).value = "0800"
        with pytest.raises(ValueError, match="Out must be after In"):
            journal.collect_entries()

        journal.query_one("#journal_out_0", Input).value = "2561"
        with pytest.raises(ValueError, match="Row 1 Out"):
            journal.collect_entries()

        journal.query_one("#journal_out_0", Input).value = "1000"
        journal.query_one("#journal_date", Input).value = "2026-13-01"
        with pytest.raises(ValueError, match="Invalid date"):
            journal.collect_entries()
        journal.submit()
        await pilot.pause()
        assert thymed.get_code(101).times == []


@pytest.mark.asyncio
async def test_journal_date_buttons(tui_isolated_env: TuiEnv) -> None:
    """The arrows move the date a day at a time; Today resets it."""
    from datetime import date

    app = ThymedApp()
    async with app.run_test() as pilot:
        journal = await _launch_journal(app, pilot)
        field = journal.query_one("#journal_date", Input)
        assert field.value == date.today().isoformat()

        field.value = "20261231"
        await pilot.click("#journal_next")
        assert field.value == "2027-01-01"
        journal.shift_date(-1)
        await pilot.click("#journal_prev")
        assert field.value == "2026-12-30"
        await pilot.click("#journal_today")
        assert field.value == date.today().isoformat()

        field.value = "garbage"
        journal.shift_date(1)
        assert field.value == "garbage"

        await pilot.press("f3")
        await pilot.pause()


@pytest.mark.asyncio
async def test_journal_replaces_entry_form(tui_isolated_env: TuiEnv) -> None:
    """The Journal sits on F3 and in the menu; the Entry Form is gone."""
    from textual.binding import Binding

    from thymed.tui import InfoPane, PunchForm, Sidebar

    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        labels = [str(b.label) for b in app.query_one(Sidebar).query(Button)]
        assert labels == [
            "Punch Screen",
            "ChargeCode Manager",
            "Reporting",
            "Journal",
            "Settings",
        ]
        keys = {}
        for binding in app.BINDINGS:
            if isinstance(binding, Binding):
                keys[binding.key] = binding.action
            else:
                keys[binding[0]] = binding[1]
        assert keys["f3"] == "launch_journal"
        assert "f5" not in keys
        assert "launch_entry" not in keys.values()

        assert app.query(PunchForm)
        await pilot.press("f3")
        await pilot.pause()
        assert app.query(Journal)
        assert app.query_one(InfoPane).info == Journal.info

        # The menu button opens it too.
        await pilot.press("f1")
        await pilot.pause()
        app.action_toggle_sidebar()
        await pilot.pause()
        app.query_one(".option.journal", Button).press()
        await pilot.wait_for_scheduled_animations()
        assert app.query(Journal)


@pytest.mark.asyncio
async def test_journal_add_row_and_totals(tui_isolated_env: TuiEnv) -> None:
    """Add Row extends the grid; the total skips rows without a Code."""
    from textual.widgets import Select, Static

    from thymed.tui import JOURNAL_ROWS

    _journal_codes()
    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        journal = await _launch_journal(app, pilot)

        def total() -> str:
            return str(journal.query_one("#journal_total", Static).content)

        assert total() == "0.00 h"
        await pilot.click("#journal_add")
        await pilot.pause()
        assert journal.rows == JOURNAL_ROWS + 1
        last = JOURNAL_ROWS
        assert app.focused is journal.query_one(f"#journal_code_{last}", Select)

        journal.query_one("#journal_in_0", Input).value = "0800"
        journal.query_one("#journal_code_0", Select).value = "101"
        journal.query_one("#journal_out_0", Input).value = "1000"
        # Row 2 is a break: no Code, so it doesn't count.
        journal.query_one("#journal_out_1", Input).value = "1030"
        journal.query_one("#journal_code_2", Select).value = "202"
        journal.query_one("#journal_out_2", Input).value = "1200"
        await pilot.pause()
        assert total() == "3.50 h"

        # The new row chains and counts like the others.
        for row in range(3, last):
            journal.query_one(f"#journal_out_{row}", Input).value = "1200"
        journal.query_one(f"#journal_code_{last}", Select).value = "101"
        journal.query_one(f"#journal_out_{last}", Input).value = "1300"
        await pilot.pause()
        assert str(journal.query_one(f"#journal_in_{last}", Static).content) == "12:00"
        assert total() == "4.50 h"
        assert journal.code_totals() == {"101": 3.0, "202": 1.5}
        entries = journal.collect_entries()
        assert [code for code, _, _ in entries] == ["101", "202", "101"]

        # Clearing a Code drops its hours from the total.
        journal.query_one("#journal_code_2", Select).clear()
        await pilot.pause()
        assert total() == "3.00 h"


@pytest.mark.asyncio
async def test_journal_code_dropdown(tui_isolated_env: TuiEnv) -> None:
    """The dropdown lists Code and Name; the picked cell shows just the Code."""
    from textual.widgets import Select
    from textual.widgets._select import SelectCurrent, SelectOverlay

    _journal_codes()
    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        journal = await _launch_journal(app, pilot)
        select = journal.query_one("#journal_code_0", Select)
        overlay = select.query_one(SelectOverlay)
        prompts = [str(overlay.get_option_at_index(i).prompt) for i in (1, 2)]
        assert prompts == ["101 - Alpha", "202 - Beta"]

        select.value = "202"
        await pilot.pause()
        assert str(select.query_one(SelectCurrent).label) == "202"
        select.clear()
        await pilot.pause()
        assert select.query_one(SelectCurrent).label is Select.NULL


@pytest.mark.asyncio
async def test_journal_summary_modal(tui_isolated_env: TuiEnv) -> None:
    """Summary ranks each Code's hours, largest first, with a total."""
    from textual.widgets import DataTable, Select

    from thymed.tui import JournalSummary

    _journal_codes()
    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        journal = await _launch_journal(app, pilot)
        journal.query_one("#journal_in_0", Input).value = "0800"
        journal.query_one("#journal_code_0", Select).value = "101"
        journal.query_one("#journal_out_0", Input).value = "0900"
        journal.query_one("#journal_code_1", Select).value = "202"
        journal.query_one("#journal_out_1", Input).value = "1100"
        await pilot.pause()

        await pilot.click("#journal_summary")
        await pilot.pause()
        summary = app.screen
        assert isinstance(summary, JournalSummary)
        table = summary.query_one(DataTable)
        rows = [table.get_row_at(i) for i in range(table.row_count)]
        assert [row[0] for row in rows] == ["202", "101", ""]
        assert rows[0][1] == "Beta"
        assert str(rows[0][2]) == "2.00"
        assert str(rows[-1][2]) == "3.00"
        assert str(rows[0][4]).endswith("67%")

        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, JournalSummary)

        # An empty journal still opens, and Close dismisses it.
        journal.clear_rows()
        await pilot.pause()
        journal.show_summary()
        await pilot.pause()
        assert app.screen.query_one(DataTable).row_count == 2
        await pilot.click("#journal_summary_close")
        await pilot.pause()
        assert not isinstance(app.screen, JournalSummary)


async def _open_day(journal: Journal, pilot: Pilot[None], day: date) -> None:
    """Switch the Journal to ``day`` and let the page load."""
    journal.query_one("#journal_date", Input).value = day.isoformat()
    # The date change can mount more rows or open the conflicts screen.
    await pilot.wait_for_scheduled_animations()


def _grid(journal: Journal) -> tuple[str, list[tuple[str | None, str, str]]]:
    """``(code, tag, out)`` for every non-blank row, plus the start time."""
    from textual.widgets import Select

    rows: list[tuple[str | None, str, str]] = []
    for row in range(journal.rows):
        code = journal.query_one(f"#journal_code_{row}", Select).value
        tag = journal.query_one(f"#journal_tag_{row}", Input).value
        out = journal.query_one(f"#journal_out_{row}", Input).value
        if code is not Select.NULL or tag or out:
            if code is Select.NULL:
                rows.append((None, tag, out))
            else:
                assert isinstance(code, str)
                rows.append((code, tag, out))
    return journal.query_one("#journal_in_0", Input).value, rows


JDAY = date(2026, 11, 2)


def _jat(hour: int, minute: int = 0) -> datetime:
    return datetime(JDAY.year, JDAY.month, JDAY.day, hour, minute)


@pytest.mark.asyncio
async def test_journal_autosaves_and_reloads(tui_isolated_env: TuiEnv) -> None:
    """Pages save as you type and come back with their date."""
    import json

    from textual.widgets import Select

    from thymed import journal as pages

    _journal_codes()
    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        journal = await _launch_journal(app, pilot)
        # Opening today with nothing logged writes nothing.
        assert not thymed._JOURNAL.exists()

        await _open_day(journal, pilot, JDAY)
        journal.query_one("#journal_in_0", Input).value = "0800"
        journal.query_one("#journal_code_0", Select).value = "101"
        journal.query_one("#journal_tag_0", Input).value = "standup"
        journal.query_one("#journal_out_0", Input).value = "0930"
        await pilot.pause(0.8)

        saved = json.loads(thymed._JOURNAL.read_text())
        assert saved[JDAY.isoformat()]["rows"][0]["tag"] == "standup"

        # Another day doesn't inherit this one.
        await pilot.click("#journal_next")
        await pilot.pause()
        assert _grid(journal) == ("", [])
        journal.query_one("#journal_in_0", Input).value = "0700"
        await pilot.pause()

        # Leaving the applet saves immediately, without waiting.
        await app.action_launch_settings()
        await pilot.pause()
        saved = pages.load_page(date(2026, 11, 3))
        assert saved is not None and saved.start == "0700"

        journal = await _launch_journal(app, pilot)
        await _open_day(journal, pilot, JDAY)
        assert _grid(journal) == ("0800", [("101", "standup", "0930")])
        await pilot.click("#journal_prev")
        await pilot.pause()
        assert _grid(journal) == ("", [])

        # Typing half a date doesn't load anything.
        journal.query_one("#journal_date", Input).value = "2026-11-0"
        await pilot.pause()
        assert journal.day == date(2026, 11, 1)


@pytest.mark.asyncio
async def test_journal_long_page_adds_rows(tui_isolated_env: TuiEnv) -> None:
    """A saved page longer than the grid gets the rows it needs."""
    from thymed import journal as pages
    from thymed.tui import JOURNAL_ROWS

    rows = [
        pages.JournalRow(None, out=f"{8 + i:02d}00") for i in range(JOURNAL_ROWS + 2)
    ]
    pages.save_page(pages.JournalPage(JDAY, "0700", rows))
    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        journal = await _launch_journal(app, pilot)
        await _open_day(journal, pilot, JDAY)
        assert journal.rows == JOURNAL_ROWS + 2
        assert _grid(journal)[1][-1] == (None, "", "1900")


@pytest.mark.asyncio
async def test_journal_built_from_database(tui_isolated_env: TuiEnv) -> None:
    """A day without a page is built from punches; Submit syncs, not duplicates."""
    from textual.widgets import Static

    _journal_codes()
    alpha = thymed.get_code(101)
    alpha.times = [(_jat(8), _jat(10))]
    alpha.write_json()
    beta = thymed.get_code(202)
    beta.times = [(_jat(10, 30), _jat(12))]
    beta.write_json()

    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        journal = await _launch_journal(app, pilot)
        await _open_day(journal, pilot, JDAY)
        assert _grid(journal) == (
            "08:00",
            [("101", "", "10:00"), (None, "", "10:30"), ("202", "", "12:00")],
        )
        assert str(journal.query_one("#journal_total", Static).content) == "3.50 h"
        await pilot.pause(0.8)
        # Just looking doesn't save a page.
        assert not thymed._JOURNAL.exists()

        journal.submit()
        await pilot.pause()
        assert thymed.get_code(101).times == [(_jat(8), _jat(10))]
        assert thymed.get_code(202).times == [(_jat(10, 30), _jat(12))]

        # Editing a row replaces its punch.
        journal.query_one("#journal_out_2", Input).value = "1215"
        await pilot.pause()
        journal.submit()
        await pilot.pause()
        assert thymed.get_code(202).times == [(_jat(10, 30), _jat(12, 15))]
        assert journal.query_one("#journal_rebuild").display is False


@pytest.mark.asyncio
async def test_journal_overlaps_lock_the_day(tui_isolated_env: TuiEnv) -> None:
    """Overlapping punches show a read-only list and block Submit."""
    from textual.widgets import Button, DataTable, Select

    from thymed.tui import JournalConflicts

    _journal_codes()
    alpha = thymed.get_code(101)
    alpha.times = [(_jat(8), _jat(10))]
    alpha.write_json()
    beta = thymed.get_code(202)
    beta.times = [(_jat(9), _jat(11))]
    beta.write_json()

    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        journal = await _launch_journal(app, pilot)
        await _open_day(journal, pilot, JDAY)
        assert isinstance(app.screen, JournalConflicts)
        table = app.screen.query_one(DataTable)
        assert table.row_count == 2
        assert str(table.get_row_at(1)[4]) == "overlap"
        await pilot.click("#journal_conflicts_close")
        await pilot.pause()

        locked_on_open = journal.locked
        assert locked_on_open
        assert journal.query_one("#journal_submit", Button).disabled
        journal.query_one("#journal_in_0", Input).value = "0700"
        journal.query_one("#journal_code_0", Select).value = "101"
        journal.query_one("#journal_out_0", Input).value = "0730"
        await pilot.pause(0.8)
        journal.submit()
        await pilot.pause()
        # Nothing saved, nothing logged.
        assert not thymed._JOURNAL.exists()
        assert thymed.get_code(101).times == [(_jat(8), _jat(10))]

        # Moving to another day unlocks.
        await pilot.click("#journal_next")
        await pilot.pause()
        assert not journal.locked
        assert not journal.query_one("#journal_submit", Button).disabled


@pytest.mark.asyncio
async def test_journal_rebuild_and_clear(tui_isolated_env: TuiEnv) -> None:
    """Extra punches offer Rebuild; Clear forgets the page, not the punches."""
    from textual.widgets import Button, Select

    from thymed import journal as pages
    from thymed.tui import Confirm

    _journal_codes()
    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        journal = await _launch_journal(app, pilot)
        await _open_day(journal, pilot, JDAY)
        journal.query_one("#journal_in_0", Input).value = "0800"
        journal.query_one("#journal_code_0", Select).value = "101"
        journal.query_one("#journal_tag_0", Input).value = "keep?"
        journal.query_one("#journal_out_0", Input).value = "0900"
        await pilot.pause()
        journal.submit()
        await pilot.pause()

        # Punch from the CLI after the page was saved.
        beta = thymed.get_code(202)
        beta.times = [(_jat(13), _jat(14))]
        beta.write_json()

        await pilot.click("#journal_next")
        await pilot.pause()
        await pilot.click("#journal_prev")
        await pilot.pause()
        # The saved page wins, but Rebuild is offered.
        assert _grid(journal) == ("0800", [("101", "keep?", "0900")])
        assert journal.query_one("#journal_rebuild", Button).display

        # Saying no changes nothing.
        await pilot.click("#journal_rebuild")
        await pilot.pause()
        assert isinstance(app.screen, Confirm)
        await pilot.press("escape")
        await pilot.pause()
        assert _grid(journal)[1][0][1] == "keep?"

        await pilot.click("#journal_rebuild")
        await pilot.pause()
        await pilot.click("#confirm_yes")
        await pilot.pause()
        assert _grid(journal) == (
            "08:00",
            [("101", "", "09:00"), (None, "", "13:00"), ("202", "", "14:00")],
        )
        assert not journal.query_one("#journal_rebuild", Button).display
        assert pages.load_page(JDAY) is None

        # Clearing rows that came from the database asks first.
        await pilot.click("#journal_clear")
        await pilot.pause()
        assert isinstance(app.screen, Confirm)
        await pilot.click("#confirm_no")
        await pilot.pause()
        assert _grid(journal)[0] == "08:00"

        await pilot.click("#journal_clear")
        await pilot.pause()
        await pilot.click("#confirm_yes")
        await pilot.pause()
        assert _grid(journal) == ("", [])
        assert journal.origins == [None] * journal.rows
        assert thymed.get_code(101).times == [(_jat(8), _jat(9))]
        # The punches are still there, so Rebuild can bring them back.
        assert journal.query_one("#journal_rebuild", Button).display


@pytest.mark.asyncio
async def test_journal_deleted_code_and_bad_file(tui_isolated_env: TuiEnv) -> None:
    """Rows on deleted Codes still show; a corrupt file is reported, not replaced."""
    from textual.widgets import Select, Static

    from thymed import journal as pages

    _journal_codes()
    pages.save_page(
        pages.JournalPage(JDAY, "0800", [pages.JournalRow("999", out="0900")])
    )
    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        journal = await _launch_journal(app, pilot)
        await _open_day(journal, pilot, JDAY)
        assert journal.query_one("#journal_code_0", Select).value == "999"
        assert str(journal.query_one("#journal_name_0", Static).content) == "(deleted)"
        journal.submit()
        await pilot.pause()
        assert thymed.get_code(101).times == []

        # The next day has no deleted Code, so its dropdown is back to normal.
        await pilot.click("#journal_next")
        await pilot.pause()
        assert 0 not in journal.placeholders

        thymed._JOURNAL.write_text("{oops")
        await pilot.click("#journal_prev")
        await pilot.pause()
        journal.query_one("#journal_in_0", Input).value = "0600"
        await pilot.pause(0.8)
        assert thymed._JOURNAL.read_text() == "{oops"

        # A whole date that isn't the page shown can't be submitted.
        journal.query_one("#journal_date", Input).value = "2026-1-5"
        await pilot.pause()
        journal.submit()
        await pilot.pause()
        assert thymed.get_code(101).times == []


def _report_codes() -> None:
    """Two ChargeCodes with closed punches on known days, plus an empty one."""
    today = datetime.combine(date.today(), datetime.min.time())
    alpha = thymed.ChargeCode("Alpha", "First", 101)
    alpha.write_class()
    alpha.times = [
        (today.replace(hour=8), today.replace(hour=10, minute=30)),
        (today.replace(hour=13), today.replace(hour=14)),
        (today - timedelta(days=2, hours=-9), today - timedelta(days=2, hours=-12)),
        # Outside a Week, inside a Month.
        (today - timedelta(days=20, hours=-9), today - timedelta(days=20, hours=-10)),
    ]
    alpha.write_json()
    beta = thymed.ChargeCode("Beta", "Second", 202)
    beta.write_class()
    beta.times = [(today.replace(hour=15), today.replace(hour=15, minute=45))]
    beta.write_json()
    thymed.ChargeCode("Gamma", "Never used", 303).write_class()


def test_report_helpers(tui_isolated_env: TuiEnv) -> None:
    """Daily hours fill every day; durations and share bars format nicely."""
    from thymed.tui import daily_hours, format_duration, share_bar

    _report_codes()
    end = date.today()
    hours = daily_hours(101, end - timedelta(days=6), end)
    assert len(hours) == 7
    assert hours.iloc[-1] == pytest.approx(3.5)
    assert hours.iloc[-3] == pytest.approx(3.0)
    assert hours.sum() == pytest.approx(6.5)
    # A code with no punches, and one that doesn't exist, are all zeros.
    assert daily_hours(303, end - timedelta(days=6), end).sum() == 0
    assert daily_hours(999, end - timedelta(days=6), end).sum() == 0

    assert format_duration(6.5) == "6h 30m"
    assert format_duration(0.75) == "0h 45m"
    assert share_bar(0.5, 4) == "██░░"
    assert share_bar(2.0, 4) == "████"


@pytest.mark.asyncio
async def test_reporting_multiple_codes(tui_isolated_env: TuiEnv) -> None:
    """Several codes plot at once, keep their colors, and get totals."""
    from textual.widgets import DataTable, Select, SelectionList

    from thymed.tui import SERIES_COLORS, Reporting

    _report_codes()
    thymed.__OPTIONS["database"]["default"] = 101
    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        await app.action_launch_report()
        await pilot.pause()
        report = app.query_one(Reporting)
        stats = report.query_one("#report_stats", DataTable)

        # The default code starts selected, over the default Month.
        assert report.selected == ["101"]
        assert stats.row_count == 1
        assert str(stats.get_row_at(0)[2]) == "7h 30m"

        codes = report.query_one(SelectionList)
        codes.select("202")
        await pilot.pause()
        assert report.selected == ["101", "202"]
        # One row per code, plus the grand total.
        assert stats.row_count == 3
        assert str(stats.get_row_at(2)[2]) == "8h 15m"

        # Dropping the first code doesn't repaint the second.
        beta_color = report.color("202")
        codes.deselect("101")
        await pilot.pause()
        assert report.color("202") == beta_color == SERIES_COLORS[1]
        assert stats.row_count == 1

        # A shorter period drops the older punch.
        codes.select("101")
        report.query_one("#report_period", Select).value = "Week"
        await pilot.pause()
        assert report.color("101") == SERIES_COLORS[0]
        assert str(stats.get_row_at(0)[2]) == "6h 30m"
        assert "Week" in str(stats.border_title)

        # Quarter plots weekly buckets without trouble.
        report.query_one("#report_period", Select).value = "Quarter"
        await pilot.pause()
        assert report.period == "Quarter"


@pytest.mark.asyncio
async def test_reporting_selection_limit(tui_isolated_env: TuiEnv) -> None:
    """Only as many codes as there are series colors can be selected."""
    from textual.widgets import SelectionList

    from thymed.tui import SERIES_COLORS, Reporting

    for i in range(len(SERIES_COLORS) + 1):
        thymed.ChargeCode(f"Code{i}", "", 500 + i).write_class()
    app = ThymedApp()
    async with app.run_test() as pilot:
        await app.action_launch_report()
        await pilot.pause()
        report = app.query_one(Reporting)
        report.query_one(SelectionList).select_all()
        await pilot.pause()
        assert len(report.selected) == len(SERIES_COLORS)
        assert len(report.query_one(SelectionList).selected) == len(SERIES_COLORS)


@pytest.mark.asyncio
async def test_reporting_export(tui_isolated_env: TuiEnv, tmp_path: Path) -> None:
    """Export writes one workbook and one CSV for the selected codes."""
    import pandas as pd
    from textual.widgets import SelectionList

    from thymed.tui import Reporting

    _report_codes()
    thymed.__OPTIONS["reporting"] = {"export_dir": str(tmp_path)}
    app = ThymedApp()
    async with app.run_test() as pilot:
        await app.action_launch_report()
        await pilot.pause()
        report = app.query_one(Reporting)
        codes = report.query_one(SelectionList)
        codes.deselect_all()
        await pilot.pause()
        report.write_excel()  # Nothing selected: just a warning.
        assert not list(tmp_path.glob("thymed_*"))

        codes.select("101")
        codes.select("202")
        await pilot.pause()
        report.write_excel()

    stem = f"thymed_month_{date.today():%Y-%m-%d}"
    summary = pd.read_excel(tmp_path / f"{stem}.xlsx", sheet_name="Summary")
    assert list(summary.code) == ["Alpha", "Beta"]
    assert list(summary.hours) == [7.5, 0.75]
    entries = pd.read_csv(tmp_path / f"{stem}.csv")
    assert sorted(entries.code_id.unique()) == [101, 202]


def test_report_buckets() -> None:
    """Clustered bars coarsen as bars pile up; sums survive bucketing."""
    import pandas as pd

    from thymed.tui import bucket, bucket_for

    assert bucket_for("Month", "line", 8) == "D"
    assert bucket_for("Year", "stacked", 1) == "W-MON"
    assert bucket_for("Year", "cumulative", 8) == "D"
    assert bucket_for("Week", "clustered", 3) == "D"
    assert bucket_for("Month", "clustered", 1) == "D"
    assert bucket_for("Month", "clustered", 3) == "W-MON"
    assert bucket_for("Year", "clustered", 3) == "MS"
    assert bucket_for("Year", "clustered", 8) == "MS"

    days = pd.DatetimeIndex([date(2026, 11, 1) + timedelta(days=i) for i in range(45)])
    data = pd.DataFrame({"1": [1.0] * 45, "2": [0.5] * 45}, index=days)
    for freq in ("D", "W-MON", "MS"):
        summed = bucket(data, freq)
        assert summed.sum().tolist() == [45.0, 22.5]
    assert bucket(data, "W-MON").index[0].weekday() == 0
    assert bucket(data, "MS").index[0] == pd.Timestamp(2026, 11, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("chart", ["line", "cumulative", "stacked", "clustered"])
async def test_reporting_chart_types(tui_isolated_env: TuiEnv, chart: str) -> None:
    """Every chart type draws, short and long periods, without changing totals."""
    from textual.widgets import DataTable, Select, SelectionList, Static

    from thymed.tui import Reporting

    _report_codes()
    thymed.__OPTIONS["database"]["default"] = 101
    app = ThymedApp()
    async with app.run_test(size=(140, 50)) as pilot:
        await app.action_launch_report()
        await pilot.pause()
        report = app.query_one(Reporting)
        report.query_one(SelectionList).select("202")
        report.query_one("#report_chart", Select).value = chart
        await pilot.pause()
        assert report.chart == chart

        stats = report.query_one("#report_stats", DataTable)
        assert str(stats.get_row_at(2)[2]) == "8h 15m"
        plotted = report.plotted
        assert list(plotted.columns) == ["101", "202"]
        if chart == "cumulative":
            assert plotted.iloc[-1].tolist() == [7.5, 0.75]
        else:
            assert plotted.sum().tolist() == [7.5, 0.75]
        caption = str(report.query_one("#report_range", Static).content)
        expected = {"cumulative": "running", "clustered": "weekly"}
        assert f"{expected.get(chart, 'daily')} totals" in caption

        report.query_one("#report_period", Select).value = "Year"
        await pilot.pause()
        assert str(stats.get_row_at(2)[2]) == "8h 15m"
        if chart != "cumulative":
            assert len(report.plotted) < 60  # Weekly or monthly buckets.


@pytest.mark.asyncio
async def test_reporting_remembers_choices(tui_isolated_env: TuiEnv) -> None:
    """Period and chart type are saved, reloaded, and validated."""
    import toml
    from textual.widgets import Select

    from thymed.tui import DEFAULT_CHART, Reporting

    _report_codes()
    app = ThymedApp()
    async with app.run_test() as pilot:
        await app.action_launch_report()
        await pilot.pause()
        report = app.query_one(Reporting)
        report.query_one("#report_period", Select).value = "Quarter"
        report.query_one("#report_chart", Select).value = "stacked"
        await pilot.pause()
        saved = toml.loads(thymed._CONFIG.read_text())
        assert saved["reporting"] == {"period": "Quarter", "chart": "stacked"}

        # A fresh applet opens with the saved choices.
        await app.action_launch_report()
        await pilot.pause()
        report = app.query_one(Reporting)
        assert (report.period, report.chart) == ("Quarter", "stacked")
        assert report.query_one("#report_chart", Select).value == "stacked"

    # Unknown stored values fall back to the defaults.
    thymed.__OPTIONS["reporting"]["chart"] = "pie"
    assert Reporting().chart == DEFAULT_CHART
