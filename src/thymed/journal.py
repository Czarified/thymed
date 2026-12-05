"""Journal pages.

A Journal page is one day of the Journal applet: the time the day
started, then a chain of rows where each row runs from the Out of the
row above to its own Out. Pages are saved to their own JSON file (keyed
by ISO date), separate from the punch database, so the database format
never changes and other tools keep working alongside the Journal.

This module has no Textual code, so all of the logic for saving,
loading, rebuilding a page from the database, and syncing a page back
into the database can be tested directly.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import thymed
from thymed import ThymedError


JOURNAL_VERSION = 1
DATE_FORMATS = ("%Y-%m-%d", "%Y%m%d")
TIME_FORMATS = ("%H%M", "%H:%M")

# (code id, ISO clock-in, ISO clock-out or None while still punched in)
Origin = tuple[str, str, str | None]


# Parsing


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


def round_minute(moment: datetime) -> datetime:
    """Round to the nearest minute; the Journal has minute resolution."""
    return (moment + timedelta(seconds=30)).replace(second=0, microsecond=0)


def hhmm(moment: datetime | time) -> str:
    """Format a time the way the Journal shows it."""
    return f"{moment:%H:%M}"


# Data types


class Punch(NamedTuple):
    """One entry from the punch database."""

    code: str
    start: datetime
    end: datetime | None

    @property
    def origin(self) -> Origin:
        """The exact stored form of this punch, used to find it again."""
        end = self.end.isoformat() if self.end else None
        return (self.code, self.start.isoformat(), end)

    @classmethod
    def from_origin(cls, origin: Origin) -> Punch:
        """Rebuild a punch from its stored form."""
        code, start, end = origin
        return cls(
            code,
            datetime.fromisoformat(start),
            datetime.fromisoformat(end) if end else None,
        )

    def label(self) -> str:
        """A short description for messages."""
        end = hhmm(self.end) if self.end else "open"
        return f"{self.code} {self.start:%H:%M:%S}-{end}"


@dataclass
class JournalRow:
    """One row of a page. A row without a Code is a break."""

    code: str | None = None
    tag: str = ""
    out: str = ""
    origin: Origin | None = None

    def is_blank(self) -> bool:
        """True if nothing has been entered on this row."""
        return (
            self.code is None
            and not self.tag.strip()
            and not self.out.strip()
            and self.origin is None
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize for the Journal file."""
        return {
            "code": self.code,
            "tag": self.tag,
            "out": self.out,
            "origin": list(self.origin) if self.origin else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> JournalRow:
        """Read a row back from the Journal file."""
        origin = data.get("origin")
        code = data.get("code")
        return cls(
            code=None if code is None else str(code),
            tag=str(data.get("tag") or ""),
            out=str(data.get("out") or ""),
            origin=(str(origin[0]), str(origin[1]), origin[2]) if origin else None,
        )


@dataclass
class JournalPage:
    """One day of the Journal."""

    day: date
    start: str = ""
    rows: list[JournalRow] = field(default_factory=list)

    def is_blank(self) -> bool:
        """True if the page holds nothing worth saving."""
        return not self.start.strip() and all(row.is_blank() for row in self.rows)

    def to_dict(self) -> dict[str, Any]:
        """Serialize for the Journal file, dropping trailing blank rows."""
        rows = list(self.rows)
        while rows and rows[-1].is_blank():
            rows.pop()
        return {
            "version": JOURNAL_VERSION,
            "start": self.start,
            "rows": [row.to_dict() for row in rows],
        }

    @classmethod
    def from_dict(cls, day: date, data: dict[str, Any]) -> JournalPage:
        """Read a page back from the Journal file.

        Args:
            day: The day the page is for.
            data: The page as stored.

        Returns:
            The page.

        Raises:
            ThymedError: If the page was written by a newer Thymed.
        """
        version = data.get("version", JOURNAL_VERSION)
        if version != JOURNAL_VERSION:
            raise ThymedError(
                f"Journal page for {day} has version {version}; "
                f"this Thymed reads version {JOURNAL_VERSION}."
            )
        return cls(
            day=day,
            start=str(data.get("start") or ""),
            rows=[JournalRow.from_dict(row) for row in data.get("rows", [])],
        )


class Entry(NamedTuple):
    """A coded row turned into concrete times."""

    row: int
    code: str
    start: datetime
    end: datetime | None


@dataclass
class BuildResult:
    """The outcome of building a page from the database."""

    page: JournalPage | None
    warnings: list[str] = field(default_factory=list)
    overlaps: list[tuple[Punch, Punch]] = field(default_factory=list)


@dataclass
class SyncPlan:
    """What Submit will do to the database."""

    adds: list[Entry] = field(default_factory=list)
    replaces: list[tuple[Origin, Entry]] = field(default_factory=list)
    unchanged: list[Entry] = field(default_factory=list)
    stale: list[Entry] = field(default_factory=list)
    orphaned: list[Punch] = field(default_factory=list)

    @property
    def changes(self) -> int:
        """How many punches will be written."""
        return len(self.adds) + len(self.replaces)


# Journal file


def journal_path() -> Path:
    """The Journal file currently configured."""
    return thymed._JOURNAL


def read_journal(path: Path | None = None) -> dict[str, Any]:
    """Read every saved page.

    A missing or blank file is an empty Journal.

    Args:
        path: The Journal file. Defaults to the configured one.

    Returns:
        Every saved page, keyed by ISO date.

    Raises:
        ThymedError: If the file isn't a Thymed Journal file.
    """
    path = journal_path() if path is None else path
    if not path.exists():
        return {}
    text = path.read_text().strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ThymedError(f"{path} does not contain valid JSON.") from exc
    if not isinstance(data, dict):
        raise ThymedError(f"{path} is not a Thymed Journal file.")
    return data


def write_journal(data: dict[str, Any], path: Path | None = None) -> None:
    """Write every page atomically, so a crash never leaves half a file."""
    path = journal_path() if path is None else path
    if not data and not path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True))
    os.replace(tmp, path)


def load_page(day: date, path: Path | None = None) -> JournalPage | None:
    """The saved page for ``day``, or ``None`` if there isn't one."""
    data = read_journal(path).get(day.isoformat())
    if not isinstance(data, dict):
        return None
    return JournalPage.from_dict(day, data)


def save_page(page: JournalPage, path: Path | None = None) -> None:
    """Save a page. Saving a blank page removes it."""
    data = read_journal(path)
    key = page.day.isoformat()
    if page.is_blank():
        if key not in data:
            return
        del data[key]
    else:
        data[key] = page.to_dict()
    write_journal(data, path)


def delete_page(day: date, path: Path | None = None) -> None:
    """Forget the saved page for ``day``."""
    save_page(JournalPage(day), path)


# Reading the database


def day_punches(day: date, data: Path | None = None) -> list[Punch]:
    """Every punch that clocked in on ``day``, earliest first.

    Entries that can't be parsed are skipped; a blank or missing data
    file has no punches.
    """
    data = thymed._DATA if data is None else data
    try:
        text = Path(data).read_text().strip()
        stored = json.loads(text) if text else {}
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(stored, dict):
        return []

    punches = []
    for code, entries in stored.items():
        for entry in entries if isinstance(entries, list) else []:
            try:
                start = datetime.fromisoformat(entry[0])
                end = datetime.fromisoformat(entry[1]) if len(entry) > 1 else None
            except (TypeError, ValueError, IndexError):
                continue
            if start.date() == day:
                punches.append(Punch(str(code), start, end))
    return sorted(punches, key=lambda p: (p.start, p.code))


def fits_page(punch: Punch, day: date) -> bool:
    """True if the Journal can show this punch as a row on ``day``.

    A row needs its In and Out on the same day, at least a minute apart
    once rounded. An open punch (no Out yet) is fine.
    """
    start = round_minute(punch.start)
    if start.date() != day:
        return False
    if punch.end is None:
        return True
    end = round_minute(punch.end)
    return end.date() == day and end > start


def find_overlaps(punches: list[Punch]) -> list[tuple[Punch, Punch]]:
    """Pairs of punches whose times overlap, compared to the minute.

    A punch that is still open runs forever, so anything after it
    overlaps it.
    """
    overlaps = []
    latest: Punch | None = None
    latest_end: datetime | None = None
    for punch in sorted(punches, key=lambda p: (p.start, p.code)):
        start = round_minute(punch.start)
        if latest is not None and (latest_end is None or start < latest_end):
            overlaps.append((latest, punch))
        end = None if punch.end is None else round_minute(punch.end)
        if latest is None or (
            latest_end is not None and (end is None or end > latest_end)
        ):
            latest, latest_end = punch, end
    return overlaps


def build_page(
    day: date, punches: list[Punch], names: dict[str, str] | None = None
) -> BuildResult:
    """Build a chained page from the day's punches.

    Gaps between punches become break rows. Overlapping punches can't
    be shown as one chain, so no page is built for them.

    Args:
        day: The day of the page.
        punches: The day's punches, as from :func:`day_punches`.
        names: Known ChargeCode names, to warn about deleted codes.

    Returns:
        The page (or ``None``), with warnings and any overlaps.
    """
    result = BuildResult(page=None)
    result.overlaps = find_overlaps(punches)
    if result.overlaps:
        return result

    shown = []
    for punch in sorted(punches, key=lambda p: (p.start, p.code)):
        if fits_page(punch, day):
            shown.append(punch)
        elif punch.end is not None and round_minute(punch.end).date() != day:
            result.warnings.append(
                f"Punch {punch.label()} runs past midnight and isn't shown."
            )
        else:
            result.warnings.append(
                f"Punch {punch.label()} is under a minute long and isn't shown."
            )
        if names is not None and punch.code not in names:
            result.warnings.append(f"Code {punch.code} is no longer in the database.")

    page = JournalPage(day)
    result.page = page
    if not shown:
        return result

    previous = round_minute(shown[0].start)
    page.start = hhmm(previous)
    for punch in shown:
        start = round_minute(punch.start)
        if start > previous:
            page.rows.append(JournalRow(out=hhmm(start)))
        end = None if punch.end is None else round_minute(punch.end)
        page.rows.append(
            JournalRow(
                code=punch.code,
                out="" if end is None else hhmm(end),
                origin=punch.origin,
            )
        )
        if end is not None:
            previous = end
    # Don't warn twice about the same deleted code.
    result.warnings = list(dict.fromkeys(result.warnings))
    return result


def unaccounted(page: JournalPage, punches: list[Punch]) -> list[Punch]:
    """Punches the page could show but doesn't refer to.

    These are usually punched from the CLI or another applet after the
    page was saved.
    """
    origins = {row.origin for row in page.rows if row.origin}
    return [
        punch
        for punch in punches
        if fits_page(punch, page.day) and punch.origin not in origins
    ]


# Writing the database


def page_entries(page: JournalPage) -> list[Entry]:
    """Turn every coded row into concrete times.

    The next row always starts where the one above ends. A row may only
    be missing its Out if it mirrors a punch that is still open.

    Args:
        page: The page to read.

    Returns:
        One entry per coded row, in order.

    Raises:
        ValueError: With a user-facing message if any row is invalid.
    """
    try:
        start = parse_time(page.start)
    except ValueError as exc:
        raise ValueError(f"Row 1 In: {exc}") from exc

    entries = []
    for index, row in enumerate(page.rows):
        try:
            end = parse_time(row.out)
        except ValueError as exc:
            raise ValueError(f"Row {index + 1} Out: {exc}") from exc
        if row.code is not None:
            entries.append(_row_entry(page.day, index, row, start, end))
        start = end
    return entries


def _row_entry(
    day: date, index: int, row: JournalRow, start: time | None, end: time | None
) -> Entry:
    """Check one coded row and turn it into an entry.

    Args:
        day: The day of the page.
        index: The row's position, from 0.
        row: The row, which has a Code.
        start: Its In time, from the row above.
        end: Its Out time.

    Returns:
        The entry for the row.

    Raises:
        ValueError: With a user-facing message if the row is invalid.
    """
    label = f"Row {index + 1}"
    assert row.code is not None  # noqa: S101 - only called for coded rows
    if start is None:
        raise ValueError(f"{label} has a Code but no In time.")
    begin = datetime.combine(day, start)
    if end is None:
        if not _still_open(row, begin):
            raise ValueError(f"{label} has a Code but no Out time.")
        return Entry(index, row.code, begin, None)
    if end <= start:
        raise ValueError(f"{label}: Out must be after In.")
    return Entry(index, row.code, begin, datetime.combine(day, end))


def _still_open(row: JournalRow, start: datetime) -> bool:
    """True if the row is an untouched copy of a punch that is still open."""
    if row.origin is None or row.origin[2] is not None:
        return False
    origin = Punch.from_origin(row.origin)
    return origin.code == row.code and round_minute(origin.start) == start


def _matches(origin: Origin, entry: Entry) -> bool:
    """True if the row still says what the punch says, to the minute."""
    punch = Punch.from_origin(origin)
    if punch.code != entry.code or round_minute(punch.start) != entry.start:
        return False
    if punch.end is None or entry.end is None:
        return punch.end is None and entry.end is None
    return round_minute(punch.end) == entry.end


def plan_sync(page: JournalPage, punches: list[Punch]) -> SyncPlan:
    """Work out what Submit should write.

    - Rows without an origin are new punches.
    - Rows whose origin still matches are left alone, so submitting
      twice writes nothing the second time.
    - Rows that were edited replace the punch they came from.
    - Rows whose punch has since changed or vanished in the database are
      stale and are skipped, so another tool's change isn't overwritten.
    - Punches on this day that no row refers to are orphaned. They are
      reported, never deleted.

    Args:
        page: The page to submit.
        punches: The day's punches, as from :func:`day_punches`.

    Returns:
        What to add, replace and leave alone.

    Raises:
        ValueError: If any row is invalid.

    # noqa: DAR402 ValueError
    """
    entries = page_entries(page)
    in_db = {punch.origin for punch in punches}
    plan = SyncPlan()
    for entry in entries:
        origin = page.rows[entry.row].origin
        if origin is None:
            plan.adds.append(entry)
        elif origin not in in_db:
            plan.stale.append(entry)
        elif _matches(origin, entry):
            plan.unchanged.append(entry)
        else:
            plan.replaces.append((origin, entry))

    kept = {page.rows[entry.row].origin for entry in plan.unchanged}
    kept |= {origin for origin, _ in plan.replaces}
    plan.orphaned = [
        punch
        for punch in punches
        if fits_page(punch, page.day) and punch.origin not in kept
    ]
    return plan


def _stored(times: tuple[datetime, ...]) -> tuple[str, ...]:
    return tuple(moment.isoformat() for moment in times)


def _insert(code: thymed.ChargeCode, times: tuple[datetime, datetime]) -> None:
    """Add a closed punch, keeping an open punch last."""
    if code.is_active:
        code.times[-1:-1] = [times]
    else:
        code.times.append(times)


def apply_sync(plan: SyncPlan, page: JournalPage, known: set[str]) -> None:
    """Write a :class:`SyncPlan` to the database.

    Each affected ChargeCode is read and written once. The rows that
    were written are pointed at their new punches, so the page knows
    they're in the database.

    Args:
        plan: From :func:`plan_sync`.
        page: The page the plan was made from; its origins are updated.
        known: The ChargeCode ids in the database.

    Raises:
        ThymedError: If a row uses a ChargeCode that no longer exists.
            Nothing is written in that case.
    """
    targets = [entry.code for entry in plan.adds]
    for origin, entry in plan.replaces:
        targets += [origin[0], entry.code]
    missing = sorted({code for code in targets if code not in known}, key=str)
    if missing:
        raise ThymedError(
            f"ChargeCode(s) no longer in the database: {', '.join(missing)}"
        )

    codes: dict[str, thymed.ChargeCode] = {}

    def code_for(code_id: str) -> thymed.ChargeCode:
        if code_id not in codes:
            codes[code_id] = thymed.get_code(int(code_id))
        return codes[code_id]

    for origin, _entry in plan.replaces:
        old = Punch.from_origin(origin)
        stored = old.origin[1:] if old.end else old.origin[1:2]
        code = code_for(old.code)
        for index, times in enumerate(code.times):
            if _stored(times) == stored:
                del code.times[index]
                break

    written = list(plan.adds) + [entry for _, entry in plan.replaces]
    for entry in written:
        assert entry.end is not None  # noqa: S101 - page_entries guarantees it
        _insert(code_for(entry.code), (entry.start, entry.end))
        page.rows[entry.row].origin = Punch(entry.code, entry.start, entry.end).origin

    for code in codes.values():
        code.write_json()
