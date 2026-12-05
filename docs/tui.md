# The TUI

```console
$ thymed tui        # or, with no install: uvx thymed tui
```

The TUI is built with [Textual](https://github.com/Textualize/textual). It runs
in any modern terminal and supports both mouse and keyboard. The top panel
always describes the current applet. The footer lists the keys.

| Key   | Action                                      |
| ----- | ------------------------------------------- |
| `m`   | Toggle the menu                             |
| `F1`  | Punch Screen                                |
| `F2`  | ChargeCode Manager                          |
| `F3`  | Journal                                     |
| `F4`  | Reporting                                   |
| `F12` | Settings                                    |
| `Esc` | Quit (or close a dialog)                    |
| `^p`  | Command palette (themes, keys, screenshots) |

## Menu

Press `m` to slide out the menu. It has a button for each applet, links to the
docs and issue tracker, and the version you're running.

![The menu sidebar](_static/screenshots/menu.svg)

## Punch Screen (`F1`)

The quickest way to clock in or out. Type a ChargeCode id and press Enter, or
click **Punch**. That code flips between active and inactive, and a
notification confirms which way it went.

![Punch Screen](_static/screenshots/punch.svg)

## ChargeCode Manager (`F2`)

A table of every ChargeCode with its description and whether you're on the
clock for it. **Add** opens a dialog for a new code's id, name, and
description. **Remove** permanently deletes a code and all of its punches, so use it with care.

![ChargeCode Manager](_static/screenshots/chargecodes.svg)

## Journal (`F3`)

The Journal is for logging a whole day at once, even after the fact. It works
like a paper timesheet.

![Journal](_static/screenshots/journal.svg)

1. Pick the day with the **◀ / ▶** buttons, type a date, or click **Today**.
2. Enter the start of your day in the first **In** field.
3. On each row, pick a **Code**, add an optional **tag**, and enter the time
   you stopped (**Out**). The next row starts where the one above ended.
   Times can be `HHMM` or `HH:MM`.
4. A row with an Out time but no Code is a **break**. It isn't logged.

The **Duration** and **Name** columns fill in as you type, and the **Total**
under them sums every coded row. **Add Row** appends a row when you run out.

**Pages save as you type.** Each date has its own page in
`thymed_journal.json`, and it comes back when you return to that date.

**Days without a saved page are built from your punches.** Gaps between punches
become break rows. If the day's punches overlap, they can't form a single
timeline, so the day is shown read-only and Submit is disabled.

**Submit syncs, it never duplicates.** Each row remembers the punch it
mirrors. Rows you haven't changed are skipped, edited rows replace their punch,
and new rows are added. Submit never deletes anything. If a row's punch was
changed elsewhere since the page was saved, that row is skipped and reported.

**Rebuild** appears when punches were logged for that day after the page was
saved, for example from the CLI. It rebuilds the page from the database.
**Clear** forgets the saved page but keeps your punches.

### Summary

**Summary** ranks the day's codes by hours, with a share bar for each.

![Journal Summary](_static/screenshots/journal-summary.svg)

## Reporting (`F4`)

Chart your hours for one or more ChargeCodes at once.

![Reporting](_static/screenshots/reporting.svg)

- **Codes**: tick up to 8 codes in the list on the right. Each code keeps its
  color while it's selected.
- **Period**: Week, BiWeek, Month, Quarter, or Year, ending today.
- **Chart**: Line, Cumulative line, Stacked bar, or Clustered bar. Longer
  periods group days into weeks or months automatically so the chart stays
  readable.
- **Totals**: total time, decimal hours, days worked, average per day, and
  share for each code, plus a grand total.
- **Export**: writes the selected codes to Excel and CSV in your export folder
  (set in Settings).

Your last period and chart are remembered for next time.

## Settings (`F12`)

![Settings](_static/screenshots/settings.svg)

Change where the data files live, the default ChargeCode, the report export
folder, and the theme. Changes take effect and are saved to `config.toml`
immediately. See [Configuration](configuration) for what each setting means.
