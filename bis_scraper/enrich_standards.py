"""
Stage 2: Enrich standards from department_committees.json using the
"Know Your Standards" search page.

For each standard's `is_number`, this script:
  1. Searches https://standards.bis.gov.in/website/know-your-standards?searchTerm=<is_number>
  2. Opens the matching result (same tab, or a new tab if the site opens one)
  3. Clicks "Classification Details" and extracts the labeled fields
  4. Clicks "Standards Referred" and extracts the referred-standards table
     (or an empty list if "No Standard Referred Details found." is shown)
  5. Writes the enriched data back out, saving progress after every standard

Does NOT touch department_committees.json's structure or Stage 1 at all —
it only reads `is_number` from it.

NOTE: This was written from screenshots of the site, not a live test run.
The selectors are best-effort with fallbacks, but the exact DOM structure
of the search-results link and the Classification Details panel may differ
slightly from what's assumed here. Run with `--limit 3` first (see bottom)
and check debug_stage2/ screenshots if something doesn't match.
"""

from playwright.sync_api import sync_playwright
import json
import re
import time
import os
import argparse
from urllib.parse import quote

INPUT_FILE = "department_committees.json"
OUTPUT_FILE = "ayush_standards_enriched.json"
KNOW_YOUR_STANDARDS_URL = "https://standards.bis.gov.in/website/know-your-standards"
DEBUG_DIR = "debug_stage2"

# Order matters: used to bound regex matches between one label and the next.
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


def search_standard(page, is_number):
    """Load the Know Your Standards search results page for this IS number."""
    search_url = f"{KNOW_YOUR_STANDARDS_URL}?searchTerm={quote(is_number)}"
    page.goto(search_url, wait_until="networkidle")
    time.sleep(1.5)


def open_standard_detail(page, is_number):
    """
    From the search results page, click the result link matching is_number.
    Returns the Page object to scrape from (could be `page` itself, or a new
    tab if the link opens one), or None if no matching result was found.
    """
    link = page.locator("a", has_text=is_number).first
    if link.count() == 0:
        # Fallback: sometimes whitespace/formatting differs slightly (e.g.
        # "IS 12 (Part 3) : 2019" vs "IS 12 (Part 3):2019"). Try a looser match
        # on just the leading IS number token.
        loose_term = is_number.split("(")[0].strip()
        link = page.locator("a", has_text=loose_term).first

    if link.count() == 0:
        return None

    # Try same-tab navigation first.
    try:
        with page.expect_navigation(wait_until="networkidle", timeout=8000):
            link.click()
        return page
    except Exception:
        pass

    # Fall back to a new-tab click.
    try:
        with page.context.expect_page(timeout=5000) as new_page_info:
            link.click()
        new_page = new_page_info.value
        new_page.wait_for_load_state("networkidle")
        return new_page
    except Exception:
        return None


def click_tab(page, tab_name, timeout=8000):
    """
    Click the sidebar tab labeled tab_name, then VERIFY it actually switched
    by waiting for a real <h1-h6> heading with that exact text to appear in
    the content area. The page shows tab_name twice (once as the sidebar
    nav item, once as the content heading once active) — we deliberately
    skip the heading when looking for something to click, and deliberately
    require the heading when checking whether the click worked.
    """
    candidates = page.get_by_text(tab_name, exact=True).all()
    clicked = False
    for el in candidates:
        try:
            tag = el.evaluate("e => e.tagName").lower()
        except Exception:
            continue
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            continue  # this is the content heading, not the nav item
        try:
            el.scroll_into_view_if_needed()
            el.click(timeout=3000)
            clicked = True
            break
        except Exception:
            continue

    if not clicked:
        # last resort: force-click whatever matched first
        try:
            page.get_by_text(tab_name, exact=True).first.click(timeout=3000, force=True)
            clicked = True
        except Exception:
            return False

    try:
        page.get_by_role("heading", name=tab_name, exact=True).first.wait_for(
            state="visible", timeout=timeout
        )
        time.sleep(0.5)  # let any async content inside the panel settle
        return True
    except Exception:
        return False


def extract_classification_details(page, debug_name=None):
    if not click_tab(page, "Classification Details"):
        if debug_name:
            page.screenshot(path=f"{DEBUG_DIR}/{debug_name}_classification_tab_failed.png", full_page=True)
        print("    Classification Details tab did not switch")
        return {}

    body_text = page.locator("body").inner_text()
    details = {}

    for i, field in enumerate(CLASSIFICATION_FIELDS):
        next_fields = CLASSIFICATION_FIELDS[i + 1:]
        field_pattern = re.escape(field)
        if next_fields:
            lookahead = "|".join(re.escape(f) for f in next_fields)
            pattern = rf"{field_pattern}\s*:\s*(.*?)(?=(?:{lookahead})\s*:|$)"
        else:
            pattern = rf"{field_pattern}\s*:\s*(.*?)$"

        match = re.search(pattern, body_text, re.DOTALL)
        if match:
            value = " ".join(match.group(1).split())
            details[field] = value if value else None
        else:
            details[field] = None

    return details


def extract_standards_referred(page, debug_name=None):
    if not click_tab(page, "Standards Referred"):
        if debug_name:
            page.screenshot(path=f"{DEBUG_DIR}/{debug_name}_referred_tab_failed.png", full_page=True)
        print("    Standards Referred tab did not switch")
        return []

    if page.get_by_text("No Standard Referred Details found", exact=False).count() > 0:
        return []

    referred = []
    tables = page.locator("table").all()
    for table in tables:
        rows = table.locator("tbody tr").all()
        if not rows:
            rows = table.locator("tr").all()
        for row in rows:
            cells = row.locator("td").all()
            if len(cells) < 3:
                continue
            sl = cells[0].inner_text().strip()
            is_no = cells[1].inner_text().strip()
            title = cells[2].inner_text().strip()
            if sl.isdigit():
                referred.append({"sl": sl, "is_number": is_no, "title": title})

    return referred


def enrich_standard(page, is_number):
    os.makedirs(DEBUG_DIR, exist_ok=True)
    search_standard(page, is_number)

    detail_page = open_standard_detail(page, is_number)
    if detail_page is None:
        safe_name = re.sub(r"[^\w\-]", "_", is_number)
        page.screenshot(path=f"{DEBUG_DIR}/{safe_name}_no_match.png", full_page=True)
        print(f"  Could not find/open detail page for {is_number} "
              f"(see {DEBUG_DIR}/{safe_name}_no_match.png)")
        return {"classification_details": {}, "standards_referred": []}

    debug_name = re.sub(r"[^\w\-]", "_", is_number)
    classification = extract_classification_details(detail_page, debug_name=debug_name)
    referred = extract_standards_referred(detail_page, debug_name=debug_name)

    # If we opened a new tab, close it so we don't accumulate tabs.
    if detail_page is not page:
        detail_page.close()

    return {"classification_details": classification, "standards_referred": referred}


def enrich_department(input_file=INPUT_FILE, output_file=OUTPUT_FILE, limit=None):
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

                print(f"Enriching {is_number} ...")
                enrichment = enrich_standard(page, is_number)
                standard.update(enrichment)
                count += 1

                # Save progress after every standard, same pattern as Stage 1.
                with open(output_file, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)

        browser.close()

    print(f"\nDone. Enriched {count} standard(s). Saved to {output_file}")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Stage 2: enrich BIS standards via Know Your Standards search.")
    parser.add_argument("--input", default=INPUT_FILE, help="Path to Stage 1 JSON (default: department_committees.json)")
    parser.add_argument("--output", default=OUTPUT_FILE, help="Path to write enriched JSON")
    parser.add_argument("--limit", type=int, default=None, help="Only process the first N standards (for testing)")
    args = parser.parse_args()

    enrich_department(input_file=args.input, output_file=args.output, limit=args.limit)