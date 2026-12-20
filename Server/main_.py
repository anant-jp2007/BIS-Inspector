"""Compatibility entry point for the archived API in legacy_api/main_.py."""

from importlib import import_module
from pathlib import Path
import runpy
import sys

if __name__ == "__main__":
    script = Path(__file__).parent / "legacy_api" / "main_.py"
    runpy.run_path(str(script), run_name="__main__")
else:
    prefix = f"{__package__}." if __package__ else ""
    sys.modules[__name__] = import_module(f"{prefix}legacy_api.main_")
