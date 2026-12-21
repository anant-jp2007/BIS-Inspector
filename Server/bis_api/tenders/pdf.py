"""Locate and invoke the LaTeX compiler."""

from pathlib import Path
from typing import Optional
import asyncio
import httpx
import os
import shutil
import subprocess

if "." in __package__:
    from ..runtime import BASE_DIR, settings
else:
    from runtime import BASE_DIR, settings


def _find_latex() -> tuple[Optional[str], str]:
    """Locate a LaTeX engine: PATH, common MiKTeX / TeX Live installs, or a bundled Tectonic."""
    if settings.LATEX_COMPILER and Path(settings.LATEX_COMPILER).exists():
        name = Path(settings.LATEX_COMPILER).stem.lower()
        return settings.LATEX_COMPILER, "tectonic" if "tectonic" in name else "pdflatex"
    for exe in ("pdflatex", "xelatex"):
        found = shutil.which(exe)
        if found:
            return found, "pdflatex"
    found = shutil.which("tectonic")
    if found:
        return found, "tectonic"
    candidates = [BASE_DIR / "bin" / "tectonic.exe", BASE_DIR / "bin" / "tectonic"]
    local = os.environ.get("LOCALAPPDATA", "")
    for root in [Path(local) / "Programs" / "MiKTeX", Path("C:/Program Files/MiKTeX"), Path("C:/Program Files (x86)/MiKTeX")]:
        candidates.append(root / "miktex" / "bin" / "x64" / "pdflatex.exe")
    for tl in sorted(Path("C:/texlive").glob("20*"), reverse=True) if Path("C:/texlive").exists() else []:
        candidates.append(tl / "bin" / "windows" / "pdflatex.exe")
        candidates.append(tl / "bin" / "win64" / "pdflatex.exe")
    for c in candidates:
        if c.exists():
            return str(c), "tectonic" if "tectonic" in c.name else "pdflatex"
    return None, ""


def _compile_remote(latex: str, pdf_path: Path) -> None:
    """Optional fallback (LATEX_REMOTE=true): compile on texlive.net."""
    files = {"filecontents[]": (None, latex), "filename[]": (None, "document.tex"),
             "engine": (None, "pdflatex"), "return": (None, "pdf")}
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        r = client.post("https://texlive.net/cgi-bin/latexcgi", files=files)
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        raise RuntimeError(f"Remote LaTeX compile failed ({r.status_code}): {r.text[:600]}")
    pdf_path.write_bytes(r.content)


async def _compile_local(compiler: Optional[str], kind: str, work: Path, local_tex: Path) -> None:
    if not compiler:
        raise RuntimeError("no local LaTeX engine")
    if kind == "tectonic":
        proc = await asyncio.to_thread(
            subprocess.run, [compiler, "--outdir", str(work), str(local_tex)],
            capture_output=True, text=True, timeout=300, cwd=str(work), stdin=subprocess.DEVNULL)
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or "Tectonic compilation failed")[-1500:])
        return
    for _ in range(2):  # second pass settles longtable widths
        proc = await asyncio.to_thread(
            subprocess.run,
            [compiler, "-interaction=nonstopmode", "-halt-on-error", "-output-directory", str(work), str(local_tex)],
            capture_output=True, text=True, timeout=180, cwd=str(work), stdin=subprocess.DEVNULL,
        )
        if proc.returncode != 0:
            raise RuntimeError((proc.stdout or proc.stderr or "LaTeX compilation failed")[-1500:])
