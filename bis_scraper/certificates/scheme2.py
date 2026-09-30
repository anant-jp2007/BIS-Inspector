"""
Scraper for BIS Scheme-II (Registration Scheme) page.
URL: https://www.bis.gov.in/product-certification/products-under-compulsory-certification/scheme-ii-registration-scheme/?lang=en

Output schema:
{
  "certification_name": "Scheme-II (Registration Scheme)",
  "source_url": "...",
  "sections": [
    {
      "section": "List of Electronics and IT Goods under 'Compulsory Registration Scheme'...",
      "products": [
        {
          "sl_no": "1",
          "is_number": "IS/IEC 62368: Part 1: 2023",
          "title": "Audio/Video, Information and Communication Technology Equipment – Part 1 Safety Requirements",
          "product_category": "Electronic Games (Video)",
          "notification": "Subsequent Amendments ..."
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

URL = "https://www.bis.gov.in/product-certification/products-under-compulsory-certification/scheme-ii-registration-scheme/?lang=en"
OUTPUT_FILE = "bis_scheme2_products.json"


def scrape_scheme2(headless=False):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, slow_mo=100)
        page = browser.new_page()

        print(f"Navigating to {URL} ...")
        page.goto(URL, wait_until="networkidle", timeout=60000)
        time.sleep(3)

        # The page contains one or more tables. Each table may be preceded by a
        # section heading (e.g. "List of Electronics and IT Goods...").
        # We'll iterate over all tables and capture their rows.

        tables = page.locator("table").all()
        print(f"Found {len(tables)} table(s) on the page.")

        result = {
            "certification_name": "Scheme-II (Registration Scheme)",
            "source_url": URL,
            "sections": []
        }

        for table_idx, table in enumerate(tables, start=1):
            # Try to find the nearest preceding heading for this table.
            # The site uses <p><strong> or <h2>/<h3> tags for section titles.
            section_title = ""
            try:
                # Walk backwards from the table to find a heading-like element
                prev = table.locator("xpath=preceding::*[self::h2 or self::h3 or self::h4 or self::p][1]")
                if prev.count() > 0:
                    section_title = prev.first.inner_text().strip()
                    # Clean up common prefixes like "1. "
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

                # Skip header rows (first cell is typically "Sl. No.")
                first_text = cells[0].inner_text().strip()
                if not first_text or first_text.lower().startswith("sl"):
                    continue

                try:
                    sl_no = cells[0].inner_text().strip()
                    is_no = cells[1].inner_text().strip()
                    title = cells[2].inner_text().strip()
                    product_category = cells[3].inner_text().strip() if len(cells) > 3 else ""
                    notification = cells[4].inner_text().strip() if len(cells) > 4 else ""

                    # Clean up
                    sl_no = re.sub(r'[^\d]', '', sl_no) or sl_no
                    title = " ".join(title.split())
                    product_category = " ".join(product_category.split())
                    notification = " ".join(notification.split())

                    if not is_no and not title:
                        continue

                    section["products"].append({
                        "sl_no": sl_no,
                        "is_number": is_no,
                        "title": title,
                        "product_category": product_category,
                        "notification": notification
                    })
                    print(f"    {is_no}: {product_category[:50]}...")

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
    scrape_scheme2(headless=headless)