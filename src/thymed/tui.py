"""The main Thymed Textual App.

This module contains the code for the Textual TUI of the main Textual
app. The Textual app has a simple interface with a dynamic applet,
surrounded by a header and footer. Most of the functionality comes with
the dynamic sidebar of functions.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, time, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any, no_type_check

import pandas as pd
import textual
from rich.console import RenderableType
from rich.table import Table
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import (
    Container,
    Grid,
    Horizontal,
    ScrollableContainer,
    VerticalScroll,
)
from textual.css.query import NoMatches
from textual.reactive import reactive
from textual.screen import ModalScreen
from textual.timer import Timer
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
    SelectionList,
    Static,
)
from textual.widgets._select import SelectCurrent

# from textual_datepicker import DateSelect
from textual_plotext import PlotextPlot

import thymed
from thymed import ThymedError, TimeCard
from thymed import journal as pages
from thymed.journal import parse_date, parse_time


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

# Reporting periods: key -> (label, days).
PERIODS = {
    "Week": ("Week · 7 days", 7),
    "BiWeek": ("BiWeek · 14 days", 14),
    "Month": ("Month · 30 days", 30),
    "Quarter": ("Quarter · 90 days", 90),
    "Year": ("Year · 365 days", 365),
}
DEFAULT_PERIOD = "Month"

# Chart types: key -> label.
CHARTS = {
    "line": "Line",
    "cumulative": "Cumulative line",
    "stacked": "Stacked bar",
    "clustered": "Clustered bar",
}
DEFAULT_CHART = "line"

# Time buckets, finest first: key -> caption word.
BUCKETS = {"D": "daily", "W-MON": "weekly", "MS": "monthly"}

# Clustered bars draw one bar per code per bucket. Past about this many
# bars they run together, so the buckets get coarser instead.
MAX_CLUSTERED_BARS = 40


def bucket_for(period: str, chart: str, n_codes: int) -> str:
    """Pick the time bucket for a chart.

    Running totals stay smooth day by day. Lines and stacked bars are
    daily up to a month, then weekly (starting Monday). Clustered bars
    take the finest bucket that keeps the bar count readable.
    """
    days = PERIODS[period][1]
    if chart == "cumulative":
        return "D"
    if chart != "clustered":
        return "D" if days <= 30 else "W-MON"
    counts = {"D": days, "W-MON": days // 7 + 1, "MS": days // 30 + 1}
    for freq, count in counts.items():
        if count * max(1, n_codes) <= MAX_CLUSTERED_BARS:
            return freq
    return "MS"


def bucket(data: pd.DataFrame, freq: str) -> pd.DataFrame:
    """Sum daily hours into ``freq`` buckets, each labelled by its first day."""
    if freq == "D":
        return data
    return data.resample(freq, label="left", closed="left").sum()


# Categorical series colors, in fixed order. Codes get the lowest free
# slot when selected, so a code keeps its color while it stays selected.
SERIES_COLORS = (
    "#338ced",  # blue
    "#e76624",  # orange
    "#00a888",  # aqua
    "#d28e05",  # yellow
    "#e24d8b",  # magenta
    "#0aac23",  # green
    "#9887ef",  # violet
    "#eb6263",  # red
)


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    """Convert ``"#rrggbb"`` to an RGB tuple (Plotext's color format)."""
    color = color.lstrip("#")
    return (int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16))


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


def daily_hours(code_id: int, start: date, end: date) -> pd.Series:
    """Hours charged to a ChargeCode on each day from ``start`` to ``end``.

    Every day in the range is present, so days without work are ``0.0``.
    Open punches (still clocked in) have no duration and don't count.
    """
    days = pd.date_range(start, end, freq="D")
    try:
        df = TimeCard(int(code_id)).general_report(
            datetime.combine(start, time.min), datetime.combine(end, time.max)
        )
        hours = df.duration.dt.total_seconds() / 3600
        by_day = hours.groupby(df.clock_in.dt.normalize()).sum()
    except (ThymedError, AttributeError, KeyError, TypeError, ValueError):
        # No punches at all (or a code that's gone missing).
        by_day = pd.Series(dtype=float)
    return by_day.reindex(days, fill_value=0.0).astype(float)


def format_duration(hours: float) -> str:
    """Format decimal hours as ``"12h 05m"``."""
    minutes = int(round(hours * 60))
    return f"{minutes // 60}h {minutes % 60:02d}m"


def share_bar(fraction: float, width: int = 10) -> str:
    """A small text bar showing ``fraction`` (0-1) of ``width`` cells."""
    filled = int(round(max(0.0, min(1.0, fraction)) * width))
    return "█" * filled + "░" * (width - filled)


class Reporting(Container):
    """Reporting functionality.

    Plot hours over time for one or more ChargeCodes at once. Tick codes
    in the list on the right to add them to the graph, and choose the
    reporting period and chart type from the dropdowns (both are
    remembered for next time). The totals table sums up each
    code over the period. Export writes the selected codes to Excel and
    CSV in your export folder (see Settings).
    """

    # Info is just a formatted version of the docstring.
    info = (
        __doc__.split("\n")[0]
        + "\n"
        + " ".join([line.strip() for line in __doc__.split("\n")[1:]])
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Load the ChargeCode names and the last period and chart used."""
        super().__init__(*args, **kwargs)
        self.names = code_names()
        period = thymed.get_setting("reporting", "period", DEFAULT_PERIOD)
        self.period = period if period in PERIODS else DEFAULT_PERIOD
        chart = thymed.get_setting("reporting", "chart", DEFAULT_CHART)
        self.chart = chart if chart in CHARTS else DEFAULT_CHART
        # What the graph shows right now (after bucketing / running totals).
        self.plotted = pd.DataFrame()
        # Color follows the code, not its position in the selection, so
        # (de)selecting one code never repaints the others.
        self.slots: dict[str, int] = {}

    @property
    def date_range(self) -> tuple[date, date]:
        """First and last day (inclusive) of the reporting period."""
        _, days = PERIODS[self.period]
        end = date.today()
        return end - timedelta(days=days - 1), end

    @property
    def selected(self) -> list[str]:
        """Selected code ids, in the order they were given a color."""
        return sorted(self.slots, key=self.slots.__getitem__)

    def color(self, code_id: str) -> str:
        """The series color assigned to a selected code."""
        return SERIES_COLORS[self.slots[code_id]]

    @no_type_check
    def compose(self) -> ComposeResult:
        default = str(thymed.get_setting("database", "default", ""))
        if default not in self.names and self.names:
            default = next(iter(self.names))
        if default in self.names:
            self.slots[default] = 0

        with Horizontal(id="report_toolbar"):
            yield Select(
                [(label, key) for key, (label, _) in PERIODS.items()],
                value=self.period,
                allow_blank=False,
                id="report_period",
            )
            yield Select(
                [(label, key) for key, label in CHARTS.items()],
                value=self.chart,
                allow_blank=False,
                id="report_chart",
            )
            yield Static(id="report_range")
            yield Button("Export", variant="success", id="export")
        with Horizontal(id="report_main"):
            plot = PlotextPlot(id="report_plot")
            plot.border_title = "Hours"
            yield plot
            codes = SelectionList[str](
                *(
                    (f"{id:>4}  {name}", id, id in self.slots)
                    for id, name in self.names.items()
                ),
                id="report_codes",
            )
            codes.border_title = "ChargeCodes"
            codes.border_subtitle = f"up to {len(SERIES_COLORS)}"
            yield codes
        stats = DataTable(id="report_stats", cursor_type="none", zebra_stripes=True)
        stats.border_title = "Totals"
        yield stats

    def on_mount(self) -> None:
        """Set up the totals table and draw the first report."""
        stats = self.query_one("#report_stats", DataTable)
        stats.add_columns(
            "", "ChargeCode", "Total", "Hours", "Days", "Avg / Day", "Share"
        )
        self.refresh_report()

    @textual.on(Select.Changed, "#report_period")
    def period_changed(self, event: Select.Changed) -> None:
        """A new reporting period was picked."""
        if event.value in PERIODS and event.value != self.period:
            self.period = str(event.value)
            thymed.set_setting("reporting", "period", self.period)
            self.refresh_report()

    @textual.on(Select.Changed, "#report_chart")
    def chart_changed(self, event: Select.Changed) -> None:
        """A new chart type was picked."""
        if event.value in CHARTS and event.value != self.chart:
            self.chart = str(event.value)
            thymed.set_setting("reporting", "chart", self.chart)
            self.refresh_report()

    @textual.on(SelectionList.SelectedChanged, "#report_codes")
    def codes_changed(self, event: SelectionList.SelectedChanged[str]) -> None:
        """Codes were (de)selected: hand out or free their colors."""
        chosen = set(event.selection_list.selected)
        for id in set(self.slots) - chosen:
            del self.slots[id]
        for id in event.selection_list.selected:
            if id in self.slots:
                continue
            free = set(range(len(SERIES_COLORS))) - set(self.slots.values())
            if not free:
                event.selection_list.deselect(id)
                self.notify(
                    f"Only {len(SERIES_COLORS)} codes can be plotted at once.",
                    severity="warning",
                    title="Reporting",
                )
                continue
            self.slots[id] = min(free)
        self.refresh_report()

    def collect(self) -> pd.DataFrame:
        """Daily hours for every selected code; one column per code id."""
        start, end = self.date_range
        return pd.DataFrame(
            {id: daily_hours(int(id), start, end) for id in self.selected},
            index=pd.date_range(start, end, freq="D"),
        )

    def refresh_report(self) -> None:
        """Redraw the range caption, the graph, and the totals table."""
        label, _ = PERIODS[self.period]
        start, end = self.date_range
        freq = bucket_for(self.period, self.chart, len(self.slots))
        kind = "running" if self.chart == "cumulative" else BUCKETS[freq]
        self.query_one("#report_range", Static).update(
            f"[b]{start:%d %b %Y}[/b]  to  [b]{end:%d %b %Y}[/b]"
            f"   [dim]{kind} totals[/dim]"
        )
        data = self.collect()
        self.draw_plot(data, freq)
        self.fill_stats(data, label)

    def draw_plot(self, data: pd.DataFrame, freq: str) -> None:
        """Draw the selected codes as the chosen chart type."""
        widget = self.query_one(PlotextPlot)
        widget.border_title = (
            "Cumulative hours" if self.chart == "cumulative" else "Hours"
        )
        plt = widget.plt
        plt.clear_data()
        plt.clear_figure()
        data = bucket(data, freq)
        if self.chart == "cumulative":
            data = data.cumsum()
        data = data.round(2)
        self.plotted = data

        names = [self.names.get(id, id) for id in data.columns]
        colors = [hex_to_rgb(self.color(id)) for id in data.columns]
        series = [data[id].tolist() for id in data.columns]
        if data.columns.empty:
            peak = 0.0
            plt.title("Tick a ChargeCode to plot it")
        elif self.chart in ("line", "cumulative"):
            peak = float(data.max().max())
            plt.date_form("Y-m-d", "d b")
            xs = [f"{day:%Y-%m-%d}" for day in data.index]
            for name, color, ys in zip(names, colors, series, strict=True):
                plt.plot(xs, ys, label=name, color=color, marker="fhd")
        else:
            # Bars sit at 1..n; label a handful of them with their dates.
            positions = [float(x) for x in range(1, len(data.index) + 1)]
            if self.chart == "stacked":
                # The bundled stub types one color/label, but plotext takes
                # a list of each for stacked bars.
                plt.stacked_bar(  # type: ignore[call-arg]
                    positions,
                    series,
                    color=colors,  # type: ignore[arg-type]
                    labels=names,
                    width=0.6,
                )
                peak = float(data.sum(axis=1).max())
            else:
                # Plotext's multiple_bar rounds few, wide groups so they
                # blur together; offsetting each code's bars keeps clear
                # gaps between groups.
                width = 0.75 / len(series)
                for k, (name, color, ys) in enumerate(
                    zip(names, colors, series, strict=True)
                ):
                    offset = (k - (len(series) - 1) / 2) * width
                    at = [x + offset for x in positions]
                    plt.bar(at, ys, color=color, label=name, width=width)
                peak = float(data.max().max())
            form = "%b %Y" if freq == "MS" else "%d %b"
            every = max(1, math.ceil(len(positions) / 8))
            plt.xticks(
                positions[::every],
                [f"{day:{form}}" for day in data.index[::every]],
            )
        # Whole-hour ticks, about five of them.
        step = max(1, math.ceil(peak / 5))
        top = step * (math.floor(peak / step) + 1)
        plt.yticks(list(range(0, top + 1, step)))
        plt.ylim(0, top)
        widget.refresh()

    def fill_stats(self, data: pd.DataFrame, label: str) -> None:
        """Sum up each selected code over the period."""
        stats = self.query_one("#report_stats", DataTable)
        # Rows get fresh keys each time: reusing a key can show a stale
        # cached render of that row.
        stats.clear()
        stats.border_title = f"Totals · {label}"
        grand = float(data.sum().sum())
        for id in data.columns:
            hours = data[id]
            total = float(hours.sum())
            worked = int((hours > 0).sum())
            share = total / grand if grand else 0.0
            stats.add_row(
                Text("━━━", style=f"bold {self.color(id)}"),
                Text(f"{id} · {self.names.get(id, id)}"),
                Text(format_duration(total), style="bold"),
                Text(f"{total:.2f}", justify="right"),
                Text(str(worked), justify="right"),
                Text(
                    format_duration(total / worked) if worked else "–",
                    justify="right",
                ),
                Text(f"{share_bar(share)} {share:>4.0%}"),
            )
        if len(data.columns) > 1:
            worked = int((data.sum(axis=1) > 0).sum())
            stats.add_row(
                Text(""),
                Text("All selected", style="bold"),
                Text(format_duration(grand), style="bold"),
                Text(f"{grand:.2f}", style="bold", justify="right"),
                Text(str(worked), style="bold", justify="right"),
                Text(
                    format_duration(grand / worked) if worked else "–",
                    style="bold",
                    justify="right",
                ),
                Text(""),
            )

    @textual.on(Button.Pressed, "#export")
    def write_excel(self) -> None:
        """Export the selected codes to an Excel workbook and a CSV file."""
        if not self.slots:
            self.notify("Select a ChargeCode to export.", severity="warning")
            return
        start, end = self.date_range
        entries = []
        for id in self.selected:
            try:
                df = TimeCard(int(id)).general_report(
                    datetime.combine(start, time.min), datetime.combine(end, time.max)
                )
            except (ThymedError, AttributeError):
                continue
            df.insert(0, "code", self.names.get(id, id))
            df.insert(0, "code_id", int(id))
            entries.append(df)
        entries_df = (
            pd.concat(entries, ignore_index=True) if entries else pd.DataFrame()
        )
        daily = self.collect().rename(columns=self.names)
        daily.index.name = "date"
        summary = pd.DataFrame(
            {
                "code": daily.columns,
                "hours": daily.sum().round(2).values,
                "days_worked": (daily > 0).sum().values,
            }
        )

        folder = Path(thymed.get_setting("reporting", "export_dir", Path.cwd()))
        stem = f"thymed_{self.period.lower()}_{end:%Y-%m-%d}"
        with pd.ExcelWriter(folder / f"{stem}.xlsx") as writer:
            summary.to_excel(writer, sheet_name="Summary", index=False)
            daily.to_excel(writer, sheet_name="Daily")
            entries_df.to_excel(writer, sheet_name="Entries", index=False)
        entries_df.to_csv(folder / f"{stem}.csv", index=False)
        self.notify(f"Exported {stem} to {folder}", title="Export")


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
        yield SettingRow(
            Static("Journal file:", classes="setting-label"),
            Input(value=str(thymed._JOURNAL), id="setting_journal"),
            Button("Apply", variant="primary", id="apply_journal"),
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

    def apply_journal_file(self) -> None:
        """Switch the file Journal pages are saved to."""
        field = self.query_one("#setting_journal", Input)
        try:
            new = thymed.set_journal_file(field.value)
        except (ThymedError, OSError) as exc:
            self.notify(str(exc), title="Settings", severity="error")
            return
        field.value = str(new)
        self.notify(f"Journal file set to {new}", title="Settings")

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
            "apply_journal": self.apply_journal_file,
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
            "setting_journal": self.apply_journal_file,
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
TIME_RESTRICT = r"[0-9:]*"
FULL_DATE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{8}")
SAVE_DELAY = 0.5


class CodeSelect(Select[str]):
    """A narrow Select whose dropdown lists each Code with its Name.

    The dropdown is a screen overlay, so it can be wider than the
    column; once picked, the control itself shows only the Code.
    """

    def _watch_value(self, value: Any) -> None:
        super()._watch_value(value)
        if value == Select.NULL:
            return
        try:
            self.query_one(SelectCurrent).update(str(value))
        except NoMatches:  # pragma: no cover - set before mounting
            pass


class Journal(Container):
    """Log multiple ChargeCodes within a single day.

    Pick the date at the top and enter the start of your day in the first
    In field. On each row, pick a Code and enter the time you stopped
    working on it; the next row starts when the row above ends. A row
    with an Out time but no Code is a break and isn't logged. Times are
    HHMM or HH:MM. Pages save as you type and come back with their date;
    a day without a saved page is built from the punches already logged.
    Submit writes new and edited rows without duplicating earlier ones.
    Rebuild appears when punches were logged elsewhere after the page was
    saved.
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
        self.rows = JOURNAL_ROWS
        # The database punch each row mirrors, if any.
        self.origins: list[pages.Origin | None] = [None] * JOURNAL_ROWS
        # Rows whose dropdown has an extra option for a deleted Code.
        self.placeholders: set[int] = set()
        # The day on screen, and the page as last loaded or saved.
        self.day: date | None = None
        self.snapshot: dict[str, Any] | None = None
        self.pending: pages.JournalPage | None = None
        self.save_timer: Timer | None = None
        # A day with overlapping punches can't be edited as a chain.
        self.locked = False

    def code_options(self) -> list[tuple[str, str]]:
        """Dropdown options for every known Code."""
        return [(f"{id} - {name}", id) for id, name in self.names.items()]

    def row_widgets(self, row: int) -> list[Widget]:
        """Build the widgets for one row of the grid, in column order."""
        if row == 0:
            start: Widget = Input(
                placeholder="HHMM",
                restrict=TIME_RESTRICT,
                max_length=5,
                id="journal_in_0",
                compact=True,
            )
        else:
            start = Static("--:--", id=f"journal_in_{row}", classes="journal-in")
        return [
            CodeSelect(
                self.code_options(),
                prompt="--",
                id=f"journal_code_{row}",
                compact=True,
            ),
            Input(
                placeholder="tag",
                max_length=16,
                id=f"journal_tag_{row}",
                compact=True,
            ),
            start,
            Input(
                placeholder="HHMM",
                restrict=TIME_RESTRICT,
                max_length=5,
                id=f"journal_out_{row}",
                compact=True,
            ),
            Static("", id=f"journal_dur_{row}", classes="journal-dur"),
            Static("", id=f"journal_name_{row}", classes="journal-name"),
        ]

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
        with Grid(id="journal_header", classes="journal-columns"):
            for title in JOURNAL_COLUMNS:
                yield Static(title, classes="journal-header")
        with VerticalScroll(id="journal_rows"):
            with Grid(id="journal_grid", classes="journal-columns"):
                for row in range(JOURNAL_ROWS):
                    yield from self.row_widgets(row)
        with Grid(id="journal_footer", classes="journal-columns"):
            yield Static()
            yield Static()
            yield Static()
            yield Static("Total", classes="journal-total-label")
            yield Static("0.00 h", id="journal_total", classes="journal-dur")
            yield Static()
        yield Horizontal(
            Button("Add Row", variant="primary", id="journal_add", compact=True),
            Button("Summary", variant="primary", id="journal_summary", compact=True),
            Button("Submit", variant="success", id="journal_submit", compact=True),
            Button("Clear", variant="warning", id="journal_clear", compact=True),
            Button("Rebuild", variant="error", id="journal_rebuild", compact=True),
            id="journal_controls",
        )

    async def on_mount(self) -> None:
        """Open today's page."""
        self.query_one("#journal_rebuild", Button).display = False
        await self.load_for(date.today())

    def on_unmount(self) -> None:
        """Don't lose edits made in the last moment before leaving."""
        self.flush()

    async def add_row(self, focus: bool = True) -> None:
        """Add an empty row at the bottom of the grid.

        Args:
            focus: Scroll to the new row and focus its Code.
        """
        row = self.rows
        widgets = self.row_widgets(row)
        await self.query_one("#journal_grid", Grid).mount_all(widgets)
        self.rows += 1
        self.origins.append(None)
        self.update_times()
        if focus:
            scroll = self.query_one("#journal_rows", VerticalScroll)
            scroll.scroll_end(animate=False)
            widgets[0].focus()

    # Pages

    def page_from_grid(self, day: date) -> pages.JournalPage:
        """Read the grid into a page."""
        rows = []
        for row in range(self.rows):
            code = self.query_one(f"#journal_code_{row}", Select).value
            rows.append(
                pages.JournalRow(
                    code=None if code is Select.NULL else str(code),
                    tag=self.query_one(f"#journal_tag_{row}", Input).value,
                    out=self.query_one(f"#journal_out_{row}", Input).value,
                    origin=self.origins[row],
                )
            )
        start = self.query_one("#journal_in_0", Input).value
        return pages.JournalPage(day, start, rows)

    async def apply_page(self, page: pages.JournalPage) -> None:
        """Show a page in the grid, adding rows if it needs more."""
        while self.rows < len(page.rows):
            await self.add_row(focus=False)
        self.query_one("#journal_in_0", Input).value = page.start
        for row in range(self.rows):
            data = page.rows[row] if row < len(page.rows) else pages.JournalRow()
            select = self.query_one(f"#journal_code_{row}", Select)
            if data.code is not None and data.code not in self.names:
                # Keep rows for deleted Codes visible instead of failing.
                options = self.code_options()
                options.append((f"{data.code} - (deleted)", data.code))
                select.set_options(options)
                self.placeholders.add(row)
            elif row in self.placeholders:
                select.set_options(self.code_options())
                self.placeholders.discard(row)
            if data.code is None:
                select.clear()
            else:
                select.value = data.code
            self.query_one(f"#journal_tag_{row}", Input).value = data.tag
            self.query_one(f"#journal_out_{row}", Input).value = data.out
            self.origins[row] = data.origin
        self.update_times()

    async def load_for(self, day: date) -> None:
        """Show the page for ``day``.

        A saved page wins. Without one, the page is built from the
        day's punches, unless they overlap.
        """
        self.flush()
        self.day = day
        self.locked = False
        punches = pages.day_punches(day)
        warnings: list[str] = []
        try:
            page = pages.load_page(day)
        except ThymedError as exc:
            self.notify(str(exc), title="Journal", severity="error")
            page = None

        if page is None:
            result = pages.build_page(day, punches, self.names)
            warnings = result.warnings
            if result.page is None:
                self.locked = True
                page = pages.JournalPage(day)
                self.app.push_screen(
                    JournalConflicts(day, punches, result.overlaps, self.names)
                )
            else:
                page = result.page
        else:
            deleted = {
                row.code
                for row in page.rows
                if row.code is not None and row.code not in self.names
            }
            warnings = [
                f"Code {code} is no longer in the database." for code in sorted(deleted)
            ]

        await self.apply_page(page)
        self.snapshot = page.to_dict()
        self.query_one("#journal_submit", Button).disabled = self.locked
        self.refresh_rebuild(page, punches, announce=True)
        if warnings:
            self.notify("\n".join(warnings), title="Journal", severity="warning")

    def refresh_rebuild(
        self,
        page: pages.JournalPage,
        punches: list[pages.Punch],
        announce: bool = False,
    ) -> None:
        """Offer Rebuild if the day has punches this page doesn't show."""
        extra = [] if self.locked else pages.unaccounted(page, punches)
        self.query_one("#journal_rebuild", Button).display = bool(extra)
        if extra and announce:
            self.notify(
                f"{len(extra)} punch(es) on {page.day} aren't on this page. "
                "Rebuild to show them.",
                title="Journal",
                severity="warning",
            )

    def schedule_save(self) -> None:
        """Save the grid shortly, once typing pauses."""
        if self.day is None or self.locked:
            return
        self.pending = self.page_from_grid(self.day)
        if self.save_timer is not None:
            self.save_timer.stop()
        self.save_timer = self.set_timer(SAVE_DELAY, self.flush)

    def discard_pending(self) -> None:
        """Forget any save that hasn't happened yet."""
        if self.save_timer is not None:
            self.save_timer.stop()
            self.save_timer = None
        self.pending = None

    def flush(self) -> None:
        """Write the pending page now, if it changed."""
        page = self.pending
        self.discard_pending()
        if page is None:
            return
        data = page.to_dict()
        if data == self.snapshot:
            return
        try:
            pages.save_page(page)
        except (ThymedError, OSError) as exc:
            self.notify(f"Couldn't save: {exc}", title="Journal", severity="error")
            return
        self.snapshot = data

    # Times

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

    @staticmethod
    def span_hours(start_text: str, end_text: str) -> float | None:
        """Hours between In and Out, or ``None`` if either is blank or invalid."""
        try:
            start = parse_time(start_text)
            end = parse_time(end_text)
        except ValueError:
            return None
        if start is None or end is None:
            return None
        minutes = (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
        return minutes / 60 if minutes > 0 else None

    def code_totals(self) -> dict[str, float]:
        """Sum the valid hours of each Code; rows without a Code are skipped."""
        totals: dict[str, float] = {}
        start = self.query_one("#journal_in_0", Input).value
        for row in range(self.rows):
            end = self.query_one(f"#journal_out_{row}", Input).value
            code = self.query_one(f"#journal_code_{row}", Select).value
            hours = self.span_hours(start, end)
            if code is not Select.NULL and hours is not None:
                totals[str(code)] = totals.get(str(code), 0.0) + hours
            start = end
        return totals

    def update_total(self) -> None:
        """Refresh the grand total under the Duration column."""
        total = sum(self.code_totals().values())
        self.query_one("#journal_total", Static).update(f"{total:.2f} h")

    def update_times(self) -> None:
        """Chain each row's In from the Out above, and refresh the durations."""
        start = self.query_one("#journal_in_0", Input).value
        for row in range(self.rows):
            end = self.query_one(f"#journal_out_{row}", Input).value
            if row > 0:
                self.query_one(f"#journal_in_{row}", Static).update(
                    self.display_time(start)
                )
            self.query_one(f"#journal_dur_{row}", Static).update(
                self.display_duration(start, end)
            )
            start = end
        self.update_total()

    # Events

    async def on_input_changed(self, event: Input.Changed) -> None:
        """Keep times in sync, save edits, and follow the date."""
        input_id = event.input.id or ""
        if input_id == "journal_date":
            event.stop()
            # Only act on a whole date, not on each keystroke of one.
            if not FULL_DATE.fullmatch(event.value.strip()):
                return
            try:
                day = parse_date(event.value)
            except ValueError:
                return
            if day != self.day:
                await self.load_for(day)
        elif input_id == "journal_in_0" or input_id.startswith("journal_out_"):
            event.stop()
            self.update_times()
            self.schedule_save()
        elif input_id.startswith("journal_tag_"):
            event.stop()
            self.schedule_save()

    def on_select_changed(self, event: Select.Changed) -> None:
        """Look up the Name for the selected Code."""
        select_id = event.select.id or ""
        if not select_id.startswith("journal_code_"):
            return
        event.stop()
        row = select_id.rsplit("_", 1)[1]
        if event.value is Select.NULL:
            name = ""
        else:
            name = self.names.get(str(event.value), "(deleted)")
        self.query_one(f"#journal_name_{row}", Static).update(name)
        self.update_total()
        self.schedule_save()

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

    # Actions

    def collect_entries(self) -> list[tuple[str, datetime, datetime]]:
        """Read the grid and collect the closed rows to log.

        Returns:
            ``(code_id, start, end)`` for every row with a Code.

        Raises:
            ValueError: With a user-facing message if any row is invalid.

        # noqa: DAR402 ValueError
        """
        day = parse_date(self.query_one("#journal_date", Input).value)
        return [
            (entry.code, entry.start, entry.end)
            for entry in pages.page_entries(self.page_from_grid(day))
            if entry.end is not None
        ]

    def submit(self) -> None:
        """Sync the page into the database.

        New rows are added, edited rows replace the punch they came from,
        and unchanged rows are left alone. Nothing is ever deleted.
        """
        if self.locked:
            self.notify(
                "This day has overlapping punches. Fix them before journaling it.",
                title="Journal",
                severity="error",
            )
            return
        try:
            day = parse_date(self.query_one("#journal_date", Input).value)
            if day != self.day:
                raise ValueError(f"Enter the whole date; this page is for {self.day}.")
            page = self.page_from_grid(day)
            punches = pages.day_punches(day)
            plan = pages.plan_sync(page, punches)
        except ValueError as exc:
            self.notify(str(exc), title="Journal", severity="error")
            return
        if not (plan.adds or plan.replaces or plan.unchanged or plan.stale):
            self.notify(
                "Nothing to log. Pick a Code on at least one row.",
                title="Journal",
                severity="warning",
            )
            return

        if plan.changes:
            try:
                pages.apply_sync(plan, page, set(code_names()))
            except ThymedError as exc:
                self.notify(str(exc), title="Journal", severity="error")
                return
            self.origins = [row.origin for row in page.rows]
            self.schedule_save()
            self.flush()
        self.report_sync(day, plan)
        self.refresh_rebuild(page, pages.day_punches(day))

    def report_sync(self, day: date, plan: pages.SyncPlan) -> None:
        """Tell the user what Submit did."""
        if plan.stale:
            rows = ", ".join(str(entry.row + 1) for entry in plan.stale)
            self.notify(
                f"Row(s) {rows} changed in the database since this page was "
                "saved, so they were skipped. Rebuild to see the current punches.",
                title="Journal",
                severity="warning",
            )
        message = (
            f"{day}: added {len(plan.adds)}, updated {len(plan.replaces)}, "
            f"unchanged {len(plan.unchanged)}."
        )
        if plan.orphaned:
            message += (
                f"\n{len(plan.orphaned)} punch(es) that day aren't on this page "
                "and were left as they are."
            )
        self.notify(message, title="Journal")

    def clear_rows(self) -> None:
        """Reset every row and forget the saved page for this day.

        Punches already in the database are untouched.
        """
        self.discard_pending()
        for select in self.query(Select):
            select.clear()
        for field in self.query(Input):
            if field.id != "journal_date":
                field.value = ""
        self.origins = [None] * self.rows
        if self.day is None or self.locked:
            return
        blank = pages.JournalPage(self.day)
        try:
            pages.delete_page(self.day)
        except (ThymedError, OSError) as exc:
            self.notify(str(exc), title="Journal", severity="error")
        self.snapshot = blank.to_dict()
        self.refresh_rebuild(blank, pages.day_punches(self.day))

    async def rebuild(self) -> None:
        """Replace this page with one built from the database."""
        if self.day is None:  # pragma: no cover - always loaded once mounted
            return
        self.discard_pending()
        try:
            pages.delete_page(self.day)
        except (ThymedError, OSError) as exc:
            self.notify(str(exc), title="Journal", severity="error")
            return
        await self.load_for(self.day)

    def confirm_clear(self) -> None:
        """Clear, asking first if rows mirror database punches."""
        if not any(self.origins):
            self.clear_rows()
            return

        def done(ok: bool | None) -> None:
            if ok:
                self.clear_rows()

        self.app.push_screen(
            Confirm(
                "Clear this page? Punches already in the database stay there.",
                id="journal_confirm",
            ),
            done,
        )

    def confirm_rebuild(self) -> None:
        """Rebuild after the user agrees to lose this page."""

        def done(ok: bool | None) -> None:
            if ok:
                self.call_later(self.rebuild)

        self.app.push_screen(
            Confirm(
                "Replace this page with the punches in the database? "
                "Unsubmitted rows and tags on this page will be lost.",
                id="journal_confirm",
            ),
            done,
        )

    def show_summary(self) -> None:
        """Open the per-Code totals in a modal."""
        self.app.push_screen(JournalSummary(self.code_totals(), self.names))

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle the date and form buttons."""
        actions = {
            "journal_prev": lambda: self.shift_date(-1),
            "journal_next": lambda: self.shift_date(1),
            "journal_today": lambda: self.shift_date(None),
            "journal_submit": self.submit,
            "journal_clear": self.confirm_clear,
            "journal_rebuild": self.confirm_rebuild,
            "journal_summary": self.show_summary,
        }
        if event.button.id == "journal_add":
            event.stop()
            await self.add_row()
        elif event.button.id in actions:
            event.stop()
            actions[event.button.id]()


class Confirm(ModalScreen[bool]):
    """Ask a yes/no question."""

    BINDINGS = [("escape", "no", "Cancel")]

    def __init__(self, question: str, id: str | None = None) -> None:
        super().__init__(id=id)
        self.question = question

    @no_type_check
    def compose(self) -> ComposeResult:
        with Container(classes="journal-dialog"):
            yield Static(self.question, classes="journal-question")
            yield Horizontal(
                Button("Yes", variant="warning", id="confirm_yes", compact=True),
                Button("No", variant="primary", id="confirm_no", compact=True),
                classes="journal-dialog-buttons",
            )

    def action_no(self) -> None:
        """Answer no."""
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Answer the question."""
        event.stop()
        self.dismiss(event.button.id == "confirm_yes")


class JournalConflicts(ModalScreen[None]):
    """A read-only list of a day's punches that overlap each other."""

    BINDINGS = [("escape", "dismiss", "Close")]

    def __init__(
        self,
        day: date,
        punches: list[pages.Punch],
        overlaps: list[tuple[pages.Punch, pages.Punch]],
        names: dict[str, str],
    ) -> None:
        super().__init__()
        self.day = day
        self.punches = punches
        self.overlaps = overlaps
        self.names = names

    @no_type_check
    def compose(self) -> ComposeResult:
        with Container(classes="journal-dialog"):
            yield Title(f"Overlapping punches on {self.day}", classes="journal-title")
            yield Static(
                "The Journal shows a day as one timeline, so it can't show "
                "punches that overlap. Nothing has been changed. Fix them with "
                "the Entry Form or the punch file, then reopen this day.",
                classes="journal-question",
            )
            yield DataTable(
                id="journal_conflicts_table", cursor_type="none", zebra_stripes=True
            )
            yield Button(
                "Close", variant="primary", id="journal_conflicts_close", compact=True
            )

    def on_mount(self) -> None:
        """List every punch, flagging the ones that overlap."""
        table = self.query_one("#journal_conflicts_table", DataTable)
        table.add_columns("Code", "Name", "In", "Out", "")
        involved = {punch for pair in self.overlaps for punch in pair}
        for punch in self.punches:
            flag = punch in involved
            style = "bold red" if flag else ""
            table.add_row(
                punch.code,
                self.names.get(punch.code, "(deleted)"),
                Text(f"{punch.start:%H:%M:%S}", style=style),
                Text(f"{punch.end:%H:%M:%S}" if punch.end else "open", style=style),
                Text("overlap" if flag else "", style=style),
            )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Close the list."""
        if event.button.id == "journal_conflicts_close":
            event.stop()
            self.dismiss()


class JournalSummary(ModalScreen):
    """The Journal's hours for each Code, largest first."""

    BINDINGS = [("escape", "dismiss", "Close")]

    def __init__(self, totals: dict[str, float], names: dict[str, str]) -> None:
        super().__init__()
        self.totals = totals
        self.names = names

    @no_type_check
    def compose(self) -> ComposeResult:
        with Container(id="journal_summary_dialog"):
            yield Title("Journal Summary", id="journal_summary_title")
            yield DataTable(
                id="journal_summary_table", cursor_type="none", zebra_stripes=True
            )
            yield Button(
                "Close", variant="primary", id="journal_summary_close", compact=True
            )

    def on_mount(self) -> None:
        """Fill the table, ranked by hours."""
        table = self.query_one("#journal_summary_table", DataTable)
        table.add_columns("Code", "Name", "Hours", "Time", "Share")
        grand = sum(self.totals.values())
        ranked = sorted(self.totals.items(), key=lambda kv: (-kv[1], kv[0]))
        for code, hours in ranked:
            share = hours / grand if grand else 0.0
            table.add_row(
                code,
                self.names.get(code, ""),
                Text(f"{hours:.2f}", justify="right"),
                Text(format_duration(hours), justify="right"),
                Text(f"{share_bar(share)} {share:>4.0%}"),
            )
        if not ranked:
            table.add_row("", Text("No coded rows yet", style="italic"), "", "", "")
        table.add_row(
            "",
            Text("Total", style="bold"),
            Text(f"{grand:.2f}", style="bold", justify="right"),
            Text(format_duration(grand), style="bold", justify="right"),
            "",
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Close the summary."""
        if event.button.id == "journal_summary_close":
            event.stop()
            self.dismiss()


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
