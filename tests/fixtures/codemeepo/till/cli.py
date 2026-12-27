import sys
from pathlib import Path

from checkout import checkout

if __name__ == "__main__":
    receipt = Path("receipt.txt")
    receipt.write_text("prior\n", encoding="utf-8")
    try:
        print(checkout(receipt, map(int, sys.argv[1:])))
    except ValueError as exc:
        print(type(exc).__name__, exc)
    print(receipt.read_text(encoding="utf-8"), end="")
