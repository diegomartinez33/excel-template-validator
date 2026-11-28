"""Allows ``python -m tvalidate`` as well as the installed ``tvalidate`` command."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
