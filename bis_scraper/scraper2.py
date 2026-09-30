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
            
            # Clean up title if it duplicates the code (e.g., "AYD 01 - AYD 01 - Ayurveda...")
            if title.startswith(code):
                title = title[len(code):].strip(" -")
                
            if sl.isdigit():
                committees.append({"sl": sl, "code": code, "title": title})
    print(f"Found {len(committees)} committees")
    return committees

def get_standards_for_committee(page, pow_url, committee_code, debug_dir="debug"):
    """
    Reloads the page to ensure only the current committee's accordion is open,
    then clicks the committee link and extracts the standards.
    """
    os.makedirs(debug_dir, exist_ok=True)

    # --- FIX: Reload the page to clear previous accordions from the DOM ---
    page.goto(pow_url, wait_until="domcontentloaded")
    time.sleep(2) # Wait for the page and Angular components to initialize

    # 1. Find the committee link in the summary table and click it
    link_locator = page.locator(f"a:has-text('{committee_code}')").first
    
    if link_locator.count() == 0:
        print(f"  Could not find link for {committee_code}")
        return []
        
    try:
        link_locator.click(timeout=5000)
        # Wait for the specific standards table to load. 
        # We identify it by the "Degree of Equivalence" header.
        page.wait_for_selector("table:has(th:has-text('Degree of Equivalence'))", state="visible", timeout=10000)
        time.sleep(1) # Buffer for animations
    except Exception as e:
        print(f"  Error clicking/loading standards for {committee_code}: {e}")
        return []

    # 2. Target the exact standards table using the unique header
    # Since we reloaded the page, this will only match the currently expanded table
    standards_table = page.locator("table").filter(has=page.locator("th", has_text="Degree of Equivalence")).first
    
    if standards_table.count() == 0:
        print(f"  Standards table not found for {committee_code}")
        return []

    # 3. Extract the rows
    standards = []
    seen_sls = set()
    max_pages = 50

    for page_num in range(max_pages):
        time.sleep(0.5) # Let the table settle
        
        rows = standards_table.locator("tbody tr").all()
        
        new_rows_count = 0
        for row in rows:
            cells = row.locator("td").all()
            if len(cells) >= 3:
                sl_text = cells[0].inner_text().strip()
                is_no = cells[1].inner_text().strip()
                title = cells[2].inner_text().strip()
                
                if sl_text.isdigit() and sl_text not in seen_sls:
                    seen_sls.add(sl_text)
                    standards.append({
                        "sl": sl_text,
                        "is_number": is_no,
                        "title": title
                    })
                    new_rows_count += 1
                    
        if new_rows_count == 0 and page_num > 0:
            break
            
        # 4. Handle Pagination
        next_btn = page.locator("button[aria-label='Next page']:visible").first
        
        if next_btn.count() == 0 or next_btn.is_disabled():
            break 
            
        try:
            next_btn.click(timeout=2000)
            time.sleep(1.5) # Wait for next page to load
        except Exception:
            break

    print(f"  {committee_code}: extracted {len(standards)} standards")
    return standards

def scrape_department(department_name_substring, output_file="department_committees2.json"):
    result = {"department_query": department_name_substring, "committees": []}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=200)
        page = browser.new_page()

        pow_url = get_department_pow_link(page, department_name_substring)
        committees = get_committees(page, pow_url)

        for c in committees:
            print(f"Processing committee {c['code']} - {c['title']}")
            # Pass pow_url to the function so it can reload the page
            standards = get_standards_for_committee(page, pow_url, c["code"])
            c["standards"] = standards
            result["committees"].append(c)

            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2, ensure_ascii=False)

        browser.close()

    print(f"\nDone. Saved to {output_file}")
    return result

if __name__ == "__main__":
    scrape_department("Ayush")