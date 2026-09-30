"""
01_ingest_dept_standards.py

Ingests dept_comm/*.json into Memgraph as:
  Department  -[:HAS_COMMITTEE]->  Committee  -[:HAS_STANDARD]->  Standard
plus Group / SubGroup / SubSubGroup chain and REFERS_TO edges.

Idempotent — every write uses MERGE, so re-running is safe.

Usage:
    python 01_ingest_dept_standards.py
    python 01_ingest_dept_standards.py --file dept_comm/bis_AYD_standards.json
"""

import json
import glob
import argparse
import sys
from neo4j import GraphDatabase
from config import MEMGRAPH_URI, MEMGRAPH_AUTH, DEPT_JSON_DIR


# ---------------------------------------------------------------- writers
def _write_dept(tx, alias, name, dept_id):
    tx.run("""
        MERGE (d:Department {alias: $alias})
        SET d.name = $name, d.dept_id = $dept_id
    """, alias=alias, name=name, dept_id=dept_id)


def _write_committee(tx, dept_alias, c):
    tx.run("""
        MATCH (d:Department {alias: $alias})
        MERGE (c:Committee {code: $code})
        SET c.title = $title
        MERGE (d)-[:HAS_COMMITTEE]->(c)
    """, alias=dept_alias, code=c["code"], title=c["title"])


def _write_standard(tx, comm_code, std):
    tx.run("""
        MATCH (c:Committee {code: $code})
        MERGE (s:Standard {is_number: $is_no})
        SET s.title = $title
        MERGE (c)-[:HAS_STANDARD]->(s)
    """, code=comm_code, is_no=std["is_number"], title=std["title"])


def _write_classification(tx, is_number, cd):
    g  = cd.get("Group")
    sg = cd.get("Sub-Group")
    ss = cd.get("Sub Sub-Group")

    if g:
        tx.run("MERGE (:Group {name: $g})", g=g)
        tx.run("""
            MATCH (s:Standard {is_number: $is_no}), (g:Group {name: $g})
            MERGE (s)-[:IN_GROUP]->(g)
        """, is_no=is_number, g=g)

    if sg:
        tx.run("MERGE (:SubGroup {name: $sg})", sg=sg)
        tx.run("""
            MATCH (s:Standard {is_number: $is_no}), (sg:SubGroup {name: $sg})
            MERGE (s)-[:IN_SUBGROUP]->(sg)
        """, is_no=is_number, sg=sg)

        if g:
            tx.run("""
                MATCH (g:Group {name: $g}), (sg:SubGroup {name: $sg})
                MERGE (g)-[:HAS_SUBGROUP]->(sg)
            """, g=g, sg=sg)

    if ss:
        tx.run("MERGE (:SubSubGroup {name: $ss})", ss=ss)
        tx.run("""
            MATCH (s:Standard {is_number: $is_no}), (ss:SubSubGroup {name: $ss})
            MERGE (s)-[:IN_SUBSUBGROUP]->(ss)
        """, is_no=is_number, ss=ss)

        if sg:
            tx.run("""
                MATCH (sg:SubGroup {name: $sg}), (ss:SubSubGroup {name: $ss})
                MERGE (sg)-[:HAS_SUBSUBGROUP]->(ss)
            """, sg=sg, ss=ss)


def _write_referral(tx, src_is, ref):
    if not ref.get("is_number"):
        return
    tx.run("""
        MATCH (s:Standard {is_number: $src})
        MERGE (r:Standard {is_number: $ref})
        MERGE (s)-[e:REFERS_TO]->(r)
        SET e.reviewed_in = $ri, e.equivalent = $eq
    """, src=src_is, ref=ref["is_number"],
         ri=ref.get("reviewed_in"), eq=ref.get("equivalent"))


# ---------------------------------------------------------------- driver
def ingest_file(driver, path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    dept_alias = data["department_alias"]
    dept_name  = data["department_name"]
    dept_id    = data["department_id"]

    with driver.session() as s:
        s.execute_write(_write_dept, dept_alias, dept_name, dept_id)

        for comm in data["committees"]:
            s.execute_write(_write_committee, dept_alias, comm)

            for std in comm["standards"]:
                s.execute_write(_write_standard, comm["code"], std)
                s.execute_write(
                    _write_classification,
                    std["is_number"],
                    std.get("classification_details") or {}
                )
                for ref in std.get("standards_referred") or []:
                    s.execute_write(_write_referral, std["is_number"], ref)

    print(f"[{dept_alias}] OK — {len(data['committees'])} committees")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=None, help="Process a single dept JSON")
    args = ap.parse_args()

    driver = GraphDatabase.driver(MEMGRAPH_URI, auth=MEMGRAPH_AUTH)

    if args.file:
        files = [args.file]
    else:
        files = sorted(glob.glob(str(DEPT_JSON_DIR / "*.json")))

    if not files:
        print(f"No input files found in {DEPT_JSON_DIR}/")
        driver.close()
        sys.exit(1)

    for f in files:
        try:
            ingest_file(driver, f)
        except Exception as e:
            print(f"[FAIL] {f}: {e}")

    driver.close()
    print("Done.")


if __name__ == "__main__":
    main()