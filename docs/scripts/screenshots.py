"""Regenerate the README / docs screenshots from synthetic data.

Run from the repository root::

    python docs/scripts/screenshots.py

Thymed reads its config from ``~/.thymed`` at import time, so this script
points ``HOME`` at a throwaway folder *before* importing it. Your real
Thymed data is never read or written.

Textual saves screenshots as SVG, but SVG viewers disagree on how to lay
out its text (desktop viewers using librsvg mangle it). So each SVG is
rendered to PNG with headless Firefox, and the PNGs are written to
``docs/_static/screenshots``. Firefox is required: either ``firefox`` on
the PATH or the ``org.mozilla.firefox`` Flatpak.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path


OUT = Path(__file__).resolve().parents[1] / "_static" / "screenshots"
SIZE = (140, 40)
MENU_HEIGHT = 50
SETTLE = 1.0  # seconds to let fades finish before each shot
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


async def shoot(svg_dir: Path) -> None:
    """Drive the TUI and save a screenshot of each applet."""
    from textual.widgets import Input, SelectionList

    from thymed.tui import Journal, ThymedApp

    app = ThymedApp()

    async with app.run_test(size=SIZE) as pilot:

        async def settle() -> None:
            # Every widget fades colors over 500ms and the menu slides in,
            # so wait for those to finish or the shot catches a mid-fade.
            await pilot.wait_for_scheduled_animations()
            await pilot.pause(SETTLE)

        async def save(name: str) -> None:
            await settle()
            path = svg_dir / f"{name}.svg"
            app.save_screenshot(filename=path.name, path=str(svg_dir))
            polish_svg(path)

        # The menu needs a taller terminal to show every button.
        await pilot.resize_terminal(SIZE[0], MENU_HEIGHT)
        await pilot.press("m")
        await save("menu")
        await pilot.press("m")
        await pilot.resize_terminal(*SIZE)
        await settle()

        await pilot.press("f1")
        await settle()
        app.query_one("#chargecode", Input).value = DEFAULT
        await save("punch")

        await pilot.press("f2")
        await save("chargecodes")

        await pilot.press("f3")
        await save("journal")
        # Open Summary directly: a click would leave the button hovered.
        app.query_one(Journal).show_summary()
        await save("journal-summary")
        await pilot.press("escape")

        await pilot.press("f4")
        await settle()
        codes = app.query_one("#report_codes", SelectionList)
        for id in ("1010", "3300", "4120", "5005"):
            codes.select(id)
        await save("reporting")

        await pilot.press("f12")
        await settle()
        # Show tidy home-relative paths instead of the temp folder.
        for field, name in (
            ("#setting_data", "thymed_punches.dat"),
            ("#setting_charges", "thymed_codes.json"),
            ("#setting_journal", "thymed_journal.json"),
        ):
            app.query_one(field, Input).value = f"~/.thymed/{name}"
        await save("settings")


# Rich's SVG geometry (see rich.console.Console.export_svg): text sits on
# a baseline CHAR_HEIGHT below the top of its row, which is LINE_HEIGHT tall.
CHAR_HEIGHT = 20
LINE_HEIGHT = CHAR_HEIGHT * 1.22
# Block elements as (left, right, top, bottom) fractions of their cell.
BLOCKS = {
    "█": (0, 1, 0, 1),
    "▌": (0, 1 / 2, 0, 1),
    "▐": (1 / 2, 1, 0, 1),
    "▊": (0, 3 / 4, 0, 1),
    "▎": (0, 1 / 4, 0, 1),
    "▏": (0, 1 / 8, 0, 1),
    "▕": (7 / 8, 1, 0, 1),
    "▀": (0, 1, 0, 1 / 2),
    "▄": (0, 1, 1 / 2, 1),
    "▅": (0, 1, 3 / 8, 1),
    "▔": (0, 1, 0, 1 / 8),
    "▁": (0, 1, 7 / 8, 1),
}
TEXT = re.compile(
    r'<text class="(?P<cls>[^"]+)" x="(?P<x>[\d.]+)" y="(?P<y>[\d.]+)" '
    r'textLength="(?P<w>[\d.]+)"(?P<rest>[^>]*)>(?P<body>[^<]*)</text>'
)
# One terminal cell of text: an escaped entity or a single character.
CELL = re.compile(r"&#?\w+;|.")


def polish_svg(path: Path) -> None:
    """Draw block characters as solid rectangles.

    Browsers render the full-block glyph slightly narrower than its cell,
    which leaves hairline seams through bar charts. Rectangles don't.
    """
    svg = path.read_text()
    fills = dict(re.findall(r"\.([\w-]+) \{ fill: (#[0-9a-fA-F]+)", svg))

    def to_rects(m: re.Match[str]) -> str:
        fill = fills.get(m["cls"])
        cells = CELL.findall(m["body"])
        if fill is None or not any(c in BLOCKS for c in cells):
            return m[0]
        cell = float(m["w"]) / len(cells)
        top = float(m["y"]) - CHAR_HEIGHT + 1.5
        # Merge touching blocks of the same height into one span each, so
        # no seams are left between neighbouring rectangles either.
        spans: list[list[float]] = []
        for i, char in enumerate(cells):
            if char not in BLOCKS:
                continue
            left, right, y0, y1 = BLOCKS[char]
            if spans and spans[-1][1] == i + left and spans[-1][2:] == [y0, y1]:
                spans[-1][1] = i + right
            else:
                spans.append([i + left, i + right, y0, y1])
        x0 = float(m["x"])
        rects = "".join(
            f'<rect fill="{fill}" x="{x0 + cell * left:.2f}" '
            f'y="{top + LINE_HEIGHT * y0:.2f}" width="{cell * (right - left):.2f}" '
            # Full-height blocks overlap the next row slightly, like Rich's
            # own background cells, so rows join without a gap.
            f'height="{LINE_HEIGHT * (y1 - y0) + (0.25 if y1 == 1 else 0):.2f}" '
            'shape-rendering="crispEdges"/>'
            for left, right, y0, y1 in spans
        )
        rest = "".join("&#160;" if c in BLOCKS else c for c in cells)
        if not rest.replace("&#160;", ""):
            return rects
        return (
            f'{rects}<text class="{m["cls"]}" x="{m["x"]}" y="{m["y"]}" '
            f'textLength="{m["w"]}"{m["rest"]}>{rest}</text>'
        )

    svg = TEXT.sub(to_rects, svg)
    # Match the repo's trailing-whitespace pre-commit hook.
    path.write_text("\n".join(line.rstrip() for line in svg.splitlines()) + "\n")


def shoot_cli(svg_dir: Path) -> None:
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
    console.save_svg(str(svg_dir / "cli.svg"), title="thymed")
    polish_svg(svg_dir / "cli.svg")


def firefox(*paths: Path) -> list[str]:
    """The command to run headless Firefox, with access to ``paths``."""
    if shutil.which("firefox"):
        return ["firefox"]
    flatpak = shutil.which("flatpak")
    app = "org.mozilla.firefox"
    if (
        flatpak
        and subprocess.run([flatpak, "info", app], capture_output=True).returncode == 0
    ):
        grants = [f"--filesystem={path}" for path in paths]
        return [flatpak, "run", *grants, app]
    raise SystemExit("Firefox is needed to render the screenshots to PNG.")


def render_pngs(svg_dir: Path, profile: Path) -> None:
    """Render every SVG in ``svg_dir`` to a PNG of the same size in OUT."""
    OUT.mkdir(parents=True, exist_ok=True)
    profile.mkdir(exist_ok=True)
    command = firefox(svg_dir, OUT, profile)
    for svg in sorted(svg_dir.glob("*.svg")):
        box = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg.read_text())
        assert box, f"No viewBox in {svg}"
        width, height = (round(float(n)) for n in box.groups())
        png = OUT / f"{svg.stem}.png"
        png.unlink(missing_ok=True)
        subprocess.run(
            [
                *command,
                "--headless",
                "--no-remote",
                "--profile",
                str(profile),
                "--screenshot",
                str(png),
                f"--window-size={width},{height}",
                svg.as_uri(),
            ],
            capture_output=True,
            timeout=120,
        )
        if not png.exists():
            raise SystemExit(f"Firefox didn't write {png.name}.")
        print(f"  wrote {png.name} ({width}x{height})")


def main() -> None:
    """Build the fake home, then take every screenshot."""
    home = make_home()
    os.environ["HOME"] = str(home)
    os.chdir(home)
    if "thymed" in sys.modules:
        raise SystemExit("Run this as a script so thymed loads the fake HOME.")
    print(f"Synthetic data in {home}")
    svg_dir = home / "svg"
    svg_dir.mkdir()
    try:
        asyncio.run(shoot(svg_dir))
        shoot_cli(svg_dir)
        render_pngs(svg_dir, home / "firefox-profile")
    finally:
        os.chdir(OUT.parent)
        shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    main()
