"""
Scraper for BIS Scheme-1 Products under Compulsory Certification.
URL: https://www.bis.gov.in/product-certification/products-under-compulsory-certification/scheme-1/?lang=en

Output schema:
{
  "certification_name": "Scheme-1",
  "categories": [
    {
      "category": "Cement (any variety of cement manufactured or sold in India) such as",
      "products": [
        {"sl_no": "1", "is_number": "IS 12330", "product_name": "Sulphate Resisting Portland Cement"},
        ...
      ]
    },
    ...
  ]
}
"""

from playwright.sync_api import sync_playwright
import json
import time
import re
import os

URL = "https://www.bis.gov.in/product-certification/products-under-compulsory-certification/scheme-1/?lang=en"
OUTPUT_FILE = "bis_scheme1_products.json"


def scrape_scheme1(headless=False):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, slow_mo=100)
        page = browser.new_page()

        print(f"Navigating to {URL} ...")
        page.goto(URL, wait_until="networkidle", timeout=60000)
        time.sleep(3)

        # The main content is inside a table. Each category is a <td colspan="4">
        # row, followed by product rows with Sr No, IS No, Product, Notification.
        # We'll extract all <tr> elements from the table and parse them.

        rows = page.locator("table tr").all()
        print(f"Found {len(rows)} table rows.")

        result = {
            "certification_name": "Scheme-1",
            "source_url": URL,
            "categories": []
        }

        current_category = None

        for row in rows:
            cells = row.locator("td").all()
            if not cells:
                continue

            # Check if this is a category header row (colspan="4" or only one cell)
            first_cell = cells[0]
            colspan = first_cell.get_attribute("colspan")

            if colspan and int(colspan) >= 3:
                # Category header
                cat_text = first_cell.inner_text().strip()
                # Remove leading numbering or artifacts
                cat_text = re.sub(r'^\d+\.\s*', '', cat_text).strip()
                if cat_text:
                    current_category = {
                        "category": cat_text,
                        "products": []
                    }
                    result["categories"].append(current_category)
                    print(f"  Category: {cat_text[:70]}...")
                continue

            # If we have at least 3 cells, it's a product row
            if len(cells) >= 3 and current_category is not None:
                try:
                    sl_no = cells[0].inner_text().strip()
                    is_no = cells[1].inner_text().strip()
                    product_name = cells[2].inner_text().strip()

                    # Clean up
                    sl_no = re.sub(r'[^\d]', '', sl_no) or sl_no
                    product_name = " ".join(product_name.split())

                    # Skip empty rows
                    if not is_no and not product_name:
                        continue

                    current_category["products"].append({
                        "sl_no": sl_no,
                        "is_number": is_no,
                        "product_name": product_name
                    })
                    print(f"    {is_no}: {product_name[:60]}...")

                except Exception as e:
                    print(f"    Error parsing row: {e}")
                    continue

        browser.close()

    # Save output
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    total_products = sum(len(c["products"]) for c in result["categories"])
    print(f"\nDone. {len(result['categories'])} categories, {total_products} products total.")
    print(f"Saved to {OUTPUT_FILE}")

    return result


if __name__ == "__main__":
    import sys
    headless = "--headless" in sys.argv
    scrape_scheme1(headless=headless)