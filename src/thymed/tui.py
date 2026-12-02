"""The main Thymed Textual App.

This module contains the code for the Textual TUI of the main Textual
app. The Textual app has a simple interface with a dynamic applet,
surrounded by a header and footer. Most of the functionality comes with
the dynamic sidebar of functions.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from importlib.metadata import version
from itertools import cycle
from pathlib import Path
from typing import no_type_check

# import pandas as pd
import textual
from rich.console import RenderableType
from rich.table import Table
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Grid, Horizontal, ScrollableContainer
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.screen import ModalScreen
from textual.widget import Widget

# from textual.widgets import Placeholder
# from textual.widgets import Rule
from textual.widgets import (
    Button,
    DataTable,
    Digits,
    Footer,
    Header,
    Input,
    Select,
    Static,
)

# from textual_datepicker import DateSelect
from textual_plotext import PlotextPlot

import thymed
from thymed import ThymedError, TimeCard


# from pathlib import Path


# Textual's content markup doesn't expand Rich ``:emoji:`` codes, so
# use the literal emoji characters in widget text.
SIDEBAR_INFO = """
There are multiple tools available in Thymed. To use one, select it or hit the keybinding. The main area will be updated with the 'applet' along with some more information. 😃
"""  # noqa: B950

LINKS = """
Here are some links, you can click these!

[@click="app.open_link('https://github.com/czarified/thymed')"]Thymed GitHub[/]
[@click="app.open_link('https://thymed.readthedocs.io/en/latest/')"]📚 Thymed Docs[/]
[@click="app.open_link('https://github.com/czarified/thymed/issues')"]🛠 Contact the Dev[/]
[@click="app.open_link('https://github.com/czarified/thymed/blob/master/CONTRIBUTING.md')"]❤ Contribute![/]
"""

LOGO = """

▀█▀ █░█ █▄█ █▀▄▀█ █▀▀ █▀▄ ░
░█░ █▀█ ░█░ █░▀░█ ██▄ █▄▀ ▄
"""

PERIODS = cycle(
    (
        ("Week", timedelta(days=7)),
        ("BiWeek", timedelta(days=14)),
        ("Month", timedelta(days=30)),
        ("Quarter", timedelta(days=90)),
        ("Year", timedelta(days=365)),
    )
)


class Title(Static):
    """A title widget."""

    pass


class OptionGroup(ScrollableContainer):
    """A group for options."""

    pass


class Version(Static):
    def render(self) -> RenderableType:
        return f"[b]Thymed v{version('thymed')}"


class Sidebar(Container):
    @no_type_check
    def compose(self) -> ComposeResult:
        yield Title("Menu")
        yield Static(SIDEBAR_INFO)
        yield OptionGroup(
            Button("Punch Screen", classes="option punch", variant="success"),
            Button("ChargeCode Manager", classes="option charge", variant="success"),
            Button("Reporting", classes="option report", variant="success"),
            Button("Entry From", classes="option entry", variant="success"),
            Button("Journal", classes="option journal", variant="success"),
            Button("Settings", classes="option settings", variant="success"),
        )
        yield Static(LINKS)
        yield Version()


class InfoPane(Widget):
    """The information area at the top of the Body."""

    info = reactive(LOGO)

    def render(self) -> str:
        return f"{self.info}"


class PunchForm(Container):
    """Punch a ChargeCode.

    This tool presents a 'login screen' to punch a ChargeCode. Type in the
    ChargeCode ID number, then press enter or select the Punch button. The
    provided ID will change state ('out' to 'in' or vice versa).
    """

    # Info is just a formatted version of the docstring.
    info = (
        __doc__.split("\n")[0]
        + "\n"
        + " ".join([line.strip() for line in __doc__.split("\n")[1:]])
    )

    @no_type_check
    def compose(self) -> ComposeResult:
        yield Digits("", id="clock")
        yield Static("ChargeCode ID:", classes="label")
        yield Input(placeholder="123456", id="chargecode")
        yield Static()
        yield Button("Punch", variant="primary", id="punch")


class ChargeManager(ScrollableContainer):
    """Manage the available ChargeCodes in the Database.

    This tool presents a tabular list of ChargeCodes, along with
    buttons to add and remove items from the database.
    """

    # Info is just a formatted version of the docstring.
    info = (
        __doc__.split("\n")[0]
        + "\n"
        + " ".join([line.strip() for line in __doc__.split("\n")[1:]])
    )

    data = reactive(Table())

    def get_data(self) -> Table:
        """Function to retrieve Thymed data."""
        with open(thymed._CHARGES) as f:
            try:
                codes = json.load(f, object_hook=thymed.object_decoder)

                # Sort the codes dictionary by key (code id)
                sorted_codes = sorted(codes.items(), key=lambda kv: int(kv[0]))
                codes = [x[1] for x in sorted_codes]
            except json.JSONDecodeError:  # pragma: no cover
                self.notify("Got JSON Error", severity="error")
                # If the file is completely blank, we will get an error
                codes = dict()

        table = Table(style="spring_green2")
        table.add_column("ID", justify="right", style="green", no_wrap=True)
        table.add_column("NAME", style="spring_green3 italic")
        table.add_column("DESCRIPTION", style="spring_green4")
        table.add_column("ACTIVE", style="green")

        for code in codes:
            table.add_row(
                str(code.id), code.name, code.description, str(code.is_active)
            )

        return table

    @no_type_check
    def compose(self) -> ComposeResult:
        yield Title("ChargeCodes in Current Database")
        self.data = self.get_data()
        yield Static(self.data, classes="data")
        yield Container(
            Button("Add", variant="success", id="add"),
            Button("Remove", variant="error", id="remove"),
            classes="controls",
        )


class Statblock(Container):
    """A Block of statistics."""

    timecard: reactive[TimeCard | None] = reactive(None, recompose=True)
    period: reactive[str | None] = reactive("Week", recompose=True)
    delta: reactive[timedelta | None] = reactive(timedelta(days=7), recompose=True)

    @no_type_check
    def compose(self) -> ComposeResult:
        end = datetime.today()
        start = end - self.delta
        try:
            self.data = self.timecard.general_report(start, end)
        except AttributeError:
            self.data = "Data and Statistics"
        yield Static(f"Period = {self.period}")
        yield Static(f"Days = {self.delta.days}")


class Reporting(Container):
    """Reporting functionality.

    This applet can pull a TimeCard for a given ChargeCode.
    Simply select the desired ChargeCode from the datatable
    and the graph will update automatically. The reporting period
    can be modified via the toggle button (current period graphed
    is written in the button). Results can also be exported for
    long term storage or additional processing.
    """

    # Info is just a formatted version of the docstring.
    info = (
        __doc__.split("\n")[0]
        + "\n"
        + " ".join([line.strip() for line in __doc__.split("\n")[1:]])
    )

    # TODO: Initialize the code to be the Thymed default code option.
    code: reactive[str | None] = reactive(0)
    name: reactive[str | None] = reactive(None)
    delta: reactive[timedelta] = reactive(timedelta(days=35))
    codes = reactive(DataTable(name="ChargeCodes"))
    # plot = reactive(None, recompose=True)
    plot = PlotextPlot()

    def get_codes(self) -> Table:
        """Function to retrieve Thymed data."""
        # WTF does clear even do??
        # I need to hard reset it to get the behavior I want.
        self.codes.clear(columns=True)
        self.codes = DataTable(name="ChargeCodes")
        self.codes.add_columns("ID", "NAME")

        with open(thymed._CHARGES) as f:
            try:
                codes = json.load(f, object_hook=thymed.object_decoder)

                # Sort the codes dictionary by key (code id)
                sorted_codes = sorted(codes.items(), key=lambda kv: int(kv[0]))
                codes = [x[1] for x in sorted_codes]
            except json.JSONDecodeError:  # pragma: no cover
                self.notify("Got JSON Error", severity="error")
                # If the file is completely blank, we will get an error
                codes = dict()

        for code in codes:
            self.codes.add_row(str(code.id), code.name)

    def on_mount(self):
        """Initialize the plot."""
        self.plot = self.query_one(PlotextPlot)
        plt = self.plot.plt
        y = plt.sin()  # sinusoidal test signal
        plt.scatter(y)
        plt.title("Scatter Plot")

    def on_data_table_row_selected(self, event: DataTable.RowSelected):
        """What to do when a new row is selected."""
        id, name = event.data_table.get_row(event.row_key)
        self.code = int(id)
        self.name = name
        self.replot()

    def replot(self) -> None:
        """Call whenever we need to redo the plot."""
        plt = self.plot.plt
        card = TimeCard(self.code)
        end = datetime.today()
        start = end - self.delta
        try:
            df = card.general_report(start, end)
            plot_data = df["hours"].groupby(df["date"]).sum()
            # TODO: Make the plot show an exact range, whether or not work entries are present. (Create a PR later.)
            plt.clear_data()
            plt.bar(plot_data.index, plot_data)
            plt.title(self.name)
            plt.xlabel("Date")
            plt.ylabel("Hours")

            # plt.set_time0(datetime.strftime(start, "%d/%m/%Y"), "d/m/Y")

            self.plot.refresh()
        except ThymedError:
            self.notify(
                "Problem with that ChargeCode...", severity="error", title="Error"
            )

    @textual.on(Button.Pressed, "#period")
    def cycle_period(self) -> None:
        """Change the timedelta period."""
        stats = self.query_one(Statblock)
        period, delta = next(PERIODS)
        stats.period = period
        stats.delta = delta
        self.delta = delta
        self.replot()

    @textual.on(Button.Pressed, "#export")
    def write_excel(self) -> None:
        """Exports the data to an excel workbook."""
        card = TimeCard(self.code)
        end = datetime.today()
        start = end - self.delta
        df = card.general_report(start, end)
        folder = Path(thymed.get_setting("reporting", "export_dir", Path.cwd()))
        df.to_excel(folder / f"timecard_{self.name}.xlsx")
        df.to_csv(folder / f"timecard_{self.name}.csv")
        self.notify(f"Exported {self.name} to {folder}", title="Export")

    @no_type_check
    def compose(self) -> ComposeResult:
        self.get_codes()
        self.codes.cursor_type = "row"
        yield Grid(
            self.plot,
            self.codes,
            # Placeholder(self.name),
            Statblock(),
            Container(
                # Title("Period"), Rule(),
                Button("Period", id="period", variant="warning"),
                Static(),
                Button("Export", variant="success", id="export"),
            ),
        )


def code_names() -> dict[str, str]:
    """Return ``{id: name}`` for every ChargeCode in the database, sorted by id."""
    try:
        with open(thymed._CHARGES) as f:
            codes = json.load(f, object_hook=thymed.object_decoder)
    except (json.JSONDecodeError, OSError):
        return {}
    return {
        str(code.id): code.name
        for _, code in sorted(codes.items(), key=lambda kv: int(kv[0]))
    }


def code_options() -> list[tuple[str, str]]:
    """Return ``(label, id)`` pairs for every ChargeCode in the database."""
    return [(f"{id} - {name}", id) for id, name in code_names().items()]


class SettingRow(Horizontal):
    """A single labelled row in the Settings applet."""

    pass


class Settings(ScrollableContainer):
    """View and change various settings relating to Thymed.

    Changes are saved to the Thymed config file immediately. Data files
    that don't exist yet are created for you; existing files must be
    valid Thymed JSON files. Press Enter in a field or hit Apply to save.
    """

    # Info is just a formatted version of the docstring.
    info = (
        __doc__.split("\n")[0]
        + "\n"
        + " ".join([line.strip() for line in __doc__.split("\n")[1:]])
    )

    @no_type_check
    def compose(self) -> ComposeResult:
        default = str(thymed.get_setting("database", "default", ""))
        options = code_options()
        default_value = default if default in [v for _, v in options] else Select.NULL
        themes = sorted(self.app.available_themes)

        yield Title("Data Files", classes="setting-title")
        yield SettingRow(
            Static("Punch data file:", classes="setting-label"),
            Input(value=str(thymed._DATA), id="setting_data"),
            Button("Apply", variant="primary", id="apply_data"),
        )
        yield SettingRow(
            Static("ChargeCode file:", classes="setting-label"),
            Input(value=str(thymed._CHARGES), id="setting_charges"),
            Button("Apply", variant="primary", id="apply_charges"),
        )

        yield Title("Defaults", classes="setting-title")
        yield SettingRow(
            Static("Default ChargeCode:", classes="setting-label"),
            Select(
                options,
                value=default_value,
                prompt="No default",
                id="setting_default",
            ),
        )
        yield SettingRow(
            Static("Report export folder:", classes="setting-label"),
            Input(
                value=str(thymed.get_setting("reporting", "export_dir", Path.cwd())),
                id="setting_export",
            ),
            Button("Apply", variant="primary", id="apply_export"),
        )

        yield Title("Appearance", classes="setting-title")
        yield SettingRow(
            Static("Theme:", classes="setting-label"),
            Select(
                [(name, name) for name in themes],
                value=self.app.theme,
                allow_blank=False,
                id="setting_theme",
            ),
        )

        yield Static(
            f"Config file: {thymed._CONFIG}",
            classes="setting-note",
        )

    def apply_data_file(self) -> None:
        """Switch the punch data file to the one entered."""
        field = self.query_one("#setting_data", Input)
        try:
            new = thymed.set_data_file(field.value)
        except (ThymedError, OSError) as exc:
            self.notify(str(exc), title="Settings", severity="error")
            return
        field.value = str(new)
        self.notify(f"Punch data file set to {new}", title="Settings")

    def apply_charges_file(self) -> None:
        """Switch the ChargeCode file to the one entered."""
        field = self.query_one("#setting_charges", Input)
        try:
            new = thymed.set_charges_file(field.value)
        except (ThymedError, OSError) as exc:
            self.notify(str(exc), title="Settings", severity="error")
            return
        field.value = str(new)
        # The available codes probably changed, so refresh the default picker.
        select = self.query_one("#setting_default", Select)
        options = code_options()
        select.set_options(options)
        default = str(thymed.get_setting("database", "default", ""))
        if default in [v for _, v in options]:
            select.value = default
        self.notify(f"ChargeCode file set to {new}", title="Settings")

    def apply_export_dir(self) -> None:
        """Set the folder reports are exported to."""
        field = self.query_one("#setting_export", Input)
        folder = Path(field.value).expanduser()
        if folder.exists() and not folder.is_dir():
            self.notify(
                f"{folder} is not a folder.", title="Settings", severity="error"
            )
            return
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.notify(str(exc), title="Settings", severity="error")
            return
        folder = folder.resolve()
        field.value = str(folder)
        thymed.set_setting("reporting", "export_dir", folder.as_posix())
        self.notify(f"Reports will export to {folder}", title="Settings")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle the Apply buttons."""
        actions = {
            "apply_data": self.apply_data_file,
            "apply_charges": self.apply_charges_file,
            "apply_export": self.apply_export_dir,
        }
        if event.button.id in actions:
            event.stop()
            actions[event.button.id]()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Pressing Enter in a field is the same as hitting Apply."""
        actions = {
            "setting_data": self.apply_data_file,
            "setting_charges": self.apply_charges_file,
            "setting_export": self.apply_export_dir,
        }
        if event.input.id in actions:
            event.stop()
            actions[event.input.id]()

    def on_select_changed(self, event: Select.Changed) -> None:
        """Persist dropdown settings as soon as they change."""
        if event.select.id == "setting_default":
            if event.value is Select.NULL:
                return
            if str(event.value) != str(thymed.get_setting("database", "default")):
                thymed.set_default_code(int(event.value))
                self.notify(
                    f"Default ChargeCode set to {event.value}", title="Settings"
                )
        elif event.select.id == "setting_theme":
            if event.value != self.app.theme:
                self.app.theme = str(event.value)
                thymed.set_setting("tui", "theme", str(event.value))


class UnderConstruction(Container):
    """This feature is still WIP.

    Still working on building this feature out. For now, we can show you
    a structurally equivalent placeholder!
    """

    # Info is just a formatted version of the docstring.
    info = (
        __doc__.split("\n")[0]
        + "\n"
        + " ".join([line.strip() for line in __doc__.split("\n")[1:]])
    )

    @no_type_check
    def compose(self) -> ComposeResult:
        yield Title("🛠 WIP 🛠")


class EntryForm(Container):
    """Timesheet Entry form.

    The Entry Form offers another option for chargecode
    data entry. Instead of punching in and out of a code,
    sometimes it may be necessary or convenient to enter
    information directly. With this form, you can define
    in- and out- date and times for a specific ChargeCode.
    """

    # Info is just a formatted version of the docstring.
    info = (
        __doc__.split("\n")[0]
        + "\n"
        + " ".join([line.strip() for line in __doc__.split("\n")[1:]])
    )

    def get_data(self) -> list:
        """Function to retrieve Thymed data."""
        with open(thymed._CHARGES) as f:
            try:
                codes = json.load(f, object_hook=thymed.object_decoder)

                # Sort the codes dictionary by key (code id)
                sorted_codes = sorted(codes.items(), key=lambda kv: int(kv[0]))
                codes = [x[1] for x in sorted_codes]
            except json.JSONDecodeError:  # pragma: no cover
                self.notify("Got JSON Error", severity="error")
                # If the file is completely blank, we will get an error
                codes = [("No Codes Found", 0)]

        out = []
        for code in codes:
            out.append((code.name, str(code.id)))

        return out

    @no_type_check
    def compose(self) -> ComposeResult:
        yield Grid(
            Title("Time Entry Form", id="question"),
            Static("ChargeCode: ", classes="right"),
            Select(options=self.get_data(), id="entry_id"),
            Static("Date: ", classes="right"),
            Input(placeholder="YYYYMMDD ex. 17760704", id="entry_date"),
            Static("Time In: ", classes="right"),
            Input(placeholder="HHMM ex. 0815", id="entry_in"),
            Static("Time Out: ", classes="right"),
            Input(placeholder="HHMM ex. 1730", id="entry_out"),
            Button("Submit", variant="success", id="submit"),
            id="form",
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle the submit button press."""
        if event.button.id != "submit":
            return

        try:
            entry_id = self.query_one("#entry_id").value
            if entry_id is None:
                self.notify(
                    "Please select a ChargeCode.", title="Error", severity="error"
                )
                return

            entry_date_str = str(self.query_one("#entry_date").value)
            entry_date = datetime.strptime(entry_date_str, "%Y%m%d")

            entry_in_str = str(self.query_one("#entry_in").value)
            entry_in_time = datetime.strptime(entry_in_str, "%H%M").time()

            entry_out_str = str(self.query_one("#entry_out").value)
            entry_out_time = datetime.strptime(entry_out_str, "%H%M").time()

            start_dt = datetime.combine(entry_date.date(), entry_in_time)
            end_dt = datetime.combine(entry_date.date(), entry_out_time)

            if end_dt <= start_dt:
                self.notify(
                    "Out time must be after In time.", title="Error", severity="error"
                )
                return

            code = thymed.get_code(int(entry_id))
            if code:
                code.times.append((start_dt, end_dt))
                code.write_json()
                self.notify(
                    f"Entered information for {code.name}:\n"
                    f"Date={entry_date.date()}\n"
                    f"Time_In={entry_in_time}\n"
                    f"Time_Out={entry_out_time}",
                    title="Time Entry Success",
                    severity="information",
                )
                # Clear inputs after success
                self.query_one("#entry_date").value = ""
                self.query_one("#entry_in").value = ""
                self.query_one("#entry_out").value = ""
            else:
                self.notify(
                    f"Cannot find the charge code with id: {entry_id}",
                    title="Error",
                    severity="error",
                )

        except ValueError:
            self.notify(
                "Invalid Date or Time format. Please use YYYYMMDD and HHMM.",
                title="Input Error",
                severity="error",
            )
        except Exception as e:
            self.notify(
                f"An unexpected error occurred: {e}", title="Error", severity="error"
            )


JOURNAL_ROWS = 10
JOURNAL_COLUMNS = ("Code", "Tag", "In", "Out", "Duration", "Name")
DATE_FORMATS = ("%Y-%m-%d", "%Y%m%d")
TIME_FORMATS = ("%H%M", "%H:%M")
TIME_RESTRICT = r"[0-9:]*"


def parse_time(text: str) -> time | None:
    """Parse ``HHMM`` or ``HH:MM`` into a time.

    Args:
        text: The time as typed by the user.

    Returns:
        The parsed time, or ``None`` if the text is blank.

    Raises:
        ValueError: If the text isn't blank and isn't a valid time.
    """
    text = text.strip()
    if not text:
        return None
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    raise ValueError(f"Invalid time {text!r}. Use HHMM or HH:MM.")


def parse_date(text: str) -> date:
    """Parse ``YYYY-MM-DD`` or ``YYYYMMDD`` into a date.

    Args:
        text: The date as typed by the user.

    Returns:
        The parsed date.

    Raises:
        ValueError: If the text isn't a valid date.
    """
    text = text.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Invalid date {text!r}. Use YYYY-MM-DD.")


class Journal(ScrollableContainer):
    """Log multiple ChargeCodes within a single day.

    Pick the date at the top and enter the start of your day in the first
    In field. On each row, pick a Code and enter the time you stopped
    working on it; the next row starts when the row above ends. A row
    with an Out time but no Code is a break and isn't logged. Times are
    HHMM or HH:MM. Hit Submit to write every completed row.
    """

    # Info is just a formatted version of the docstring.
    info = (
        __doc__.split("\n")[0]
        + "\n"
        + " ".join([line.strip() for line in __doc__.split("\n")[1:]])
    )

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.names = code_names()

    @no_type_check
    def compose(self) -> ComposeResult:
        yield Horizontal(
            Static("Date:", classes="journal-label"),
            Button("◀", id="journal_prev", compact=True),
            Input(
                value=date.today().isoformat(),
                placeholder="YYYY-MM-DD",
                restrict=r"[0-9-]*",
                max_length=10,
                id="journal_date",
                compact=True,
            ),
            Button("▶", id="journal_next", compact=True),
            Button("Today", id="journal_today", compact=True),
            id="journal_datebar",
        )
        options = [(id, id) for id in self.names]
        with Grid(id="journal_grid"):
            for title in JOURNAL_COLUMNS:
                yield Static(title, classes="journal-header")
            for row in range(JOURNAL_ROWS):
                yield Select(
                    options, prompt="--", id=f"journal_code_{row}", compact=True
                )
                yield Input(
                    placeholder="tag",
                    max_length=16,
                    id=f"journal_tag_{row}",
                    compact=True,
                )
                if row == 0:
                    yield Input(
                        placeholder="HHMM",
                        restrict=TIME_RESTRICT,
                        max_length=5,
                        id="journal_in_0",
                        compact=True,
                    )
                else:
                    yield Static("--:--", id=f"journal_in_{row}", classes="journal-in")
                yield Input(
                    placeholder="HHMM",
                    restrict=TIME_RESTRICT,
                    max_length=5,
                    id=f"journal_out_{row}",
                    compact=True,
                )
                yield Static("", id=f"journal_dur_{row}", classes="journal-dur")
                yield Static("", id=f"journal_name_{row}", classes="journal-name")
        yield Horizontal(
            Button("Submit", variant="success", id="journal_submit"),
            Button("Clear", variant="warning", id="journal_clear"),
            id="journal_controls",
        )

    @staticmethod
    def display_time(text: str) -> str:
        """Format raw time text for the read-only In column."""
        try:
            parsed = parse_time(text)
        except ValueError:
            return "??:??"
        return "--:--" if parsed is None else f"{parsed:%H:%M}"

    @staticmethod
    def display_duration(start_text: str, end_text: str) -> str:
        """Format the time between In and Out as decimal hours."""
        try:
            start = parse_time(start_text)
            end = parse_time(end_text)
        except ValueError:
            return "??"
        if start is None or end is None:
            return ""
        minutes = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
        if minutes <= 0:
            return "??"
        return f"{minutes / 60:.2f} h"

    def update_times(self) -> None:
        """Chain each row's In from the Out above, and refresh the durations."""
        start = self.query_one("#journal_in_0", Input).value
        for row in range(JOURNAL_ROWS):
            end = self.query_one(f"#journal_out_{row}", Input).value
            if row > 0:
                self.query_one(f"#journal_in_{row}", Static).update(
                    self.display_time(start)
                )
            self.query_one(f"#journal_dur_{row}", Static).update(
                self.display_duration(start, end)
            )
            start = end

    def on_input_changed(self, event: Input.Changed) -> None:
        """Keep the chained In times and durations in sync."""
        input_id = event.input.id or ""
        if input_id == "journal_in_0" or input_id.startswith("journal_out_"):
            event.stop()
            self.update_times()

    def on_select_changed(self, event: Select.Changed) -> None:
        """Look up the Name for the selected Code."""
        select_id = event.select.id or ""
        if not select_id.startswith("journal_code_"):
            return
        event.stop()
        row = select_id.rsplit("_", 1)[1]
        name = "" if event.value is Select.NULL else self.names.get(event.value, "")
        self.query_one(f"#journal_name_{row}", Static).update(name)

    def shift_date(self, days: int | None) -> None:
        """Move the selected date by ``days``, or back to today if ``None``."""
        field = self.query_one("#journal_date", Input)
        if days is None:
            field.value = date.today().isoformat()
            return
        try:
            current = parse_date(field.value)
        except ValueError as exc:
            self.notify(str(exc), title="Journal", severity="error")
            return
        field.value = (current + timedelta(days=days)).isoformat()

    def collect_entries(self) -> list[tuple[str, datetime, datetime]]:
        """Read the grid and collect the rows to log.

        Returns:
            ``(code_id, start, end)`` for every row with a Code.

        Raises:
            ValueError: With a user-facing message if any row is invalid.
        """
        day = parse_date(self.query_one("#journal_date", Input).value)
        try:
            start = parse_time(self.query_one("#journal_in_0", Input).value)
        except ValueError as exc:
            raise ValueError(f"Row 1 In: {exc}") from exc

        entries = []
        for row in range(JOURNAL_ROWS):
            label = f"Row {row + 1}"
            code = self.query_one(f"#journal_code_{row}", Select).value
            try:
                end = parse_time(self.query_one(f"#journal_out_{row}", Input).value)
            except ValueError as exc:
                raise ValueError(f"{label} Out: {exc}") from exc

            if code is not Select.NULL:
                if start is None:
                    raise ValueError(f"{label} has a Code but no In time.")
                if end is None:
                    raise ValueError(f"{label} has a Code but no Out time.")
                if end <= start:
                    raise ValueError(f"{label}: Out must be after In.")
                entries.append(
                    (
                        str(code),
                        datetime.combine(day, start),
                        datetime.combine(day, end),
                    )
                )
            # The next row always starts when this one ends.
            start = end
        return entries

    def submit(self) -> None:
        """Validate the grid and write every logged row to the database."""
        try:
            entries = self.collect_entries()
        except ValueError as exc:
            self.notify(str(exc), title="Journal", severity="error")
            return
        if not entries:
            self.notify(
                "Nothing to log. Pick a Code on at least one row.",
                title="Journal",
                severity="warning",
            )
            return

        by_code: dict[str, list[tuple[datetime, datetime]]] = {}
        for code_id, start, end in entries:
            by_code.setdefault(code_id, []).append((start, end))

        # Make sure every code still exists before writing anything.
        missing = [code_id for code_id in by_code if code_id not in code_names()]
        if missing:
            self.notify(
                f"ChargeCode(s) no longer in the database: {', '.join(missing)}",
                title="Journal",
                severity="error",
            )
            return

        for code_id, times in by_code.items():
            code = thymed.get_code(int(code_id))
            if code.is_active:
                # Keep an open punch last, so the next punch still closes it.
                code.times[-1:-1] = times
            else:
                code.times.extend(times)
            code.write_json()

        hours = sum((end - start).total_seconds() for _, start, end in entries) / 3600
        day = entries[0][1].date()
        self.notify(
            f"Logged {len(entries)} entries ({hours:.2f} h) on {day}.",
            title="Journal",
        )
        self.clear_rows()

    def clear_rows(self) -> None:
        """Reset every row, keeping the selected date."""
        for select in self.query(Select):
            select.clear()
        for field in self.query(Input):
            if field.id != "journal_date":
                field.value = ""

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle the date and form buttons."""
        actions = {
            "journal_prev": lambda: self.shift_date(-1),
            "journal_next": lambda: self.shift_date(1),
            "journal_today": lambda: self.shift_date(None),
            "journal_submit": self.submit,
            "journal_clear": self.clear_rows,
        }
        if event.button.id in actions:
            event.stop()
            actions[event.button.id]()


class Body(Container):
    """The Body is a container in the app that has dynamic widgets inside.

    The information pane displays text with instructions about the current
    active applet.

    The applet is the functional tool of the application. There are multiple
    applets available and which one is shown here is toggled via
    the sidebar menu or keybindings.
    """

    @no_type_check
    def compose(self) -> ComposeResult:
        yield InfoPane(id="info")
        # Build a fresh applet per app; a class-level widget would be shared.
        yield PunchForm(id="applet")


class AddScreen(ModalScreen):
    """Screen with a dialog to add a ChargeCode."""

    @no_type_check
    def compose(self) -> ComposeResult:
        yield Grid(
            Title("Add new ChargeCode information", id="question"),
            Static("ID Number: ", classes="right"),
            Input(placeholder="123456", id="charge_id"),
            Static("Name: ", classes="right"),
            Input(placeholder="Name", id="charge_name"),
            Static("Description: ", classes="right"),
            Input(placeholder="Description", id="charge_description", classes="long"),
            Static(),
            Static(
                "Note: After submitting, you need to reload the Manager screen to see your new ChargeCode (Hit F2)."
            ),
            Button("Submit", variant="success", id="submit"),
            Button("Cancel", variant="primary", id="cancel"),
            id="dialog",
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        charge_id = self.query_one("#charge_id").value
        charge_name = self.query_one("#charge_name").value
        charge_description = self.query_one("#charge_description").value
        data = [charge_id, charge_name, charge_description]
        if event.button.id == "submit":
            self.dismiss(data)
        else:
            self.app.pop_screen()


class RemoveScreen(ModalScreen):
    """Screen with a dialog to remove a ChargeCode."""

    def get_data(self) -> list:
        """Function to retrieve Thymed data."""
        with open(thymed._CHARGES) as f:
            try:
                codes = json.load(f, object_hook=thymed.object_decoder)

                # Sort the codes dictionary by key (code id)
                sorted_codes = sorted(codes.items(), key=lambda kv: int(kv[0]))
                codes = [x[1] for x in sorted_codes]
            except json.JSONDecodeError:  # pragma: no cover
                self.notify("Got JSON Error", severity="error")
                # If the file is completely blank, we will get an error
                codes = [("No Codes Found", 0)]

        out = []
        for code in codes:
            out.append((code.name, str(code.id)))

        return out

    @no_type_check
    def compose(self) -> ComposeResult:
        yield Grid(
            Title("Remove ChargeCode information", id="question"),
            Static("ID Number: ", classes="right"),
            Select(options=self.get_data(), id="charge_id"),
            Static(
                "THIS WILL IMMEDIATELY DELETE THE CODE AND ALL PUNCH DATA! IT CANNOT BE UNDONE!",
                id="warning",
            ),
            Button("DELETE IT", variant="error", id="submit"),
            Button("Cancel", variant="primary", id="cancel"),
            id="dialog",
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        charge_id = self.query_one("#charge_id").value
        data = [charge_id]
        if event.button.id == "submit":
            self.dismiss(data)
        else:
            self.app.pop_screen()


class ThymedApp(App[None]):
    CSS_PATH = "thymed.tcss"
    TITLE = "Thymed App"
    BINDINGS = [
        ("m", "toggle_sidebar", "Menu"),
        ("f1", "launch_punch", "Punch Screen"),
        ("f2", "launch_chargecode", "ChargeCode Manager"),
        ("f3", "launch_entry", "Entry Form"),
        ("f4", "launch_report", "Reporting"),
        ("f5", "launch_journal", "Journal"),
        ("f12", "launch_settings", "Settings"),
        Binding("escape", "app.quit", "Quit", show=True),
    ]

    show_sidebar = reactive(False)

    @no_type_check
    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Container(Sidebar(classes="-hidden"), Body())
        yield Footer()

    def on_mount(self) -> None:
        """Apply persisted appearance settings."""
        theme = thymed.get_setting("tui", "theme")
        if theme in self.available_themes:
            self.theme = theme

    def on_ready(self) -> None:
        self.update_clock()
        self.set_interval(1, self.update_clock)

    def update_clock(self) -> None:
        clock = datetime.now()
        try:
            self.query_one(Digits).update(f"{clock:%a %d %b %Y, %I:%M%p}")
        except NoMatches:
            # We build and destroy the clock with the active applet.
            # A lot of the time it just doesn't exist, so ignore this.
            pass

    async def action_launch_punch(self) -> None:
        """This method 'launches' the punch form applet."""
        await self.query_one("#applet").remove()
        new = PunchForm(id="applet")
        self.query_one(InfoPane).info = new.info
        self.query_one(Body).mount(new)

    async def action_launch_chargecode(self) -> None:
        """This method 'launches' the chargecode manager applet."""
        await self.query_one("#applet").remove()
        new = ChargeManager(id="applet")
        self.query_one(InfoPane).info = new.info
        self.query_one(Body).mount(new)

    async def action_launch_report(self) -> None:
        """This method 'launches' the reporting applet."""
        await self.query_one("#applet").remove()
        new = Reporting(id="applet")
        self.query_one(InfoPane).info = new.info
        self.query_one(Body).mount(new)

    async def action_launch_entry(self) -> None:
        """This method 'launches' the entry applet."""
        await self.query_one("#applet").remove()
        new = EntryForm(id="applet")
        self.query_one(InfoPane).info = new.info
        self.query_one(Body).mount(new)

    async def action_launch_journal(self) -> None:
        """This method 'launches' the journal applet."""
        await self.query_one("#applet").remove()
        new = Journal(id="applet")
        self.query_one(InfoPane).info = new.info
        self.query_one(Body).mount(new)

    async def action_launch_settings(self) -> None:
        """This method 'launches' the settings applet."""
        await self.query_one("#applet").remove()
        new = Settings(id="applet")
        self.query_one(InfoPane).info = new.info
        self.query_one(Body).mount(new)

    def action_toggle_sidebar(self) -> None:
        sidebar = self.query_one(Sidebar)
        self.set_focus(None)
        if sidebar.has_class("-hidden"):
            sidebar.remove_class("-hidden")
        else:
            if sidebar.query("*:focus"):
                self.screen.set_focus(None)
            sidebar.add_class("-hidden")

    def punch(self, id: int):
        """Method to do the chargecode punching."""
        title = "Punch"
        try:
            # To do the Thymed stuff for punching
            code = thymed.get_code(int(id))
            if not code:
                # The get_code function handles KeyErrors for the CLI.
                # It returns a None value in this case only.
                raise KeyError
            status_pre = "Active" if code.is_active else "Inactive"
            code.punch()
            code.write_class()
            code.write_json()
            status_post = "Active" if code.is_active else "Inactive"
            message = f"Punching Charge: {id}, {code.name}.\nFrom {status_pre} to {status_post}"
            severity = "information"
        except KeyError:
            # If things don't work notify the user to try again.
            message = f"Cannot find the charge code with id: {id}"
            severity = "error"

        self.notify(message, title=title, severity=severity)

    @textual.on(Input.Submitted, "#chargecode")
    def charge_submitted(self, event: Input.Submitted) -> None:
        """Event handler called when Input is submitted."""
        field = event.input
        if field.id == "chargecode":
            id = event.value
            if id != "":
                field.value = ""
                self.punch(id)

    @textual.on(Button.Pressed, "#punch")
    def punch_pressed(self, event: Button.Pressed) -> None:
        """Event handler called when Buttons are pressed."""
        field = self.query_one("#chargecode")
        id = field.value
        if id != "":
            field.value = ""
            self.punch(id)

    @textual.on(Button.Pressed, ".option")
    async def option_buttons(self, event: Button.Pressed) -> None:
        """What to do when the option buttons are pressed."""
        classes = event.button.classes

        if "punch" in classes:
            self.action_toggle_sidebar()
            await self.action_launch_punch()
        elif "charge" in classes:
            self.action_toggle_sidebar()
            await self.action_launch_chargecode()
        elif "report" in classes:
            self.action_toggle_sidebar()
            await self.action_launch_report()
        elif "entry" in classes:
            self.action_toggle_sidebar()
            await self.action_launch_entry()
        elif "journal" in classes:
            self.action_toggle_sidebar()
            await self.action_launch_journal()
        elif "settings" in classes:
            self.action_toggle_sidebar()
            await self.action_launch_settings()

    @textual.on(Button.Pressed, "#add")
    def code_screen(self, event: Button.Pressed) -> None:
        """When we want to add a chargecode.

        When the AddScreen is dismissed, it will call the
        callback function below.
        """

        def add_code(data: list):
            """Method to actually build a ChargeCode object.

            This method gets called after the AddScreen is dismissed.
            It takes data and calls the base Thymed methods to build
            a ChargeCode object, then write it to the database.

            After we finish adding the code, we call get_data on
            the ChargeManager screen to refresh the table.
            """
            id, name, description = data
            charge = thymed.ChargeCode(name, description, int(id))
            charge.write_class()

            applet = self.query_one("#applet")
            applet.data = applet.get_data()

        self.push_screen(AddScreen(), add_code)

    @textual.on(Button.Pressed, "#remove")
    def remove_screen(self, event: Button.Pressed) -> None:
        """When we want to remove a chargecode.

        When the RemoveScreen is dismissed, it will call the
        callback function below.
        """

        def remove_code(data: list):
            """Method to actually remove the ChargeCode and data.

            This method gets called after the RemoveScreen is dismissed.
            It takes data and calls the base Thymed methods to remove
            a ChargeCode object and it's corresponding punch data.

            After we finish removing the code, we call get_data on
            the ChargeManager screen to refresh the table.
            """
            id = data[0]
            thymed.delete_charge(id)

            applet = self.query_one("#applet")
            applet.data = applet.get_data()

        self.push_screen(RemoveScreen(), remove_code)

    def action_open_link(self, link: str) -> None:
        self.app.bell()
        import webbrowser

        webbrowser.open(link)


if __name__ == "__main__":
    app = ThymedApp()
    app.run()
