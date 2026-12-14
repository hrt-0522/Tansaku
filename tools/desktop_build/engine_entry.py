"""PyInstaller でまとめる Engine の入口（ADR 0056）。tansaku の CLI をそのまま呼ぶ。"""

import multiprocessing
import sys

from tansaku.entrypoints.cli.main import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
