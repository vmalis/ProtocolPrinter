"""Dual terminal/GUI launcher for ProtocolPrinter."""

from __future__ import annotations

import sys
from typing import Sequence

from .cli import build_parser, run


def main(argv: Sequence[str] | None = None) -> int:
    """Open the GUI without arguments, otherwise run the command-line tool."""

    arguments = list(sys.argv[1:] if argv is None else argv)
    if not arguments:
        from .gui import launch_gui

        launch_gui()
        return 0
    return run(build_parser(prog="protocolprinter").parse_args(arguments))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
