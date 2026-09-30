"""
Scraper for BIS Scheme-X (Certification) page.
URL: https://www.bis.gov.in/products-under-compulsory-certification-scheme-x/?lang=en

Output schema:
{
  "certification_name": "Scheme - X (Certification)",
  "source_url": "...",
  "sections": [
    {
      "section": "Low - Voltage switchgear and controlgear - Notified by Ministry of Heavy Industries",
      "products": [
        {
          "sr_no": "1.1 (a)",
          "indian_standards": "IS/IEC 60947: Part 2:2016",
          "title_of_standard": "Low - Voltage Switchgear and Controlgear: Part 2 circuit - Breakers (First Revision)",
          "product_category": "AC Circuit - Breakers (Category A)- All ratings upto 630 A, upto 440V AC",
          "specific_requirement": "All test as per IS/IEC 60947 : Part 2 : 2016 except the test listed below in Sr. No. 1.1.(b) of this table.",
          "notification": "Electrical Equipment (Quality Control) Order, 2020 S.O. 4044(E), dated 11th November 2020 ..."
        }
      ]
    }
  ]
}
"""

from playwright.sync_api import sync_playwright
import json
import time
import re
import os

URL = "https://www.bis.gov.in/products-under-compulsory-certification-scheme-x/?lang=en"
OUTPUT_FILE = "bis_scheme_x_products.json"


def scrape_scheme_x(headless=False):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, slow_mo=100)
        page = browser.new_page()

        print(f"Navigating to {URL} ...")
        page.goto(URL, wait_until="networkidle", timeout=60000)
        time.sleep(3)

        # The page contains one or more tables, each preceded by a section heading.
        tables = page.locator("table").all()
        print(f"Found {len(tables)} table(s) on the page.")

        result = {
            "certification_name": "Scheme - X (Certification)",
            "source_url": URL,
            "sections": []
        }

        for table_idx, table in enumerate(tables, start=1):
            # Find the nearest preceding heading for this table
            section_title = ""
            try:
                prev = table.locator(
                    "xpath=preceding::*[self::h2 or self::h3 or self::h4 or self::p][1]"
                )
                if prev.count() > 0:
                    section_title = prev.first.inner_text().strip()
                    section_title = re.sub(r'^\d+\.\s*', '', section_title).strip()
            except Exception:
                pass

            if not section_title:
                section_title = f"Table {table_idx}"

            print(f"\nTable {table_idx}: {section_title[:80]}...")

            section = {
                "section": section_title,
                "products": []
            }

            rows = table.locator("tr").all()
            print(f"  Rows: {len(rows)}")

            for row in rows:
                cells = row.locator("td").all()
                if len(cells) < 3:
                    continue

                # Skip header rows (first cell is typically "Sr No.")
                first_text = cells[0].inner_text().strip()
                if not first_text or first_text.lower().startswith("sr"):
                    continue

                try:
                    sr_no = cells[0].inner_text().strip()
                    indian_standards = cells[1].inner_text().strip()
                    title_of_standard = cells[2].inner_text().strip()
                    product_category = cells[3].inner_text().strip() if len(cells) > 3 else ""
                    specific_requirement = cells[4].inner_text().strip() if len(cells) > 4 else ""
                    notification = cells[5].inner_text().strip() if len(cells) > 5 else ""

                    # Clean up
                    title_of_standard = " ".join(title_of_standard.split())
                    product_category = " ".join(product_category.split())
                    specific_requirement = " ".join(specific_requirement.split())
                    notification = " ".join(notification.split())

                    if not indian_standards and not title_of_standard:
                        continue

                    section["products"].append({
                        "sr_no": sr_no,
                        "indian_standards": indian_standards,
                        "title_of_standard": title_of_standard,
                        "product_category": product_category,
                        "specific_requirement": specific_requirement,
                        "notification": notification
                    })
                    print(f"    {sr_no}: {indian_standards[:50]}...")

                except Exception as e:
                    print(f"    Error parsing row: {e}")
                    continue

            if section["products"]:
                result["sections"].append(section)

        browser.close()

    # Save output
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    total_products = sum(len(s["products"]) for s in result["sections"])
    print(f"\nDone. {len(result['sections'])} section(s), {total_products} products total.")
    print(f"Saved to {OUTPUT_FILE}")

    return result


if __name__ == "__main__":
    import sys
    headless = "--headless" in sys.argv
    scrape_scheme_x(headless=headless)