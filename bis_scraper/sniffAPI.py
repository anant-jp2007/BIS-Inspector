from playwright.sync_api import sync_playwright
import time
import json

# ==========================================
# PART 1: RUN THIS TO FIND THE HIDDEN API
# ==========================================
def sniff_api():
    DEPARTMENT_LIST_URL = "https://standards.bis.gov.in/website/technical-departments/department-list"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=200)
        page = browser.new_page()

        def handle_response(response):
            if "application/json" in response.headers.get("content-type", ""):
                print(f"\n--- API DETECTED ---")
                print(f"URL: {response.url}")
                try:
                    print(f"Response Preview: {response.text()[:400]}...")
                except:
                    pass

        page.on("response", handle_response)
        page.goto(DEPARTMENT_LIST_URL, wait_until="networkidle")
        time.sleep(3)
        
        # Navigate to Ayush POW
        page.locator("a", has_text="POW").first.click()
        time.sleep(3)
        
        print("Clicking AYD 01...")
        page.locator("a:has-text('AYD 01')").first.click()
        time.sleep(5) # Wait for API to fire
        browser.close()

# ==========================================
# PART 2: USE THE API DIRECTLY (Fill in the URL)
# ==========================================
"""
import requests

def get_standards_via_api(committee_code):
    # REPLACE THIS WITH THE URL YOU FOUND IN PART 1
    API_URL = f"https://standards.bis.gov.in/api/pow/standards?committee={committee_code}"
    
    headers = {"Accept": "application/json"}
    response = requests.get(API_URL, headers=headers)
    
    if response.status_code == 200:
        data = response.json()
        # Adjust the keys based on the JSON preview from Part 1
        return [
            {"sl": str(i+1), "is_number": item.get("isNo", ""), "title": item.get("title", "")}
            for i, item in enumerate(data.get("standards", []))
        ]
    return []
"""

if __name__ == "__main__":
    print("Running API Sniffer...")
    sniff_api()