from playwright.sync_api import sync_playwright
import json
import time
import os

DEPARTMENT_LIST_URL = "https://standards.bis.gov.in/website/technical-departments/department-list"

def get_department_pow_link(page, department_name_substring):
    page.goto(DEPARTMENT_LIST_URL, wait_until="networkidle")
    time.sleep(3)

    rows = page.locator("table tr").all()
    for row in rows:
        text = row.inner_text()
        if department_name_substring.lower() in text.lower():
            pow_link = row.locator("a", has_text="POW").first
            if pow_link.count() == 0:
                pow_link = row.locator("a[href*='program-of-work']").first
            href = pow_link.get_attribute("href")
            if href.startswith("/"):
                href = "https://standards.bis.gov.in" + href
            print(f"Found department: {text[:80]} -> {href}")
            return href
    raise ValueError(f"Department matching '{department_name_substring}' not found")

def get_committees(page, pow_url):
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
            if sl.isdigit():
                committees.append({"sl": sl, "code": code, "title": title})
    print(f"Found {len(committees)} committees")
    return committees

def get_standards_for_committee(page, committee_code, debug_dir="debug"):
    """
    Clicks the committee's accordion header (matched by 'CODE -' to avoid
    confusing it with the top summary table's plain code link), then reads
    the 'Published Standards' table's IS No. and Title columns directly.
    Handles pagination if a Next button is present.
    """
    os.makedirs(debug_dir, exist_ok=True)

    # Match the accordion header specifically — it contains "CODE - Title",
    # unlike the top summary table which just has the bare code.
    try:
        heading = page.get_by_text(f"{committee_code} -", exact=False).first
        heading.click()
        time.sleep(1.5)
    except Exception as e:
        print(f"  Could not click heading for {committee_code}: {e}")
        return []

    # The Published Standards table is the first <table> after this heading
    table = heading.locator("xpath=following::table[1]")

    if table.count() == 0:
        safe_code = committee_code.replace(" ", "_").replace("/", "_")
        page.screenshot(path=f"{debug_dir}/{safe_code}.png", full_page=True)
        print(f"  {committee_code}: no table found after heading. Saved debug/{safe_code}.png")
        return []

    standards = []
    seen_sls = set()
    max_pages = 50  # safety cap

    for page_num in range(max_pages):
        rows = table.locator("tbody tr").all()
        if not rows:
            rows = table.locator("tr").all()  # fallback if no explicit tbody

        new_rows_this_page = 0
        for row in rows:
            cells = row.locator("td").all()
            if len(cells) < 3:
                continue
            sl = cells[0].inner_text().strip()
            is_no = cells[1].inner_text().strip()
            title = cells[2].inner_text().strip()

            if not sl.isdigit() or sl in seen_sls:
                continue  # skip header rows or already-collected rows

            seen_sls.add(sl)
            standards.append({"sl": sl, "is_number": is_no, "title": title})
            new_rows_this_page += 1

        if new_rows_this_page == 0 and page_num > 0:
            break  # nothing new collected — stop looping

        # Try to find and click a "Next" pagination control near this table
        next_btn = table.locator("xpath=following::button[contains(text(),'Next')] | following::a[contains(text(),'Next')]").first
        if next_btn.count() == 0:
            break  # no pagination — we're done

        is_disabled = next_btn.get_attribute("disabled")
        aria_disabled = next_btn.get_attribute("aria-disabled")
        if is_disabled is not None or aria_disabled == "true":
            break  # reached last page

        try:
            next_btn.click(timeout=2000)
            time.sleep(1.2)
        except Exception:
            break  # couldn't click — stop

    print(f"  {committee_code}: extracted {len(standards)} standards")
    return standards

def scrape_department(department_name_substring, output_file="department_committees.json"):
    result = {"department_query": department_name_substring, "committees": []}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=200)
        page = browser.new_page()

        pow_url = get_department_pow_link(page, department_name_substring)
        committees = get_committees(page, pow_url)

        for c in committees:
            print(f"Processing committee {c['code']} - {c['title']}")
            standards = get_standards_for_committee(page, c["code"])
            c["standards"] = standards
            result["committees"].append(c)

            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2, ensure_ascii=False)

        browser.close()

    print(f"\nDone. Saved to {output_file}")
    return result

if __name__ == "__main__":
    scrape_department("Ayush")