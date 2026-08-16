#!/usr/bin/env python3
"""
Entry point running Tizen_remote_control.py
"""
import runpy
from pathlib import Path

if __name__ == "__main__":
    target = Path(__file__).parent / "Tizen_remote_control.py"
    runpy.run_path(str(target), run_name="__main__")
