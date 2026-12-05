# Configuration

Thymed keeps everything in `~/.thymed/`. The folder and a starter
`config.toml` are created the first time Thymed runs.

| File                  | Holds                                                   |
| --------------------- | ------------------------------------------------------- |
| `config.toml`         | File locations, default code, theme, report preferences |
| `thymed_codes.json`   | Your ChargeCodes                                        |
| `thymed_punches.dat`  | Every punch, as JSON start/end timestamps per code      |
| `thymed_journal.json` | Saved Journal pages, one per date                       |

Everything below can be changed from the TUI's **Settings** applet (`F12`).
Changes made there are written back to `config.toml` immediately.

## `config.toml`

```toml
title = "Thymed Config"

[database]
# Where all punches are recorded
data = "/home/you/.thymed/thymed_punches.dat"
# Where ChargeCodes are recorded
charges = "/home/you/.thymed/thymed_codes.json"
# Where saved Journal pages are kept
journal = "/home/you/.thymed/thymed_journal.json"
# The ChargeCode `thymed punch` uses when no id is given
default = 2040

[tui]
# Any built-in Textual theme
theme = "tokyo-night"

[reporting]
# Last period and chart used in Reporting (remembered for you)
period = "Month"     # Week, BiWeek, Month, Quarter, Year
chart = "stacked"    # line, cumulative, stacked, clustered
# Where Export writes Excel and CSV files
export_dir = "/home/you/Documents/timesheets"
```

### `[database]`

- `data`, `charges`, `journal`: Paths to the three data files. Move them anywhere, such as a synced folder, to share them between machines. Older configs without a `journal` key fall back to `~/.thymed/thymed_journal.json`. In Settings, a file that doesn't exist yet is created for you, and an existing file must be valid Thymed JSON.

- `default`: The ChargeCode id used by `thymed punch` with no argument. Reporting also selects it first.

### `[tui]`

- `theme`: The TUI theme. Pick one from the Settings dropdown to preview it live.

### `[reporting]`

- `period`, `chart`: Remembered automatically from the Reporting applet's dropdowns.

- `export_dir`: The folder Reporting's **Export** button writes to. It defaults to the current directory.

## Data formats

All the data files are plain JSON, so they're easy to back up, diff, or
script against.

- **ChargeCodes**: keyed by id, with each entry holding `name`, `description`,
  and `id`.
- **Punches**: keyed by ChargeCode id, with each entry a list of
  `[start, end]` ISO-8601 timestamp pairs. An open punch (you're still on the
  clock) has no end yet.
- **Journal**: keyed by date (`YYYY-MM-DD`). Each page holds its start time
  and its rows (code, tag, out time, and the punch the row mirrors, if any).
