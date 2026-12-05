# Command-line Reference

The CLI shares its data with the [TUI](tui), so you can mix the two freely:
punch in from a script or shell alias, then review the day in the Journal.

```console
$ thymed punch          # punch the default ChargeCode in/out
$ thymed punch 2040     # punch a specific ChargeCode
$ thymed list           # show every ChargeCode and whether it's active
$ thymed create         # add a ChargeCode interactively
$ thymed tui            # launch the TUI
```

No install needed with [uv](https://docs.astral.sh/uv/): put `uvx` in front of
any of these, e.g. `uvx thymed list`.

![thymed punch and thymed list](_static/screenshots/cli.svg)

```{eval-rst}
.. click:: thymed.__main__:main
    :prog: thymed
    :nested: full
```
