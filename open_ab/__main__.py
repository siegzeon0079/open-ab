"""Allow running the CLI via ``python3 -m open_ab``."""

from open_ab.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
