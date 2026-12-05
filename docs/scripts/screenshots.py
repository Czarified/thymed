"""Regenerate the README / docs screenshots from synthetic data.

Run from the repository root::

    python docs/scripts/screenshots.py

Thymed reads its config from ``~/.thymed`` at import time, so this script
points ``HOME`` at a throwaway folder *before* importing it. Your real
Thymed data is never read or written. Screenshots are written as SVG to
``docs/_static/screenshots``.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import shutil
import sys
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path


OUT = Path(__file__).resolve().parents[1] / "_static" / "screenshots"
SIZE = (140, 40)
THEME = "tokyo-night"

CODES = {
    "1010": ("Design Review", "Peer review of drawings and models"),
    "2040": ("Stress Analysis", "Structural sizing and margin checks"),
    "3300": ("Customer Support", "Answering tickets and site calls"),
    "4120": ("Internal Tooling", "Scripts, automation, and Thymed itself"),
    "5005": ("Training", "Courses, conferences, and reading"),
}
DEFAULT = "2040"


def make_home() -> Path:
    """Build a fake HOME with a believable Thymed database."""
    home = Path(tempfile.mkdtemp(prefix="thymed-shots-"))
    folder = home / ".thymed"
    folder.mkdir()
    punches = folder / "thymed_punches.dat"
    charges = folder / "thymed_codes.json"
    journal = folder / "thymed_journal.json"

    charges.write_text(
        json.dumps(
            {
                id: {
                    "name": name,
                    "description": desc,
                    "id": int(id),
                    "__type__": "ChargeCode",
                }
                for id, (name, desc) in CODES.items()
            },
            indent=2,
        )
    )

    # Six weeks of weekdays, ending yesterday. Each day is a chain of
    # blocks across a few codes with a lunch break in the middle.
    rng = random.Random(7)
    weights = {"1010": 2, "2040": 5, "3300": 2, "4120": 3, "5005": 1}
    times: dict[str, list[list[str]]] = {id: [] for id in CODES}
    today = date.today()
    for back in range(42, 0, -1):
        day = today - timedelta(days=back)
        if day.weekday() >= 5:
            continue
        clock = datetime.combine(day, time(7, 0)) + timedelta(
            minutes=rng.choice([0, 10, 15, 25, 30])
        )
        end_of_day = clock + timedelta(hours=rng.uniform(8.0, 9.5))
        lunch_done = False
        while clock < end_of_day:
            code = rng.choices(list(weights), list(weights.values()))[0]
            span = timedelta(minutes=rng.choice([45, 60, 90, 120, 150, 180]))
            stop = min(clock + span, end_of_day)
            times[code].append([clock.isoformat(), stop.isoformat()])
            clock = stop
            if not lunch_done and clock.hour >= 11:
                clock += timedelta(minutes=30)
                lunch_done = True
    punches.write_text(json.dumps(times, indent=2))

    # A saved Journal page for today, with tags and a lunch break.
    rows = [
        ("2040", "wing-rib", "0915"),
        ("1010", "CDR prep", "1030"),
        ("3300", "ticket 812", "1130"),
        (None, "", "1200"),
        ("2040", "wing-rib", "1445"),
        ("4120", "report gen", "1600"),
        ("5005", "FEA course", "1645"),
    ]
    journal.write_text(
        json.dumps(
            {
                today.isoformat(): {
                    "version": 1,
                    "start": "0730",
                    "rows": [
                        {"code": c, "tag": t, "out": o, "origin": None}
                        for c, t, o in rows
                    ],
                }
            },
            indent=2,
        )
    )

    (folder / "config.toml").write_text(
        f"""title = "Thymed Config"

[database]
data = "{punches.as_posix()}"
charges = "{charges.as_posix()}"
journal = "{journal.as_posix()}"
default = {DEFAULT}

[tui]
theme = "{THEME}"

[reporting]
period = "Month"
chart = "stacked"
export_dir = "~/Documents/timesheets"
"""
    )
    return home


async def shoot() -> None:
    """Drive the TUI and save a screenshot of each applet."""
    from textual.widgets import Input, SelectionList

    from thymed.tui import ThymedApp

    OUT.mkdir(parents=True, exist_ok=True)
    app = ThymedApp()

    async with app.run_test(size=SIZE) as pilot:

        async def save(name: str) -> None:
            await pilot.pause(0.5)
            app.save_screenshot(filename=f"{name}.svg", path=str(OUT))
            print(f"  wrote {name}.svg")

        await pilot.press("m")
        await save("menu")
        await pilot.press("m")

        await pilot.press("f1")
        await pilot.pause()
        app.query_one("#chargecode", Input).value = DEFAULT
        await save("punch")

        await pilot.press("f2")
        await save("chargecodes")

        await pilot.press("f3")
        await save("journal")
        await pilot.click("#journal_summary")
        await save("journal-summary")
        await pilot.press("escape")

        await pilot.press("f4")
        await pilot.pause()
        codes = app.query_one("#report_codes", SelectionList)
        for id in ("1010", "3300", "4120", "5005"):
            codes.select(id)
        await save("reporting")

        await pilot.press("f12")
        await pilot.pause()
        # Show tidy home-relative paths instead of the temp folder.
        for field, name in (
            ("#setting_data", "thymed_punches.dat"),
            ("#setting_charges", "thymed_codes.json"),
            ("#setting_journal", "thymed_journal.json"),
        ):
            app.query_one(field, Input).value = f"~/.thymed/{name}"
        await save("settings")


def shoot_cli() -> None:
    """Record a short CLI session (punch, then list) as an SVG."""
    from click.testing import CliRunner
    from rich.console import Console

    import thymed.__main__ as cli

    console = Console(record=True, width=90, force_terminal=True)
    original = cli.Console
    cli.Console = lambda *a, **k: console  # type: ignore[assignment]
    try:
        for args in (["punch", DEFAULT], ["list"]):
            console.print(f"[bold]$[/] thymed {' '.join(args)}")
            CliRunner().invoke(cli.main, args)
            console.print()
    finally:
        cli.Console = original
    console.save_svg(str(OUT / "cli.svg"), title="thymed")
    print("  wrote cli.svg")


def main() -> None:
    """Build the fake home, then take every screenshot."""
    home = make_home()
    os.environ["HOME"] = str(home)
    os.chdir(home)
    if "thymed" in sys.modules:
        raise SystemExit("Run this as a script so thymed loads the fake HOME.")
    print(f"Synthetic data in {home}")
    try:
        asyncio.run(shoot())
        shoot_cli()
    finally:
        os.chdir(OUT)
        shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    main()
