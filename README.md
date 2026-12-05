# Thymed

**Local-first time tracking for the terminal: a polished TUI and a fast CLI.**

[![PyPI](https://img.shields.io/pypi/v/thymed.svg)][pypi status]
[![Python Version](https://img.shields.io/pypi/pyversions/thymed)][pypi status]
[![License](https://img.shields.io/pypi/l/thymed)][license]
[![Read the documentation at https://thymed.readthedocs.io/](https://img.shields.io/readthedocs/thymed/latest.svg?label=Read%20the%20Docs)][read the docs]
[![Tests](https://github.com/czarified/thymed/workflows/Tests/badge.svg)][tests]
[![Codecov](https://codecov.io/gh/czarified/thymed/branch/master/graph/badge.svg)][codecov]

[pypi status]: https://pypi.org/project/thymed/
[read the docs]: https://thymed.readthedocs.io/
[tests]: https://github.com/czarified/thymed/actions?workflow=Tests
[codecov]: https://app.codecov.io/gh/czarified/thymed

![Thymed Reporting: stacked hours per ChargeCode over the last month, with a totals table](https://raw.githubusercontent.com/czarified/thymed/master/docs/_static/screenshots/reporting.svg)

<table>
  <tr>
    <td width="50%"><img alt="Journal: log a whole day across ChargeCodes" src="https://raw.githubusercontent.com/czarified/thymed/master/docs/_static/screenshots/journal.svg"></td>
    <td width="50%"><img alt="Journal Summary: hours per ChargeCode for the day" src="https://raw.githubusercontent.com/czarified/thymed/master/docs/_static/screenshots/journal-summary.svg"></td>
  </tr>
  <tr>
    <td align="center"><b>Journal</b>: log a whole day, row by row</td>
    <td align="center"><b>Summary</b>: where the day went</td>
  </tr>
</table>

Thymed tracks the hours you spend on each _ChargeCode_ (a project, task, or
billing code). Punch in and out from the command line, or open the full-screen
TUI to log whole days, chart where your time went, and export timesheets. Your
data stays on your machine in plain files.

## Quick start

With [uv] you don't need to install anything. Run the latest Thymed straight
from PyPI:

```console
$ uvx thymed tui
```

To keep it installed as a tool:

```console
$ uv tool install thymed     # or: pipx install thymed
$ thymed tui
```

Plain [pip] works too: `pip install thymed`. Thymed needs Python 3.12 or newer.

## Features

### The TUI

`thymed tui` opens a [Textual] app. Press `m` for the menu, or jump straight to
an applet with its key:

| Key   | Applet                 | What it does                                                                                                                                                                                                                                                                                                                                                |
| ----- | ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `F1`  | **Punch Screen**       | Type a ChargeCode id and punch in or out, with a big live clock.                                                                                                                                                                                                                                                                                            |
| `F2`  | **ChargeCode Manager** | List, add, and remove ChargeCodes.                                                                                                                                                                                                                                                                                                                          |
| `F3`  | **Journal**            | Log a whole day across codes: give each row a Code, a tag, and an Out time. Each row starts where the one above ended, and a row with no Code is a break. Pages autosave by date. A day without a saved page is built from its punches. **Submit** syncs to the punch database without duplicating or deleting anything. **Summary** ranks the day's codes. |
| `F4`  | **Reporting**          | Plot up to 8 codes at once as line, cumulative, stacked-bar, or clustered-bar charts over a week, two weeks, a month, a quarter, or a year. The totals table shows hours, days, average per day, and share. **Export** writes Excel and CSV.                                                                                                                |
| `F12` | **Settings**           | Data file locations, the default ChargeCode, the export folder, and the theme. Changes are saved immediately.                                                                                                                                                                                                                                               |

Thymed remembers your theme and your last report settings between sessions.

<table>
  <tr>
    <td width="50%"><img alt="ChargeCode Manager" src="https://raw.githubusercontent.com/czarified/thymed/master/docs/_static/screenshots/chargecodes.svg"></td>
    <td width="50%"><img alt="Settings" src="https://raw.githubusercontent.com/czarified/thymed/master/docs/_static/screenshots/settings.svg"></td>
  </tr>
</table>

### The CLI is still here

You don't have to open the TUI for quick jobs. Every CLI command still works,
and it shares the same data:

```console
$ thymed punch          # punch your default ChargeCode in/out
$ thymed punch 2040     # punch a specific code
$ thymed list           # table of codes and whether you're on the clock
$ thymed create         # interactively add a new ChargeCode
$ thymed tui            # launch the TUI
```

All of these work with `uvx`, e.g. `uvx thymed punch`.

![thymed punch and thymed list in a terminal](https://raw.githubusercontent.com/czarified/thymed/master/docs/_static/screenshots/cli.svg)

See the [Command-line Reference] for every option.

### Your data, your machine

No accounts, no sync service, no telemetry. Everything lives in `~/.thymed/`:

| File                  | Holds                                                   |
| --------------------- | ------------------------------------------------------- |
| `config.toml`         | File locations, default code, theme, report preferences |
| `thymed_codes.json`   | Your ChargeCodes                                        |
| `thymed_punches.dat`  | Every punch, as JSON start/end timestamps per code      |
| `thymed_journal.json` | Saved Journal pages, one per date                       |

The data files can live anywhere you like, such as a synced folder. Point to
them from **Settings** (`F12`) or edit `config.toml` directly. See
[Configuration] for details.

## Contributing

Contributions are very welcome.
To learn more, see the [Contributor Guide].

## License

Distributed under the terms of the [MIT license][license],
_Thymed_ is free and open source software.

## Issues

If you encounter any problems,
please [file an issue] along with a detailed description.

## Credits

Built with [Textual], [Rich], [Click], and [plotext].
This project was originally generated from [@cjolowicz]'s [Hypermodern Python Cookiecutter] template.

[@cjolowicz]: https://github.com/cjolowicz
[uv]: https://docs.astral.sh/uv/
[pip]: https://pip.pypa.io/
[textual]: https://github.com/Textualize/textual
[rich]: https://github.com/Textualize/rich
[click]: https://click.palletsprojects.com/
[plotext]: https://github.com/piccolomo/plotext
[hypermodern python cookiecutter]: https://github.com/cjolowicz/cookiecutter-hypermodern-python
[file an issue]: https://github.com/czarified/thymed/issues

<!-- github-only -->

[license]: https://github.com/czarified/thymed/blob/master/LICENSE
[contributor guide]: https://github.com/czarified/thymed/blob/master/CONTRIBUTING.md
[command-line reference]: https://thymed.readthedocs.io/en/latest/usage.html
[configuration]: https://thymed.readthedocs.io/en/latest/configuration.html
