"""Compatibility entry point; implementation moved to collection/api_scraper_all_dept.py."""

from importlib import import_module
from pathlib import Path
import runpy
import sys

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).parent / "collection" / "api_scraper_all_dept.py"), run_name="__main__")
else:
    prefix = f"{__package__}." if __package__ else ""
    sys.modules[__name__] = import_module(f"{prefix}collection.api_scraper_all_dept")
