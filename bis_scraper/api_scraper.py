from playwright.sync_api import sync_playwright
import json
import time
from urllib.parse import urlparse, parse_qs

def fetch_api(page, url, method="POST", payload=None):
    js_code = """
    async ([url, method, payload]) => {
        const options = {
            method: method,
            headers: {
                'Accept': 'application/json, text/plain, */*',
                'Content-Type': 'application/json'
            }
        };
        if (payload) {
            options.body = JSON.stringify(payload);
        }
        try {
            const response = await fetch(url, options);
            const text = await response.text();
            try {
                return JSON.parse(text);
            } catch (e) {
                return { error: "Failed to parse JSON", raw: text.substring(0, 500) };
            }
        } catch (e) {
            return { error: e.message };
        }
    }
    """
    return page.evaluate(js_code, [url, method, payload])

def scrape_bis_ayush():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=200)
        page = browser.new_page()

        # 1. Navigate to department list
        print("Navigating to department list...")
        page.goto("https://standards.bis.gov.in/website/technical-departments/department-list", wait_until="networkidle")
        time.sleep(3)

        # 2. Click Ayush POW to get the URL with encrypted department ID
        print("Clicking Ayush POW...")
        row = page.locator("tr", has_text="Ayush Department").first
        row.locator("a:has-text('POW')").first.click()
        page.wait_for_url("**/program-of-work?id=*", timeout=15000)
        time.sleep(3)

        current_url = page.url
        parsed_url = urlparse(current_url)
        dept_enc_id = parse_qs(parsed_url.query).get("id", [None])[0]

        if not dept_enc_id:
            print("Failed to extract department ID from URL.")
            return

        print(f"Extracted Ayush Department Enc ID: {dept_enc_id[:20]}...")

        # 3. Fetch all committees and filter for Ayush (departmentId == 109)
        print("Fetching committees via API...")
        comm_data = fetch_api(
            page,
            "https://standardsadmin.bis.gov.in/technical-committee//getWebsiteSectionalCommittee",
            "POST",
            {"departmentEncId": dept_enc_id}
        )

        if "error" in comm_data:
            print("Error fetching committees:", comm_data)
            return

        all_committees = comm_data.get("data", [])
        print(f"Total committees returned: {len(all_committees)}")

        ayush_committees = [c for c in all_committees if c.get("departmentId") == 109]
        print(f"Filtered to {len(ayush_committees)} Ayush committees.")

        if not ayush_committees:
            print("No Ayush committees found. First committee keys:", list(all_committees[0].keys()) if all_committees else "empty")
            return

        result = {"department_query": "Ayush", "committees": []}

        # 4. Loop through Ayush committees with the exact payload from the sniffer
        for c in ayush_committees:
            comm_num = c.get("committeeNumber", "")
            title = c.get("committeeName", "")
            comm_enc_id = c.get("committeeEncId", "")

            if str(comm_num).isdigit():
                code = f"AYD {int(comm_num):02d}"
            else:
                code = f"AYD {comm_num}"

            if not comm_enc_id:
                continue

            print(f"Fetching standards for {code} - {title}...")

            # EXACT payload captured from the browser
            std_payload = {
                "departmentId": dept_enc_id,
                "committeeEncId": comm_enc_id,
                "stageType": 2,
                "token": None,
                "refreshToken": None,
                "clientId": None,
                "clientSecret": None,
                "sub": None
            }

            std_data = fetch_api(
                page,
                "https://standardsadmin.bis.gov.in/project-service/getpublishStandardData",
                "POST",
                std_payload
            )

            if "error" in std_data:
                print(f"  API Error for {code}: {std_data}")
                continue

            # Debug: show the top-level response keys on the first committee
            if code == "AYD 01":
                print(f"  DEBUG: Response keys = {list(std_data.keys())}")
                print(f"  DEBUG: data type = {type(std_data.get('data'))}")

            std_list = std_data.get("data", [])
            if isinstance(std_list, dict):
                std_list = std_list.get("standards", []) or std_list.get("list", []) or []

            standards = []
            for idx, item in enumerate(std_list):
                eng_title = (item.get("standardName") or "").strip()
                hindi_title = (item.get("standardNameInHindi") or "").strip()
                full_title = f"{eng_title}\n{hindi_title}" if hindi_title else eng_title

                standards.append({
                    "sl": str(idx + 1),
                    "is_number": item.get("standardNumber", ""),
                    "title": full_title
                })

            result["committees"].append({
                "sl": str(len(result["committees"]) + 1),
                "code": code,
                "title": f"{code} - {title}",
                "standards": standards
            })
            print(f"  Extracted {len(standards)} standards.")
            time.sleep(0.5)

        with open("bis_ayush_standards.json", "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

        print("\nDone. Saved to bis_ayush_standards.json")
        browser.close()

if __name__ == "__main__":
    scrape_bis_ayush()