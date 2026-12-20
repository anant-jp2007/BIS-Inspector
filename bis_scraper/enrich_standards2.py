"""Compatibility entry point; implementation moved to enrichment/enrich_standards2.py."""

from importlib import import_module
from pathlib import Path
import runpy
import sys

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).parent / "enrichment" / "enrich_standards2.py"), run_name="__main__")
else:
    prefix = f"{__package__}." if __package__ else ""
    sys.modules[__name__] = import_module(f"{prefix}enrichment.enrich_standards2")
