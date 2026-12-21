"""Render tender documents and build a fallback specification."""

import re
from datetime import datetime

if "." in __package__:
    from ..schemas.requests import TenderGenerateReq
else:
    from schemas.requests import TenderGenerateReq


_LATEX_MAP = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
    "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    "°": r"\textdegree{}", "±": r"$\pm$", "×": r"$\times$", "≤": r"$\leq$", "≥": r"$\geq$",
    "µ": r"$\mu$", "μ": r"$\mu$", "–": "--", "—": "---", "‘": "`", "’": "'", "“": "``", "”": "''",
    "₹": "Rs.", "•": r"\textbullet{}", "…": "...", " ": " ", "<": r"\textless{}", ">": r"\textgreater{}",
}


def _latex_escape(text: str) -> str:
    out = []
    for ch in str(text or ""):
        if ch in _LATEX_MAP:
            out.append(_LATEX_MAP[ch])
        elif ord(ch) < 256:
            out.append(ch)
        # characters pdflatex cannot typeset (e.g. Devanagari) are dropped
    return "".join(out)


def _latex_body(body: str) -> str:
    body = re.sub(r"<br\s*/?>", "\n", str(body or ""), flags=re.I)
    body = re.sub(r"</?[a-zA-Z][^>]*>", "", body)
    lines = [x.rstrip() for x in body.replace("\r", "").split("\n")]
    out, in_list = [], False
    for line in lines:
        s = line.strip()
        bullet = re.match(r"^(?:[-*•]|\d+[.)])\s+(.*)", s)
        if bullet:
            if not in_list:
                out.append(r"\begin{itemize}")
                in_list = True
            out.append(r"\item " + _latex_escape(re.sub(r"\*\*(.+?)\*\*", r"\1", bullet.group(1))))
            continue
        if in_list:
            out.append(r"\end{itemize}")
            in_list = False
        if s:
            out.append(_latex_escape(re.sub(r"\*\*(.+?)\*\*", r"\1", s)) + "\n")
    if in_list:
        out.append(r"\end{itemize}")
    return "\n".join(out)


def _render_latex(req: TenderGenerateReq, generated: dict, standards: list[dict], tender_id: str) -> str:
    e = _latex_escape
    rows = []
    for i, std in enumerate(standards, 1):
        rows.append(f"{i} & {e(std.get('is_number'))} & {e(std.get('title') or '—')} & {e(std.get('type_label') or '')} \\\\")
    std_table = "\n".join(rows) or r"\multicolumn{4}{l}{No standards selected.} \\"
    meta = [("Organisation", req.organization), ("Buyer / Department", req.buyer), ("Tender reference", req.reference_no or tender_id.upper()),
            ("Quantity", req.quantity), ("Delivery location", req.delivery_location), ("Delivery period", req.delivery_period),
            ("Date of issue", datetime.now().strftime("%d %B %Y"))]
    meta_rows = "\n".join(f"\\textbf{{{e(k)}}} & {e(v)} \\\\" for k, v in meta if v)
    sections = []
    for sec in generated.get("sections", []):
        sections.append(f"\\section{{{e(sec.get('heading', 'Section'))}}}\n{_latex_body(sec.get('body', ''))}")
    summary = _latex_body(generated.get("summary", ""))
    return rf"""\documentclass[11pt,a4paper]{{article}}
\usepackage[T1]{{fontenc}}
\usepackage{{lmodern}}
\usepackage{{textcomp}}
\usepackage[margin=2.2cm]{{geometry}}
\usepackage{{array}}
\usepackage{{tabularx}}
\usepackage{{longtable}}
\usepackage{{booktabs}}
\usepackage{{enumitem}}
\usepackage{{parskip}}
\usepackage{{titlesec}}
\usepackage{{hyperref}}
\hypersetup{{colorlinks=true,linkcolor=black,urlcolor=black,pdftitle={{{e(req.title)}}}}}
\setlist{{nosep,leftmargin=1.4em}}
\titleformat{{\section}}{{\large\bfseries}}{{\thesection.}}{{0.6em}}{{}}
\renewcommand{{\arraystretch}}{{1.25}}
\begin{{document}}

\begin{{center}}
{{\large\bfseries {e(req.organization)}}}\\[4pt]
{{\small Technical Specification for Procurement}}\\[14pt]
{{\LARGE\bfseries {e(req.title)}}}\\[10pt]
\end{{center}}
\noindent\rule{{\textwidth}}{{0.6pt}}

\begin{{tabularx}}{{\textwidth}}{{@{{}}>{{\raggedright\arraybackslash}}p{{4.2cm}}X@{{}}}}
{meta_rows}
\end{{tabularx}}

\noindent\rule{{\textwidth}}{{0.4pt}}

{summary}

\section*{{Applicable Indian Standards}}
The goods shall conform to the latest editions (including amendments) of the following Indian Standards,
unless otherwise stated.

\begin{{longtable}}{{@{{}}>{{\raggedright\arraybackslash}}p{{0.6cm}}>{{\raggedright\arraybackslash}}p{{4.3cm}}>{{\raggedright\arraybackslash}}p{{7.4cm}}>{{\raggedright\arraybackslash}}p{{2.7cm}}@{{}}}}
\toprule
\textbf{{No.}} & \textbf{{IS number}} & \textbf{{Title}} & \textbf{{Type}} \\
\midrule
\endhead
{std_table}
\bottomrule
\end{{longtable}}

{chr(10).join(sections)}

\vspace{{2em}}
\noindent\textit{{Drafting note: prepared with the BIS Inspector assistant from the procurement inputs and
the selected Indian Standards. The procuring authority shall verify applicability, current editions,
certification requirements and commercial terms before publication.}}

\vspace{{3em}}
\noindent\begin{{tabularx}}{{\textwidth}}{{@{{}}X r@{{}}}}
 & \rule{{5cm}}{{0.4pt}} \\
 & Authorised Signatory \\
 & {e(req.organization)} \\
\end{{tabularx}}

\end{{document}}
"""


def _fallback_tender(req: TenderGenerateReq, standards: list[dict]) -> dict:
    names = "\n".join(f"- {x['is_number']} — {x.get('title', '')}" for x in standards)
    spec = "To be specified by the procuring authority"
    return {
        "summary": f"This document sets out the technical specification for {req.title}. "
                   f"The goods shall conform to the Indian Standards listed below.",
        "sections": [
            {"heading": "Scope of Supply", "body": f"Supply of {req.title}" + (f", quantity {req.quantity}" if req.quantity else "")
             + (f", delivered to {req.delivery_location}" if req.delivery_location else "") + "."},
            {"heading": "Technical Requirements", "body": req.requirements or spec},
            {"heading": "Applicable Indian Standards", "body": "The goods shall conform to:\n" + names},
            {"heading": "Testing Requirements", "body": req.testing or "Type and acceptance tests shall be carried out as per the test methods of the applicable Indian Standards."},
            {"heading": "Inspection", "body": req.inspection or "Pre-dispatch inspection by the purchaser or its authorised agency."},
            {"heading": "Certification and Compliance", "body": req.certification or "Valid BIS certification/licence where applicable to the product."},
            {"heading": "Marking, Packing and Documentation", "body": "Marking and packing as per the applicable Indian Standards. Test reports and certificates shall accompany each lot."},
            {"heading": "Delivery and Installation", "body": req.delivery_period or spec},
            {"heading": "Acceptance Criteria", "body": "Acceptance is subject to conformity with this specification and the applicable Indian Standards."},
            {"heading": "Warranty", "body": req.warranty or spec},
        ],
    }
