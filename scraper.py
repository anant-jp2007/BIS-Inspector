"""Compatibility entry point for the original catalogue scraper."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import runpy
import sys

_script = Path(__file__).parent / "bis_scraper" / "collection" / "legacy_root_scraper.py"
if __name__ == "__main__":
    runpy.run_path(str(_script), run_name="__main__")
else:
    _spec = spec_from_file_location(__name__, _script)
    _module = module_from_spec(_spec)
    sys.modules[__name__] = _module
    _spec.loader.exec_module(_module)
