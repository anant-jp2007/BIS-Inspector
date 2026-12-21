from playwright.sync_api import sync_playwright
import json
import time
import sys
import os
from urllib.parse import urlparse, parse_qs


DEPARTMENT_LIST_URL = "https://standards.bis.gov.in/website/technical-departments/department-list"
OUTPUT_DIR = "dept_comm"


def fetch_api(page, url, method="POST", payload=None):
    """Execute a fetch request from inside the browser."""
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


def scrape_department(dept_query, headless=False):
    # Ensure the output folder exists
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, slow_mo=0 if headless else 150)
        page = browser.new_page()

        # ---------------------------------------------------------
        # 1. Load the department list and capture the API response
        # ---------------------------------------------------------
        print(f"[{dept_query}] Loading department list...")
        try:
            with page.expect_response(
                lambda r: "fetchDepartmentList" in r.url and r.status == 200,
                timeout=20000
            ) as resp_info:
                page.goto(DEPARTMENT_LIST_URL, wait_until="domcontentloaded")
            dept_response = resp_info.value
        except Exception as e:
            print(f"[{dept_query}] ERROR: Could not capture department API: {e}")
            browser.close()
            return

        time.sleep(3)

        try:
            dept_json = dept_response.json()
        except Exception as e:
            print(f"[{dept_query}] ERROR parsing department JSON: {e}")
            browser.close()
            return

        # ---------------------------------------------------------
        # 2. Find the matching department in the API response
        # ---------------------------------------------------------
        all_depts = dept_json.get("data", [])
        print(f"[{dept_query}] API returned {len(all_depts)} departments.")

        target = None
        query_upper = dept_query.upper().strip()
        for d in all_depts:
            alias = (d.get("deptAliasName") or "").upper()
            name = (d.get("deptName") or "")
            if query_upper == alias or dept_query.lower() in name.lower():
                target = d
                break

        if not target:
            print(f"[{dept_query}] ERROR: No department matched '{dept_query}'.")
            print(f"[{dept_query}] Available departments:")
            for d in all_depts:
                print(f"    {d.get('deptAliasName')}  ->  {d.get('deptName')}")
            browser.close()
            return

        numeric_id = target["departmentId"]
        alias = target["deptAliasName"].upper()
        name = target["deptName"]
        print(f"[{dept_query}] Matched: {name} (numericId={numeric_id}, alias={alias})")

        # ---------------------------------------------------------
        # 3. Click the POW link for this department
        # ---------------------------------------------------------
        row = page.locator("tr", has_text=alias).first
        if row.count() == 0:
            print(f"[{dept_query}] ERROR: Row not found in table for alias '{alias}'.")
            browser.close()
            return

        pow_link = row.locator("a:has-text('POW')").first
        if pow_link.count() == 0:
            print(f"[{dept_query}] ERROR: POW link not found.")
            browser.close()
            return

        pow_link.click()
        page.wait_for_url("**/program-of-work?id=*", timeout=20000)
        time.sleep(3)

        dept_enc_id = parse_qs(urlparse(page.url).query).get("id", [None])[0]
        if not dept_enc_id:
            print(f"[{dept_query}] ERROR: Could not read encrypted ID from URL.")
            browser.close()
            return
        print(f"[{dept_query}] Dept EncID: {dept_enc_id[:20]}...")

        # ---------------------------------------------------------
        # 4. Fetch all committees, filter by NUMERIC departmentId
        # ---------------------------------------------------------
        print(f"[{dept_query}] Fetching committees...")
        comm_data = fetch_api(
            page,
            "https://standardsadmin.bis.gov.in/technical-committee//getWebsiteSectionalCommittee",
            "POST",
            {"departmentEncId": dept_enc_id}
        )

        if "error" in comm_data or not comm_data.get("data"):
            print(f"[{dept_query}] ERROR fetching committees: {comm_data}")
            browser.close()
            return

        all_committees = comm_data["data"]
        dept_committees = [c for c in all_committees if c.get("departmentId") == numeric_id]

        print(f"[{dept_query}] Filtered to {len(dept_committees)} committees "
              f"(out of {len(all_committees)} total).")

        if not dept_committees:
            print(f"[{dept_query}] ERROR: No committees matched numericId={numeric_id}.")
            browser.close()
            return

        result = {
            "department_name": name,
            "department_alias": alias,
            "department_id": numeric_id,
            "committees": []
        }

        # ---------------------------------------------------------
        # 5. Fetch standards for each committee
        # ---------------------------------------------------------
        for c in dept_committees:
            comm_num = c.get("committeeNumber", "")
            title = c.get("committeeName", "")
            comm_enc_id = c.get("committeeEncId", "")

            if str(comm_num).isdigit():
                code = f"{alias} {int(comm_num):02d}"
            else:
                code = f"{alias} {comm_num}"

            if not comm_enc_id:
                continue

            print(f"[{dept_query}]   Fetching standards for {code} - {title}...")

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
                print(f"[{dept_query}]     API error for {code}")
                continue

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
            print(f"[{dept_query}]     Extracted {len(standards)} standards.")
            time.sleep(0.3)

        # ---------------------------------------------------------
        # 6. Save inside the dept_comm folder
        # ---------------------------------------------------------
        output_file = os.path.join(OUTPUT_DIR, f"bis_{alias}_standards.json")
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

        total = sum(len(c["standards"]) for c in result["committees"])
        print(f"\n[{dept_query}] DONE. Saved {output_file} ({total} standards total).")
        browser.close()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python collect_catalogue.py <department_name> [--headless]")
        print("Examples:")
        print("  python collect_catalogue.py Ayush")
        print("  python collect_catalogue.py Chemical")
        print("  python collect_catalogue.py CED --headless")
        sys.exit(1)

    dept_query = sys.argv[1]
    headless = "--headless" in sys.argv
    scrape_department(dept_query, headless=headless)