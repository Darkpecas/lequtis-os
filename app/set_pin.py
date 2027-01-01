"""Set the phone-app PIN: python3 -m app.set_pin"""
from __future__ import annotations

import getpass
import sys

from app.auth import set_pin
from app.server import default_pin_file


def main() -> int:
    path = default_pin_file()
    first = getpass.getpass("New PIN (6+ digits): ")
    second = getpass.getpass("Repeat PIN: ")
    if first != second:
        print("PINs do not match")
        return 2
    try:
        set_pin(path, first)
    except ValueError as exc:
        print(f"PIN must be at least 6 digits ({exc})")
        return 2
    print(f"PIN saved to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
