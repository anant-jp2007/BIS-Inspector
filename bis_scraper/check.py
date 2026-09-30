from playwright.sync_api import sync_playwright
import json
import time
from urllib.parse import urlparse, parse_qs

def sniff_standards_payload():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=200)
        page = browser.new_page()

        captured_requests = []

        def handle_request(request):
            url = request.url
            if "getpublishStandardData" in url:
                try:
                    post_data = request.post_data
                    captured_requests.append({
                        "url": url,
                        "method": request.method,
                        "post_data": post_data,
                        "headers": dict(request.headers)
                    })
                except Exception as e:
                    print(f"Error capturing request: {e}")

        def handle_response(response):
            if "getpublishStandardData" in response.url:
                try:
                    body = response.text()
                    print("\n" + "="*60)
                    print("RESPONSE BODY (first 1500 chars):")
                    print("="*60)
                    print(body[:1500])
                    print("="*60 + "\n")
                except Exception as e:
                    print(f"Error reading response: {e}")

        page.on("request", handle_request)
        page.on("response", handle_response)

        # Navigate to dept list
        print("Navigating to department list...")
        page.goto("https://standards.bis.gov.in/website/technical-departments/department-list", wait_until="networkidle")
        time.sleep(3)

        # Click Ayush POW
        print("Clicking Ayush POW...")
        row = page.locator("tr", has_text="Ayush Department").first
        row.locator("a:has-text('POW')").first.click()
        page.wait_for_url("**/program-of-work?id=*", timeout=15000)
        time.sleep(4)

        # Click AYD 01 to trigger the standards API
        print("Clicking AYD 01...")
        page.locator("a:has-text('AYD 01')").first.click()
        time.sleep(5)

        # Print captured request details
        print("\n\n" + "#"*60)
        print("# CAPTURED REQUEST DETAILS")
        print("#"*60)
        for i, req in enumerate(captured_requests):
            print(f"\n--- Request {i+1} ---")
            print(f"URL: {req['url']}")
            print(f"Method: {req['method']}")
            print(f"POST DATA: {req['post_data']}")
            print(f"\nRelevant Headers:")
            for k, v in req['headers'].items():
                if k.lower() in ['content-type', 'authorization', 'x-auth-token', 'cookie']:
                    print(f"  {k}: {v[:100]}")

        # Also save to a file for reference
        with open("captured_payload.json", "w") as f:
            json.dump(captured_requests, f, indent=2)

        print("\n\nSaved captured requests to captured_payload.json")
        print("\nKeeping browser open for 30 seconds for inspection...")
        time.sleep(30)
        browser.close()

if __name__ == "__main__":
    sniff_standards_payload()