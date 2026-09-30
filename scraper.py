from playwright.sync_api import sync_playwright
import json
import time
import re

DEPARTMENT_LIST_URL = "https://standards.bis.gov.in/website/technical-departments/department-list"

def get_department_pow_link(page, department_name_substring):
    """Find a department row by partial name match and return its POW link URL."""
    page.goto(DEPARTMENT_LIST_URL, wait_until="networkidle")
    time.sleep(2)

    rows = page.locator("table tr").all()
    for row in rows:
        text = row.inner_text()
        if department_name_substring.lower() in text.lower():
            # Find the POW link/button inside this row
            pow_link = row.locator("a", has_text="POW").first
            if pow_link.count() == 0:
                pow_link = row.locator("a[href*='program-of-work']").first
            href = pow_link.get_attribute("href")
            full_name = text.split("\n")[0] if text else department_name_substring
            print(f"Found department: {text[:80]} -> {href}")
            return href
    raise ValueError(f"Department matching '{department_name_substring}' not found")

def get_committees(page, pow_url):
    """From a program-of-work page, extract the top committee table (code + title)."""
    page.goto(pow_url, wait_until="networkidle")
    time.sleep(2)

    committees = []
    rows = page.locator("table tr").all()
    for row in rows:
        cells = row.locator("td").all()
        if len(cells) >= 3:
            sl = cells[0].inner_text().strip()
            code_link = cells[1].locator("a").first
            code = code_link.inner_text().strip() if code_link.count() > 0 else cells[1].inner_text().strip()
            title = cells[2].inner_text().strip()
            if sl.isdigit():  # skip header row
                committees.append({"sl": sl, "code": code, "title": title})
    print(f"Found {len(committees)} committees")
    return committees

def expand_committee_and_get_standards(page, committee_code, debug_dir="debug"):
    """
    Click on a committee to expand its accordion panel, then try to find
    the actual list of standards inside it (links or a 'Published Standards' trigger).
    Falls back to screenshot + HTML dump if nothing obvious is found, for debugging.
    """
    import os
    os.makedirs(debug_dir, exist_ok=True)

    # Click the committee's link/row to expand its panel
    try:
        page.get_by_text(committee_code, exact=True).first.click()
        time.sleep(1.5)
    except Exception as e:
        print(f"  Could not click {committee_code}: {e}")
        return []

    # Look for "Published Standards" text near this committee to confirm panel expanded
    body_text = page.inner_text("body")
    match = re.search(rf"{re.escape(committee_code)}.*?Published Standards\s*:\s*(\d+)", body_text, re.DOTALL)
    published_count = match.group(1) if match else None

    # Try to find any standard-details links already visible in the expanded panel
    std_links = page.eval_on_selector_all(
        "a[href*='standard-details']",
        "els => els.map(e => ({href: e.href, text: e.innerText.trim()}))"
    )

    if std_links:
        print(f"  {committee_code}: found {len(std_links)} standard links directly in panel")
        return std_links

    # If none found, try clicking on "Published Standards" text/link to reveal more
    try:
        pub_std_el = page.get_by_text("Published Standards", exact=False).first
        pub_std_el.click(timeout=2000)
        time.sleep(1.5)
        std_links = page.eval_on_selector_all(
            "a[href*='standard-details']",
            "els => els.map(e => ({href: e.href, text: e.innerText.trim()}))"
        )
        if std_links:
            print(f"  {committee_code}: found {len(std_links)} standard links after clicking 'Published Standards'")
            return std_links
    except Exception as e:
        print(f"  {committee_code}: 'Published Standards' click failed: {e}")

    # Still nothing — save debug artifacts so we can diagnose together
    safe_code = committee_code.replace(" ", "_").replace("/", "_")
    page.screenshot(path=f"{debug_dir}/{safe_code}.png", full_page=True)
    with open(f"{debug_dir}/{safe_code}.html", "w", encoding="utf-8") as f:
        f.write(page.content())

    print(f"  {committee_code}: NO standard links found (published_count={published_count}). "
          f"Saved debug/{safe_code}.png and .html — please check these.")
    return []

def scrape_department(department_name_substring, output_file="department_committees.json"):
    result = {"department_query": department_name_substring, "committees": []}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=200)
        page = browser.new_page()

        pow_url = get_department_pow_link(page, department_name_substring)
        committees = get_committees(page, pow_url)

        for c in committees:
            print(f"Processing committee {c['code']} - {c['title']}")
            std_links = expand_committee_and_get_standards(page, c["code"])
            c["standards"] = std_links
            result["committees"].append(c)

            # Save incrementally after each committee, in case something crashes partway
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2, ensure_ascii=False)

        browser.close()

    print(f"\nDone. Saved to {output_file}")
    return result

if __name__ == "__main__":
    # Change this to whichever department you want, matching table text
    # e.g. "Ayush", "Chemical Department", "Civil Engineering", "Electrotechnical"
    scrape_department("Ayush")