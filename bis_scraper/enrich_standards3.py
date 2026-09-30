"""
Stage 2: Enrich standards from department_committees.json using the
"Know Your Standards" search page.

ARCHITECTURE NOTE (corrected): the detail page has a LEFT VERTICAL SIDEBAR
whose items ("Basic Details", "Classification Details", "Standards Referred",
"Amendment", "Gazette Document", etc.) act as real tabs — clicking an item
makes its content appear in the RIGHT PANEL. The page initially shows
"Basic Details". So to read "Classification Details" or "Standards
Referred" we MUST click the sidebar item first; scrolling alone is not
enough.

Because "Classification Details" / "Standards Referred" text also appears
as the panel heading on the right, we disambiguate by choosing the leftmost
visible match (the sidebar is on the left).

"Standards Referred" content is rendered as a CARD LIST, not a <table>.
Each card contains: an IS number, an optional equivalent international
standard link (e.g. "ISO 16050 : 2003"), a "Reviewed In : YYYY" line, and
a title. We extract each card by walking the DOM and picking the smallest
enclosing element that contains exactly one "Reviewed In" occurrence and at
least one "IS <digits>" token.

For each standard's `is_number`, this script:
  1. Searches https://standards.bis.gov.in/website/know-your-standards?searchTerm=<is_number>
  2. Polls for the matching result link to appear, clicks it, and polls for
     the URL to change to a standard-details page
  3. Clicks the "Classification Details" sidebar item and waits for its
     field data to render before reading it
  4. Clicks the "Standards Referred" sidebar item and waits for its card
     list (or the "No Standard Referred Details found." message) before
     reading it
  5. Writes the enriched data back out, saving progress after every standard

Does NOT touch department_committees.json's structure or Stage 1 at all —
it only reads `is_number` from it.

DEBUGGING: pass --debug-all to save a screenshot + full HTML dump to
debug_stage2/ for every standard (not just failures).
"""

from playwright.sync_api import sync_playwright
import json
import re
import time
import os
import argparse
from urllib.parse import quote

SCRIPT_VERSION = "v8 - Standards Referred parsed as card list, not table"

INPUT_FILE = "department_committees.json"
OUTPUT_FILE = "ayush_standards_enriched.json"
KNOW_YOUR_STANDARDS_URL = "https://standards.bis.gov.in/website/know-your-standards"
DEBUG_DIR = "debug_stage2"

CLASSIFICATION_FIELDS = [
    "Group",
    "Sub-Group",
    "Sub Sub-Group",
    "Certification",
    "Relevant Ministries",
    "Sustainable development Goals",
    "Short Common Man's Title",
    "ICS Code",
    "Identical/Equivalent International Standard(s)",
]

# "Certification : N/A" appears twice on the page — once in the top summary
# badge, once inside the actual Classification Details panel — and nothing
# follows the last field, so without a hard stop it reads into the footer.
FOOTER_MARKER = "Bureau of Indian Standards"

DEBUG_ALL = False  # set from --debug-all at startup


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

    before_url = page.url
    try:
        link.click(timeout=5000)
    except Exception as e:
        print(f"    Could not click result link: {e}")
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

    return page


def find_heading(page, text, exact=True):
    return page.get_by_role("heading", name=text, exact=exact).first


def click_sidebar_item(page, text, timeout=10.0):
    """
    Click the sidebar nav item (left vertical bar) whose visible text equals
    `text`. The same text usually also exists as the right-panel heading, so
    we disambiguate by picking the LEFTMOST visible match — the sidebar sits
    on the left side of the page.
    """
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
    # Click the sidebar item so the panel actually renders on the right.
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

    # "Classification Details" appears twice: once as the sidebar nav item,
    # once as the actual panel heading. rfind() jumps past the nav item and
    # the earlier top-summary "Certification : N/A" badge, so we only read
    # the real panel content.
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


def extract_standards_referred(page, debug_name=None):
    # Click the sidebar item so the panel actually renders on the right.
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
        # Every referred card contains a "Reviewed In" line.
        return "Reviewed In" in text

    wait_for_content(page, ready, timeout=10.0)

    if debug_name and DEBUG_ALL:
        save_debug(page, f"{debug_name}_referred")

    body_text = page.locator("body").inner_text()
    if "No Standard Referred Details found" in body_text:
        return []

    # The referred standards render as CARD entries, NOT a <table>.
    # Each card = one IS number + optional equivalent intl standard +
    # "Reviewed In : YYYY" + title. We find each leaf "card" element via
    # a DOM walk: an element is a card iff its innerText contains exactly
    # one "Reviewed In" AND at least one "IS <digits>" token; we then skip
    # any element that has a descendant which is itself a valid card
    # (so we keep the smallest enclosing container per card).
    js = r"""
    () => {
        const isCardText = (t) => {
            if (!t) return false;
            const rc = (t.match(/Reviewed In/g) || []).length;
            if (rc !== 1) return false;
            return /(^|\s)IS\s+\d+/.test(t);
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
        lines = [ln.strip() for ln in card.split("\n") if ln.strip()]
        if not lines:
            continue

        is_no = lines[0]
        reviewed_in = None
        equivalent = None
        title_parts = []

        for ln in lines[1:]:
            if reviewed_in is None:
                m = re.match(r"^Reviewed\s*In\s*:\s*(\d{4})", ln, re.IGNORECASE)
                if m:
                    reviewed_in = m.group(1)
                    continue
            # Blue equivalent-standard link, e.g. "ISO 16050 : 2003"
            if equivalent is None and re.match(
                r"^(ISO|IEC|EN|BS|DIN|JIS|ASTM|IS/ISO)\s*\d", ln
            ) and len(ln) < 80:
                equivalent = ln
                continue
            title_parts.append(ln)

        title = " ".join(title_parts).strip()

        referred.append({
            "sl": str(sl),
            "is_number": is_no,
            "equivalent": equivalent,
            "reviewed_in": reviewed_in,
            "title": title,
        })

    if not referred:
        print("    Standards Referred panel has content but no cards parsed")
        if debug_name:
            save_debug(page, f"{debug_name}_referred_unparsed")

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


def enrich_department(input_file=INPUT_FILE, output_file=OUTPUT_FILE, limit=None, force=False):
    print(f"enrich_standards.py {SCRIPT_VERSION}")
    with open(input_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    count = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=150)
        page = browser.new_page()

        stop = False
        for committee in data["committees"]:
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

        browser.close()

    print(f"\nDone. Processed {count} standard(s). Saved to {output_file}")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Stage 2: enrich BIS standards via Know Your Standards search.")
    parser.add_argument("--input", default=INPUT_FILE, help="Path to Stage 1 JSON (default: department_committees.json)")
    parser.add_argument("--output", default=OUTPUT_FILE, help="Path to write enriched JSON")
    parser.add_argument("--limit", type=int, default=None, help="Only process the first N standards (for testing)")
    parser.add_argument("--force", action="store_true", help="Re-scrape standards even if they already have classification_details")
    parser.add_argument("--debug-all", action="store_true", help="Save screenshot+HTML for every standard, not just failures")
    args = parser.parse_args()

    DEBUG_ALL = args.debug_all

    enrich_department(input_file=args.input, output_file=args.output, limit=args.limit, force=args.force)