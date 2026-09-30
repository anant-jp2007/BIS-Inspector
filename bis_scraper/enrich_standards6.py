"""
Stage 2: Enrich standards from every JSON file inside dept_comm/ using the
"Know Your Standards" search page.

Supports:
  --only FAD,LITD,MED     Only enrich these department aliases
  --limit N               Only process first N standards per file (testing)
  --force                 Re-scrape even if already enriched
  --debug-all             Save screenshot + HTML for every standard
"""

from playwright.sync_api import sync_playwright
import json
import re
import time
import os
import argparse
import glob
from urllib.parse import quote

SCRIPT_VERSION = "v13 - added --only flag to filter departments"

INPUT_DIR = "dept_comm"
OUTPUT_DIR = "enriched_data2"
KNOW_YOUR_STANDARDS_URL = "https://standards.bis.gov.in/website/know-your-standards"
DEBUG_DIR = "debug_stage2"

CLASSIFICATION_FIELDS = [
    "Group", "Sub-Group", "Sub Sub-Group", "Certification",
    "Relevant Ministries", "Sustainable development Goals",
    "Short Common Man's Title", "ICS Code",
    "Identical/Equivalent International Standard(s)",
]

FOOTER_MARKER = "Bureau of Indian Standards"
DEBUG_ALL = False


def save_debug(page, name):
    os.makedirs(DEBUG_DIR, exist_ok=True)
    try:
        page.screenshot(path=f"{DEBUG_DIR}/{name}.png", full_page=True)
    except Exception as e:
        print(f"    (could not save screenshot: {e})")
    try:
        with open(f"{DEBUG_DIR}/{name}.html", "w", encoding="utf-8") as f:
            f.write(page.content())
    except Exception as e:
        print(f"    (could not save html: {e})")


def dismiss_popups(page):
    """Close any SweetAlert2 popup that might be blocking clicks."""
    dismissed = False
    for selector in [
        "button.swal2-confirm",
        "button.swal2-close",
        ".swal2-confirm",
        ".swal2-close",
    ]:
        try:
            btn = page.locator(selector).first
            if btn.count() > 0 and btn.is_visible():
                btn.click(timeout=2000)
                print("    (dismissed popup)")
                time.sleep(0.5)
                dismissed = True
                break
        except Exception:
            continue

    if not dismissed:
        try:
            if page.locator(".swal2-container").count() > 0:
                page.keyboard.press("Escape")
                time.sleep(0.4)
        except Exception:
            pass

    deadline = time.time() + 3
    while time.time() < deadline:
        try:
            if page.locator(".swal2-container").count() == 0:
                return
        except Exception:
            return
        time.sleep(0.2)


def wait_for_content(page, predicate_fn, timeout=12.0, interval=0.3):
    start = time.time()
    while time.time() - start < timeout:
        try:
            if predicate_fn():
                return True
        except Exception:
            pass
        time.sleep(interval)
    return False


def search_standard(page, is_number):
    search_url = f"{KNOW_YOUR_STANDARDS_URL}?searchTerm={quote(is_number)}"
    try:
        page.goto(search_url, wait_until="domcontentloaded", timeout=20000)
    except Exception as e:
        print(f"    goto warning (continuing anyway): {e}")
    time.sleep(1)
    dismiss_popups(page)


def find_result_link(page, is_number, timeout=12.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        link = page.locator("a", has_text=is_number).first
        if link.count() > 0:
            return link
        loose_term = is_number.split("(")[0].strip()
        link = page.locator("a", has_text=loose_term).first
        if link.count() > 0:
            return link
        time.sleep(0.3)
    return None


def open_standard_detail(page, is_number, timeout=12.0, debug_name=None):
    link = find_result_link(page, is_number, timeout=timeout)
    if link is None:
        print(f"    No result link found on search page for '{is_number}'")
        if debug_name:
            save_debug(page, f"{debug_name}_search_no_link")
        return None

    dismiss_popups(page)

    before_url = page.url
    try:
        link.click(timeout=5000)
    except Exception:
        try:
            link.click(force=True, timeout=3000)
            print("    (used force click as fallback)")
        except Exception as e2:
            print(f"    Could not click result link: {e2}")
            if debug_name:
                save_debug(page, f"{debug_name}_click_failed")
            return None

    deadline = time.time() + timeout
    landed = False
    while time.time() < deadline:
        if page.url != before_url and "standard-details" in page.url:
            landed = True
            break
        time.sleep(0.3)

    if not landed:
        print(f"    URL never changed to a standard-details page (still: {page.url})")
        if debug_name:
            save_debug(page, f"{debug_name}_no_navigation")
        return None

    dismiss_popups(page)
    return page


def click_sidebar_item(page, text, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            loc = page.get_by_text(text, exact=True)
            n = loc.count()
        except Exception:
            n = 0

        candidates = []
        for i in range(n):
            item = loc.nth(i)
            try:
                if not item.is_visible():
                    continue
                box = item.bounding_box()
                if box:
                    candidates.append((box["x"], item))
            except Exception:
                continue

        if candidates:
            candidates.sort(key=lambda t: t[0])
            _, item = candidates[0]
            try:
                item.scroll_into_view_if_needed(timeout=2000)
            except Exception:
                pass
            try:
                item.click(timeout=3000)
                return True
            except Exception as e:
                print(f"    Click on sidebar item '{text}' failed: {e}")
        time.sleep(0.3)
    return False


def extract_classification_details(page, debug_name=None):
    clicked = click_sidebar_item(page, "Classification Details", timeout=10.0)
    if not clicked:
        print("    Could not click 'Classification Details' sidebar item")
        if debug_name:
            save_debug(page, f"{debug_name}_classification_no_click")
        return {}

    got_data = wait_for_content(
        page, lambda: "Group :" in page.locator("body").inner_text(), timeout=10.0
    )

    if debug_name and DEBUG_ALL:
        save_debug(page, f"{debug_name}_classification")

    if not got_data:
        print("    Classification Details fields never rendered")
        if debug_name:
            save_debug(page, f"{debug_name}_classification_failed")
        return {}

    body_text = page.locator("body").inner_text()
    heading_idx = body_text.rfind("Classification Details")
    if heading_idx != -1:
        body_text = body_text[heading_idx:]

    details = {}
    for i, field in enumerate(CLASSIFICATION_FIELDS):
        next_fields = CLASSIFICATION_FIELDS[i + 1:]
        field_pattern = re.escape(field)
        boundary_terms = [re.escape(f) + r"\s*:" for f in next_fields]
        boundary_terms.append(re.escape(FOOTER_MARKER))
        lookahead = "|".join(boundary_terms)
        pattern = rf"{field_pattern}\s*:\s*(.*?)(?=(?:{lookahead})|$)"
        match = re.search(pattern, body_text, re.DOTALL)
        if match:
            value = " ".join(match.group(1).split())
            details[field] = value if value else None
        else:
            details[field] = None
    return details


def _parse_referred_card(card_text):
    text = card_text.replace("\u2192", " ").replace("\u200b", " ")
    text = " ".join(text.split()).strip()

    m_is = re.search(r'\bIS\s+\d+(?:\s*\([^)]*\))?(?:\s*:\s*\d{4})?', text)
    is_no = m_is.group(0).strip() if m_is else ""

    m_ri = re.search(r'Reviewed\s+[Ii]n\s*:\s*(\d{4})', text)
    reviewed_in = m_ri.group(1) if m_ri else None

    equivalent = None
    if m_is and m_ri:
        between = text[m_is.end():m_ri.start()]
        m_eq = re.search(
            r'\b(ISO|IEC|EN|BS|DIN|JIS|ASTM|IS/ISO)\s+\d+(?:\s*:\s*\d+)?',
            between,
        )
        if m_eq:
            equivalent = m_eq.group(0).strip()

    title = ""
    if m_ri:
        title = text[m_ri.end():].strip()
        if equivalent and title.startswith(equivalent):
            title = title[len(equivalent):].strip()
    else:
        rest = text
        if m_is:
            rest = rest[m_is.end():]
        rest = re.sub(r'Reviewed\s+[Ii]n\s*:\s*\d{4}', '', rest)
        title = rest.strip()

    return {"is_number": is_no, "equivalent": equivalent, "reviewed_in": reviewed_in, "title": title}


def extract_standards_referred(page, debug_name=None):
    clicked = click_sidebar_item(page, "Standards Referred", timeout=10.0)
    if not clicked:
        print("    Could not click 'Standards Referred' sidebar item")
        if debug_name:
            save_debug(page, f"{debug_name}_referred_no_click")
        return []

    def ready():
        try:
            text = page.locator("body").inner_text()
        except Exception:
            return False
        if "No Standard Referred Details found" in text:
            return True
        return "Reviewed In" in text or "Reviewed in" in text

    wait_for_content(page, ready, timeout=10.0)

    if debug_name and DEBUG_ALL:
        save_debug(page, f"{debug_name}_referred")

    body_text = page.locator("body").inner_text()
    if "No Standard Referred Details found" in body_text:
        return []

    js = r"""
    () => {
        const HAS_IS_RE = /(^|\s)IS\s+\d+/;
        const TITLE_RE = /Reviewed\s+[Ii]n\s*:\s*\d{4}\s*([\s\S]+)$/;
        const isCardText = (t) => {
            if (!t) return false;
            const rc = (t.match(/Reviewed\s+[Ii]n/g) || []).length;
            if (rc !== 1) return false;
            if (!HAS_IS_RE.test(t)) return false;
            const m = t.match(TITLE_RE);
            if (!m || !m[1].trim()) return false;
            return true;
        };
        const results = [];
        const all = document.querySelectorAll('div, li, article, section');
        for (const el of all) {
            const t = (el.innerText || '').trim();
            if (!isCardText(t)) continue;
            let nested = false;
            for (const d of el.querySelectorAll('*')) {
                const dt = (d.innerText || '').trim();
                if (isCardText(dt)) { nested = true; break; }
            }
            if (nested) continue;
            results.push(t);
        }
        return results;
    }
    """
    try:
        cards = page.evaluate(js)
    except Exception as e:
        print(f"    Card extraction JS failed: {e}")
        cards = []

    referred = []
    for sl, card in enumerate(cards, start=1):
        parsed = _parse_referred_card(card)
        if not parsed["is_number"]:
            continue
        referred.append({
            "sl": str(sl),
            "is_number": parsed["is_number"],
            "equivalent": parsed["equivalent"],
            "reviewed_in": parsed["reviewed_in"],
            "title": parsed["title"],
        })

    if not referred:
        print("    Standards Referred panel has content but no cards parsed")
        if debug_name:
            save_debug(page, f"{debug_name}_referred_unparsed")

    empty_titles = [r for r in referred if not r["title"]]
    if empty_titles:
        print(f"    WARNING: {len(empty_titles)} card(s) parsed with empty title")
        if debug_name:
            save_debug(page, f"{debug_name}_referred_empty_titles")

    return referred


def enrich_standard(page, is_number):
    debug_name = re.sub(r"[^\w\-]", "_", is_number)

    search_standard(page, is_number)
    detail_page = open_standard_detail(page, is_number, debug_name=debug_name)
    if detail_page is None:
        print(f"  Could not open detail page for {is_number} — see {DEBUG_DIR}/{debug_name}_*.png/.html")
        return {"classification_details": {}, "standards_referred": []}

    if DEBUG_ALL:
        save_debug(detail_page, f"{debug_name}_detail_landed")

    classification = extract_classification_details(detail_page, debug_name=debug_name)
    referred = extract_standards_referred(detail_page, debug_name=debug_name)
    return {"classification_details": classification, "standards_referred": referred}


def enrich_file(page, input_file, output_file, limit=None, force=False):
    print(f"\n{'='*70}")
    print(f"Enriching: {input_file}")
    print(f"Output:    {output_file}")
    print(f"{'='*70}")

    with open(input_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    count = 0
    stop = False
    for committee in data.get("committees", []):
        if stop:
            break
        for standard in committee.get("standards", []):
            if limit is not None and count >= limit:
                stop = True
                break

            is_number = (standard.get("is_number") or "").strip()
            if not is_number:
                continue

            already_done = (not force) and bool(standard.get("classification_details"))
            if already_done:
                print(f"Skipping {is_number} (already enriched)")
                continue

            print(f"Enriching {is_number} ...")
            enrichment = enrich_standard(page, is_number)
            standard.update(enrichment)
            count += 1

            got_data = bool(enrichment["classification_details"])
            print(f"  -> {'OK' if got_data else 'EMPTY'}")

            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"Done with {os.path.basename(input_file)}. Processed {count} standard(s).")
    return count


def enrich_all_departments(limit=None, force=False, only=None):
    print(f"enrich_standards.py {SCRIPT_VERSION}")
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    input_files = sorted(glob.glob(os.path.join(INPUT_DIR, "*.json")))
    if not input_files:
        print(f"No JSON files found in '{INPUT_DIR}/'. Nothing to do.")
        return

    # ---- NEW: filter by --only aliases if provided ----
    if only:
        wanted = {a.strip().upper() for a in only.split(",") if a.strip()}
        filtered = []
        for f in input_files:
            base = os.path.splitext(os.path.basename(f))[0]
            m = re.match(r"bis_([A-Za-z0-9_]+)_standards$", base)
            if m and m.group(1).upper() in wanted:
                filtered.append(f)
        input_files = filtered
        print(f"Filtered to {len(input_files)} file(s) matching: {sorted(wanted)}")
    else:
        print(f"Found {len(input_files)} department file(s) in '{INPUT_DIR}/'")

    if not input_files:
        print("No files to process after filtering.")
        return

    for f in input_files:
        print(f"  - {os.path.basename(f)}")
    print()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=150)
        page = browser.new_page()

        for i, input_file in enumerate(input_files, start=1):
            base = os.path.splitext(os.path.basename(input_file))[0]
            output_file = os.path.join(OUTPUT_DIR, f"{base}_enriched.json")
            print(f"\n[{i}/{len(input_files)}] Processing {base}")
            try:
                enrich_file(page, input_file, output_file, limit=limit, force=force)
            except Exception as e:
                print(f"ERROR while enriching {base}: {e}")
                continue

        browser.close()

    print(f"\nAll done. Enriched files saved in '{OUTPUT_DIR}/'")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Stage 2: enrich all BIS department JSON files in dept_comm/."
    )
    parser.add_argument("--input-dir", default=INPUT_DIR)
    parser.add_argument("--output-dir", default=OUTPUT_DIR)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--debug-all", action="store_true")
    parser.add_argument("--only", default=None,
                        help="Comma-separated aliases to process (e.g. FAD,LITD,MED)")
    args = parser.parse_args()

    DEBUG_ALL = args.debug_all
    INPUT_DIR = args.input_dir
    OUTPUT_DIR = args.output_dir

    enrich_all_departments(limit=args.limit, force=args.force, only=args.only)