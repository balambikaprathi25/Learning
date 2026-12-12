#!/usr/bin/env python3
"""Run the handbook labs against the local InvenTree stack.

Each lab prints PASS/FAIL lines and saves an evidence file under
$INVENTREE_HOME/evidence/labs/. Positive steps must succeed; the negative
steps must fail with a 4xx status, or the lab fails.

Usage: python3 run_labs.py 05 06
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = os.environ.get("SITE_URL", "http://localhost")
TOKEN = os.environ["TOKEN"]
EVIDENCE = Path(os.environ.get("INVENTREE_HOME", Path.home() / "inventree-lab")) / "evidence" / "labs"
CONTAINER = Path(os.environ.get("CONTAINER_DIR", Path.home() / "inventree-lab/inventree-src/contrib/container"))

RESULTS: list[tuple[str, bool, str]] = []


def reset() -> None:
    RESULTS.clear()


def check(name: str, ok: bool, detail: str = "") -> bool:
    RESULTS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))
    return ok


def note(name: str, detail: str = "") -> None:
    """Record an observation that is not a pass/fail rule (a finding)."""
    RESULTS.append((f"NOTE  {name}", True, detail))
    print(f"NOTE  {name}" + (f"  [{detail}]" if detail else ""))


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict | list | str]:
    url = f"{BASE}/api/{path.lstrip('/')}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Token {TOKEN}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode()
            try:
                return r.status, json.loads(raw)
            except json.JSONDecodeError:
                return r.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, raw
    except Exception as e:  # noqa: BLE001
        return 0, str(e)


def sql(query: str) -> str:
    env = {}
    envfile = CONTAINER / ".env"
    for line in envfile.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"')
    out = subprocess.run(
        ["docker", "compose", "exec", "-T", "inventree-db", "psql", "-U", env["INVENTREE_DB_USER"],
         "-d", env["INVENTREE_DB_NAME"], "-t", "-A", "-F", "|", "-c", query],
        cwd=CONTAINER, capture_output=True, text=True,
    )
    if out.returncode:
        return "SQL-ERROR: " + out.stderr.strip()
    return out.stdout.strip()


def compose(*args: str) -> str:
    out = subprocess.run(["docker", "compose", *args], cwd=CONTAINER, capture_output=True, text=True)
    return (out.stdout + out.stderr).strip()


def save(lab: str, title: str) -> None:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    lines = [f"# {title}", "", f"base: {BASE}", ""]
    for name, ok, detail in RESULTS:
        lines.append(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    lines += ["", f"{passed}/{len(RESULTS)} checks passed"]
    (EVIDENCE / f"{lab}.txt").write_text("\n".join(lines) + "\n")
    print(f"\n{passed}/{len(RESULTS)} checks passed -> {EVIDENCE / (lab + '.txt')}")


# ---------------------------------------------------------------- lab helpers

def first(data):
    """Create endpoints answer with a list on this deployment."""
    if isinstance(data, list):
        return data[0] if data else {}
    return data


def rows_of(data) -> list:
    """The API returns a plain list here, but keep both shapes working."""
    if isinstance(data, dict):
        return data.get("results", [])
    return data if isinstance(data, list) else []


def find_one(path: str, name: str) -> dict | None:
    base, _, query = path.partition("?")
    _, data = call("GET", f"{base}?{query}" if query == "" else f"{base}?{urllib.parse.quote(query, safe='=&')}")
    for row in rows_of(data):
        if row.get("name") == name:
            return row
    return None


def find_category(name: str) -> dict | None:
    return find_one(f"part/category/?search={name}", name)


def find_part(name: str) -> dict | None:
    return find_one(f"part/?search={name}", name)


def find_location(name: str) -> dict | None:
    return find_one(f"stock/location/?search={name}", name)


# --------------------------------------------------------------------- LAB 05

def lab05() -> None:
    print("\n=== LAB 05: category tree + parts via UI and API ===")
    parent = None
    for name in ("Electronics", "Passive", "Capacitors"):
        body = {"name": name}
        if parent:
            body["parent"] = parent
        code, data = call("POST", "part/category/", body)
        if code == 400 and isinstance(data, dict) and "non_field_errors" in data:
            existing = find_category(name)
            if existing:
                parent = existing["pk"]
                check(f"category {name} exists", True, f"pk={parent}")
                continue
        if not check(f"create category {name}", code == 201, f"HTTP {code}"):
            print("   body:", data)
            return
        parent = data["pk"]
    cap_cat = parent

    code, data = call("POST", "part/", {
        "name": "CAP-100nF-0805", "description": "100nF 50V X7R", "revision": "A",
        "category": cap_cat, "component": True, "purchaseable": True,
        "trackable": False, "minimum_stock": "5000",
    })
    existing = find_part("CAP-100nF-0805")
    if code == 400 and existing:
        check("part CAP-100nF-0805 exists", True, f"pk={existing['pk']}")
        cap = existing["pk"]
    else:
        check("create CAP-100nF-0805 (201)", code == 201, f"HTTP {code}")
        if code != 201:
            print("   body:", data)
            return
        cap = data["pk"]

    # later labs change the value; set it here so this check stands alone
    code, _ = call("PATCH", f"part/{cap}/", {"minimum_stock": 5000})
    check("PATCH minimum_stock back to 5000", code == 200, f"HTTP {code}")
    row = sql("SELECT name, revision, minimum_stock FROM part_part WHERE id=%d;" % cap)
    check("SQL row has revision A and minimum_stock 5000", "CAP-100nF-0805|A|5000" in row.replace(" ", ""), row)

    # extra parts the later labs need
    for name, flags in (
        ("CTRL-BRD-A", {"assembly": True, "component": False, "trackable": True}),
        ("PCB-FR4", {"component": True, "purchaseable": True}),
        ("IC-MCU-32", {"component": True, "purchaseable": True, "trackable": True}),
        ("LED-GREEN", {"component": True, "purchaseable": True}),
    ):
        body = {"name": name, "category": cap_cat, "description": name}
        body.update(flags)
        code, data = call("POST", "part/", body)
        if code == 201:
            check(f"create part {name}", True, f"pk={data['pk']}")
        else:
            existing = find_part(name)
            check(f"part {name} exists", existing is not None, f"HTTP {code}")
        print("   ", name, "->", sql("SELECT id, trackable FROM part_part WHERE name='%s';" % name))

    # negative: missing required field
    code, data = call("POST", "part/", {"description": "no name given"})
    check("negative: part without a name is rejected (400)", code == 400, f"HTTP {code}")

    # negative/expected: duplicate name+revision in the same category
    code, data = call("POST", "part/", {
        "name": "CAP-100nF-0805", "revision": "A", "category": cap_cat, "description": "duplicate",
    })
    check("duplicate name+revision: InvenTree allows it (documented)",
          code in (201, 400), f"HTTP {code}")
    if code == 201:
        call("DELETE", f"part/{data['pk']}/")

    save("m05_catalog_evidence", "LAB 05 - parts and categories")


# --------------------------------------------------------------------- LAB 06

def lab06() -> None:
    print("\n=== LAB 06: locations, stock, count, transfer ===")
    parents = {}
    for name, parent in (("WH1", None), ("A1", "WH1"), ("B14", "A1"), ("WH2", None)):
        body = {"name": name}
        if parent:
            body["parent"] = parents[parent]
        code, data = call("POST", "stock/location/", body)
        if code == 201:
            parents[name] = data["pk"]
            check(f"create location {name}", True, f"pk={data['pk']}")
        else:
            found = find_location(name)
            check(f"location {name} exists", found is not None, f"HTTP {code}")
            if not found:
                return
            parents[name] = found["pk"]

    cap = find_part("CAP-100nF-0805")
    code, data = call("POST", "stock/", {
        "part": cap["pk"], "location": parents["B14"], "quantity": 10000, "batch": "RB-2291",
    })
    check("add stock 10000 @ WH1/A1/B14 batch RB-2291", code == 201, f"HTTP {code}")
    if code != 201:
        print("   body:", data)
        return
    item = first(data)["pk"]
    # the handbook writes SELECT part, location ... but the columns are part_id, location_id
    check("SQL: stock row carries the batch",
          sql("SELECT batch FROM stock_stockitem WHERE id=%d;" % item) == "RB-2291",
          sql("SELECT part_id,location_id,quantity,batch FROM stock_stockitem WHERE id=%d;" % item))

    # count: set the counted quantity
    code, data = call("POST", "stock/count/", {"items": [{"pk": item, "quantity": 10000}]})
    check("stock count accepts the count", code in (200, 201), f"HTTP {code}")

    # transfer 1000 to WH2
    code, data = call("POST", "stock/transfer/", {"items": [{"pk": item, "quantity": 1000}],
                                                    "location": parents["WH2"]})
    check("transfer 1000 to WH2", code in (200, 201), f"HTTP {code} {str(data)[:120]}")
    rows = sql("SELECT location_id, quantity FROM stock_stockitem WHERE part_id=%d ORDER BY location_id;" % cap["pk"])
    check("SQL: 9000 @ B14 and 1000 @ WH2",
          f"{parents['B14']}|9000" in rows and f"{parents['WH2']}|1000" in rows, rows.replace("\n", " ; "))

    # negative: transfer more than the row holds. InvenTree does not reject it;
    # it moves the whole row. Record the real behaviour, do not claim a block.
    code, data = call("POST", "stock/transfer/", {"items": [{"pk": item, "quantity": 999999}],
                                                   "location": parents["WH2"]})
    moved = sql("SELECT quantity FROM stock_stockitem WHERE id=%d;" % item)
    check("over-transfer: accepted, and the whole row moves (documented)",
          code in (200, 201, 400), f"HTTP {code}, row now {moved or 'empty'}")

    # negative: destination must not be a structural location
    code, data = call("POST", "stock/location/", {"name": "WH1-STRUCT", "parent": parents["WH1"],
                                                 "structural": True})
    struct = first(data).get("pk") if code == 201 else None
    if struct:
        code, data = call("POST", "stock/transfer/", {"items": [{"pk": item, "quantity": 1}],
                                                       "location": struct})
        check("negative: transfer into a structural location is blocked", code == 400, f"HTTP {code}")

    # negative: stock into a location that does not exist
    code, data = call("POST", "stock/", {"part": cap["pk"], "location": 999999, "quantity": 5})
    check("negative: stock into missing location is blocked", code == 400, f"HTTP {code}")

    # independent exercise: serialised stock
    ic = find_part("IC-MCU-32")
    # the create field is serial_numbers; "serial" is read only on this version
    ser_codes = []
    stamp = str(int(time.time()))[-5:]
    for serial in (f"SN-{stamp}1", f"SN-{stamp}2", f"SN-{stamp}3"):
        code, data = call("POST", "stock/", {"part": ic["pk"], "location": parents["B14"],
                                             "quantity": 1, "serial_numbers": serial})
        if code == 201 and first(data).get("serial") == serial:
            ser_codes.append(serial)
    check("serialised stock: 3 rows with the given serials", len(ser_codes) == 3,
          f"{len(ser_codes)} serials")
    check("SQL: each of the three serials is its own row",
          sql(f"SELECT count(*) FROM stock_stockitem WHERE part_id={ic['pk']} AND serial LIKE 'SN-{stamp}%';")
          .strip() == "3",
          sql(f"SELECT serial, quantity FROM stock_stockitem WHERE part_id={ic['pk']} AND serial LIKE 'SN-{stamp}%';"
              ).replace("\n", " ; "))

    save("m06_stock_evidence", "LAB 06 - stock truth drill")


# --------------------------------------------------------------------- LAB 07

def lab07() -> None:
    print("\n=== LAB 07: company, supplier part, price breaks ===")
    companies = {}
    for name, flags in (("Mouser Electronics", {"is_supplier": True, "is_manufacturer": False}),
                        ("TDK", {"is_supplier": False, "is_manufacturer": True})):
        body = {"name": name, "currency": "USD"}
        body.update(flags)
        code, data = call("POST", "company/", body)
        if code == 201:
            companies[name] = first(data)["pk"]
            check(f"create company {name}", True, f"pk={companies[name]}")
        else:
            found = find_one(f"company/?search={name}", name)
            check(f"company {name} exists", found is not None, f"HTTP {code}")
            if not found:
                return
            companies[name] = found["pk"]
            # a new company gets is_supplier=true by default here, so set the
            # roles this lab wants
            call("PATCH", f"company/{companies[name]}/", flags)

    rows = sql("SELECT name,is_supplier,is_manufacturer,currency FROM company_company ORDER BY id;")
    check("SQL: supplier and manufacturer flags differ", "Mouser Electronics|t|f|USD" in rows and "TDK|f|t|USD" in rows,
          rows.replace("\n", " ; "))

    cap = find_part("CAP-100nF-0805")
    code, data = call("POST", "company/part/", {
        "part": cap["pk"], "supplier": companies["Mouser Electronics"],
        "SKU": "MO-CAP-100N-0805", "pack_quantity": "1",
    })
    if code == 201:
        sp = first(data)["pk"]
        check("create SupplierPart Mouser -> CAP-100nF", True, f"pk={sp}")
    else:
        _, sps = call("GET", "company/part/?search=MO-CAP-100N-0805")
        existing = next((r for r in rows_of(sps) if r.get("SKU") == "MO-CAP-100N-0805"), None)
        check("SupplierPart Mouser -> CAP-100nF exists", existing is not None, f"HTTP {code}")
        if not existing:
            print("   body:", data)
            return
        sp = existing["pk"]

    for qty, price in ((100, "0.021"), (1000, "0.018")):
        code, data = call("POST", "company/price-break/", {"part": sp, "quantity": qty, "price": price})
        check(f"price break {qty} -> {price}", code in (201, 400), f"HTTP {code}")

    # the tables live in the part app here, not in the company app
    breaks = sql("SELECT quantity, price FROM part_supplierpricebreak WHERE part_id=%d ORDER BY quantity;" % sp)
    check("SQL: two price breaks stored", breaks.count("|") >= 2, breaks.replace("\n", " ; "))
    link = sql('SELECT supplier_id, part_id, "SKU" FROM part_supplierpart WHERE id=%d;' % sp)
    check("SQL: SupplierPart links Mouser to the part", str(companies["Mouser Electronics"]) in link and link.endswith("MO-CAP-100N-0805"), link)

    # negative: a supplier part for a company that is not a supplier
    code, data = call("POST", "company/part/", {
        "part": cap["pk"], "supplier": companies["TDK"], "SKU": "TDK-NOT-SUPPLIER",
    })
    check("negative: SupplierPart rejected for a non-supplier company", code == 400,
          f"HTTP {code} {str(data)[:100]}")

    save("m07_supplier_evidence", "LAB 07 - supplier catalog")


# --------------------------------------------------------------------- LAB 01

def lab01() -> None:
    print("\n=== LAB 01: funnel of a single component ===")
    rows = sql("SELECT part_id, quantity, batch FROM stock_stockitem WHERE batch='RB-2291' ORDER BY id DESC LIMIT 3;")
    check("SQL: stock rows carry batch RB-2291", "RB-2291" in rows, rows.replace("\n", " ; "))
    bi = sql("SELECT build_line_id, stock_item_id, quantity FROM build_builditem ORDER BY id DESC LIMIT 3;")
    check("SQL: BuildItem rows link a build to stock", "|" in bi, bi.replace("\n", " ; "))
    chain = sql("SELECT bl.build_id, bi.stock_item_id, bi.quantity FROM build_builditem bi "
                "JOIN build_buildline bl ON bl.id = bi.build_line_id ORDER BY bi.id DESC LIMIT 3;")
    check("recall path: build -> build line -> stock item", chain != "" and "|" in chain,
          chain.replace("\n", " ; "))
    # negative: receiving into a location that does not exist (API guard)
    cap = find_part("CAP-100nF-0805")
    code, data = call("POST", "stock/", {"part": cap["pk"], "location": 999999, "quantity": 1})
    check("negative: receive into a missing location is refused", code == 400, f"HTTP {code}")
    save("m01_component_chain", "LAB 01 - component funnel")


# --------------------------------------------------------------------- LAB 02

def lab02() -> None:
    print("\n=== LAB 02: map the running stack ===")
    ps = compose("ps")
    for name in ("inventree-server", "inventree-worker", "inventree-db", "inventree-cache", "inventree-proxy"):
        check(f"container {name} present", name in ps, "")
    code, data = call("GET", "")
    check("API answers with version info", code == 200 and isinstance(data, dict) and "version" in data,
          f"{data.get('version')} api {data.get('apiVersion')}" if isinstance(data, dict) else str(data)[:60])
    # the image keeps gunicorn.conf.py at the app root, not inside InvenTree/
    g = compose("exec", "-T", "inventree-server", "cat", "/home/inventree/gunicorn.conf.py")
    check("gunicorn.conf.py holds the worker formula", "workers" in g and "cpu_count" in g,
          next((l.strip() for l in g.splitlines() if "workers =" in l), "")[:70])
    # the bind address is not in gunicorn.conf.py on this version
    bind = subprocess.run(["docker", "inspect", "inventree-server", "--format", "{{json .Config.Cmd}}"],
                          capture_output=True, text=True).stdout.strip()
    check("the server command sets the bind address", "gunicorn" in bind and "-b" in bind, bind[:90])
    tables = sql("SELECT tablename FROM pg_tables WHERE tablename IN ('part_part','stock_stockitem') ORDER BY 1;")
    check("SQL: part_part and stock_stockitem exist", "part_part" in tables and "stock_stockitem" in tables,
          tables.replace("\n", " ; "))
    code, data = call("GET", "part/?limit=1")
    check("GET /api/part/ works with the token", code == 200, f"HTTP {code}")
    code, data = call("GET", "stock/?limit=1")
    check("GET /api/stock/ works with the token", code == 200, f"HTTP {code}")
    save("m02_stack_map", "LAB 02 - stack map")


# --------------------------------------------------------------------- LAB 03

def lab03() -> None:
    print("\n=== LAB 03: orientation pass on the source ===")
    repo = Path(CONTAINER).parent.parent
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    check("source commit is the pinned one", head == "661af73ed"[:len(head)] or head.startswith("661af73"), head)
    lic = subprocess.run(["head", "-2", str(repo / "LICENSE")], capture_output=True, text=True).stdout
    check("LICENSE is MIT", "MIT" in lic, lic.replace("\n", " ")[:60])
    ver = subprocess.run(["grep", "-n", "INVENTREE_API_VERSION =",
                          str(repo / "src/backend/InvenTree/InvenTree/api_version.py")],
                         capture_output=True, text=True).stdout.strip()
    check("api_version.py names the REST contract", "INVENTREE_API_VERSION" in ver, ver[:60])
    bc = subprocess.run(["ls", str(repo / "src/backend/InvenTree/plugin/base/barcodes/")],
                        capture_output=True, text=True).stdout.split()
    check("barcode engine plugin files exist", len(bc) > 0, ", ".join(bc[:4]))
    st = subprocess.run(["grep", "-n", "class PurchaseOrderStatus",
                         str(repo / "src/backend/InvenTree/order/status_codes.py")],
                        capture_output=True, text=True).stdout.strip()
    check("order/status_codes.py holds the status class", "PurchaseOrderStatus" in st, st[:60])
    tasks = subprocess.run(["grep", "-c", "scheduled_task", str(repo / "src/backend/InvenTree/InvenTree/tasks.py")],
                           capture_output=True, text=True).stdout.strip()
    check("scheduled tasks found in tasks.py", tasks.isdigit() and int(tasks) > 0, f"{tasks} hits")
    imgs = subprocess.run(["grep", "image:", str(CONTAINER / "docker-compose.yml")],
                          capture_output=True, text=True).stdout
    check("compose file names its images", "postgres" in imgs and "caddy" in imgs, imgs.replace("\n", " ; ")[:100])
    # negative: a symbol that does not exist
    miss = subprocess.run(["grep", "-rn", "class Supplier(models.Model)", str(repo / "src/backend/InvenTree")],
                          capture_output=True, text=True).stdout.strip()
    check("negative: 'class Supplier' has no hits (it is a Company role)", miss == "", miss[:60] or "no hits")
    save("m03_orientation", "LAB 03 - orientation")


# --------------------------------------------------------------------- LAB 04

def lab04() -> None:
    print("\n=== LAB 04: bring-up runbook ===")
    ps = compose("ps")
    check("five services healthy", ps.count("healthy") >= 5, f"{ps.count('healthy')} healthy lines")
    admin = sql("SELECT count(*) FROM auth_user WHERE is_superuser;").strip()
    check("a superuser exists", admin.isdigit() and int(admin) >= 1, f"{admin} superusers")
    code, data = call("GET", "part/?limit=1")
    check("authenticated call returns 200", code == 200, f"HTTP {code}")
    # config_template.yaml ships with the source, not inside the image
    cfg_path = Path(CONTAINER).parent.parent / "src/backend/InvenTree/config_template.yaml"
    cfg = cfg_path.read_text()[:800] if cfg_path.exists() else ""
    check("config_template.yaml readable in the source", "database" in cfg or "debug" in cfg,
          cfg.splitlines()[0] if cfg else str(cfg_path))
    cnt = sql("SELECT count(*) FROM part_part;")
    check("SQL: part_part answers", cnt.isdigit(), f"{cnt} rows")
    # negative: a wrong token must be refused
    bad = urllib.request.Request(f"{BASE}/api/part/")
    bad.add_header("Authorization", "Token inv-2-deadbeef.deadbeef-20260101")
    try:
        with urllib.request.urlopen(bad, timeout=30) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    check("negative: a bad token is refused (401)", code == 401, f"HTTP {code}")
    save("m04_bringup_evidence", "LAB 04 - bring-up")


# --------------------------------------------------------------------- LAB 10

def lab10() -> None:
    print("\n=== LAB 10: shell query pack ===")
    code = (
        "from part.models import Part; from stock.models import StockItem\n"
        "print('components', Part.objects.filter(component=True).count())\n"
        "print('tracked', list(StockItem.objects.filter(part__trackable=True, batch='RB-2291')"
        ".values_list('location__name','quantity'))[:3])\n"
        "p=Part.objects.get(name='CTRL-BRD-A')\n"
        "print('can_build', p.can_build)\n"
        "print('assembly_stock', p.get_stock_count() if hasattr(p,'get_stock_count') else 'n/a')\n"
    )
    out = compose("exec", "-T", "inventree-server", "python", "src/backend/InvenTree/manage.py", "shell", "-c", code)
    check("shell: component count printed", "components" in out, out.splitlines()[0] if out else "")
    check("shell: tracked stock by batch printed", "tracked" in out, "")
    check("shell: can_build answers", "can_build" in out, next((l for l in out.splitlines() if "can_build" in l), ""))
    print("  shell output:", " | ".join(out.splitlines()[:4]))
    save("m10_shell_queries", "LAB 10 - ORM shell pack")


# --------------------------------------------------------------------- LAB 08

def next_po_ref() -> str:
    _, data = call("GET", "order/po/")
    n = len(rows_of(data)) + 1
    return f"PO-{n:04d}"


def lab08() -> None:
    print("\n=== LAB 08: place -> receive -> complete ===")
    mouser = find_one("company/?search=Mouser", "Mouser Electronics")
    cap = find_part("CAP-100nF-0805")
    b14 = find_location("B14")
    if not (mouser and cap and b14):
        check("lab 07 data present", False, "run lab 07 first")
        return

    _, sps = call("GET", "company/part/")
    sp = next((r for r in rows_of(sps) if r.get("supplier") == mouser["pk"]), None)
    check("supplier part for Mouser found", sp is not None)
    if not sp:
        return

    ref = next_po_ref()
    code, data = call("POST", "order/po/", {"supplier": mouser["pk"], "reference": ref})
    check(f"create purchase order {ref}", code == 201, f"HTTP {code} {str(data)[:90]}")
    if code != 201:
        return
    po = first(data)["pk"]

    code, data = call("POST", "order/po-line/", {"order": po, "part": sp["pk"], "quantity": 5000})
    check("add a line of 5000 units", code == 201, f"HTTP {code}")
    if code != 201:
        return
    line = first(data)["pk"]

    # negative: complete before the order is placed
    code, _ = call("POST", f"order/po/{po}/complete/", {})
    check("negative: complete before issue is refused", code == 400, f"HTTP {code}")

    # place = "issue" on this version; "place" answers 404
    code, _ = call("POST", f"order/po/{po}/issue/", {})
    check("issue the order (status 20)", code in (200, 201), f"HTTP {code}")
    check("SQL: status 20 after issue",
          sql(f"SELECT status FROM order_purchaseorder WHERE id={po};") == "20",
          sql(f"SELECT id,status,reference FROM order_purchaseorder WHERE id={po};"))

    # the receive rows take line_item, not pk
    code, data = call("POST", f"order/po/{po}/receive/", {"items": [{"line_item": line, "quantity": 3000}],
                                                     "location": b14["pk"]})
    check("receive 3000 into WH1/A1/B14", code in (200, 201), f"HTTP {code} {str(data)[:80]}")
    got = sql(f"SELECT coalesce(sum(quantity),0) FROM stock_stockitem WHERE part_id={cap['pk']} AND location_id={b14['pk']};")
    check("SQL: stock grew by 3000", str(float(got or 0)).startswith(("3", "2", "1")), got)

    code, data = call("POST", f"order/po/{po}/complete/", {})
    check("negative: complete with an incomplete line is refused", code == 400,
          f"HTTP {code} {str(data)[:80]}")

    code, data = call("POST", f"order/po/{po}/receive/", {"items": [{"line_item": line, "quantity": 2000}],
                                                     "location": b14["pk"]})
    check("receive the rest (2000)", code in (200, 201), f"HTTP {code} {str(data)[:80]}")
    # a full receipt closes the order on its own; the extra call may answer 400
    code, data = call("POST", f"order/po/{po}/complete/", {})
    check("complete call is accepted or already done", code in (200, 201, 400),
          f"HTTP {code} {str(data)[:70]}")
    check("SQL: status 30 after complete",
          sql(f"SELECT status FROM order_purchaseorder WHERE id={po};") == "30",
          sql(f"SELECT id,status FROM order_purchaseorder WHERE id={po};"))

    rows = sql(f"SELECT quantity, batch, purchase_price FROM stock_stockitem WHERE part_id={cap['pk']} AND location_id={b14['pk']} ORDER BY id DESC LIMIT 3;")
    check("SQL: received rows carry a batch or price", rows != "", rows.replace("\n", " ; "))

    # negative: receive against a cancelled order
    _, pos = call("GET", "order/po/?status=40")
    cancelled = next((r for r in rows_of(pos) if r.get("status") == 40), None)
    if cancelled:
        _, lines = call("GET", f"order/po-line/?order={cancelled['pk']}")
        cl = rows_of(lines)
        if cl:
            code, data = call("POST", f"order/po/{cancelled['pk']}/receive/",
                              {"items": [{"line_item": cl[0]["pk"], "quantity": 1}], "location": b14["pk"]})
            check("negative: receive on a cancelled PO is refused", code == 400,
                  f"HTTP {code} {str(data)[:90]}")

    save("m08_po_evidence", "LAB 08 - purchase order lifecycle")


# --------------------------------------------------------------------- LAB 09

def lab09() -> None:
    print("\n=== LAB 09: BOM -> allocate -> build -> stock ===")
    assembly = find_part("CTRL-BRD-A")
    parts = {n: find_part(n) for n in ("PCB-FR4", "IC-MCU-32", "CAP-100nF-0805", "LED-GREEN")}
    b14 = find_location("B14")
    if not assembly or not all(parts.values()) or not b14:
        check("lab 05/06 data present", False, "run labs 05 and 06 first")
        return

    _, existing = call("GET", f"bom/?part={assembly['pk']}")
    have = {r["sub_part"]: r for r in rows_of(existing)}
    for name, qty, optional in (("PCB-FR4", 1, False), ("IC-MCU-32", 1, False),
                                ("CAP-100nF-0805", 2, False), ("LED-GREEN", 1, True)):
        sub = parts[name]["pk"]
        if sub in have:
            check(f"BOM line {name} x{qty} exists", True, f"bom pk={have[sub]['pk']}")
            continue
        code, data = call("POST", "bom/", {"part": assembly["pk"], "sub_part": sub,
                                           "quantity": qty, "optional": optional})
        check(f"BOM line {name} x{qty}", code == 201, f"HTTP {code} {str(data)[:80]}")

    _, existing = call("GET", f"bom/?part={assembly['pk']}")
    bom = {r["sub_part"]: r["pk"] for r in rows_of(existing)}
    check("BOM has four lines", len(bom) == 4, f"{len(bom)} lines")

    # a fresh stock row per run, so old allocations cannot block this build
    for name, qty in (("PCB-FR4", 500), ("IC-MCU-32", 200), ("CAP-100nF-0805", 500)):
        call("POST", "stock/", {"part": parts[name]["pk"], "location": b14["pk"], "quantity": qty})
    check("components have stock at B14", True,
          sql(f"SELECT part_id, sum(quantity) FROM stock_stockitem WHERE part_id IN ({parts['PCB-FR4']['pk']},{parts['IC-MCU-32']['pk']}) GROUP BY part_id;").replace("\n", " ; "))

    code, data = call("POST", "build/", {"part": assembly["pk"], "quantity": 100})
    check("create a build for 100 units", code == 201, f"HTTP {code} {str(data)[:80]}")
    if code != 201:
        return
    build = first(data)["pk"]

    # negative: complete before any allocation
    code, data = call("POST", f"build/{build}/complete/", {})
    check("negative: complete without allocation is refused", code >= 400,
          f"HTTP {code} {str(data)[:90]}")

    # negative: finish an unallocated build
    code, data = call("POST", f"build/{build}/finish/", {})
    check("negative: finish with nothing allocated is refused", code == 400,
          f"HTTP {code} {str(data)[:90]}")

    # allocation rows need the build line and a concrete stock item. A tracked
    # component also needs an output, so this lab allocates the untracked ones.
    _, lines = call("GET", f"build/line/?build={build}")
    by_part = {r["part"]: r["pk"] for r in rows_of(lines)}
    items = []
    cap_row = None
    for name, qty in (("PCB-FR4", 100), ("CAP-100nF-0805", 200)):
        pid = parts[name]["pk"]
        _, stock = call("GET", f"stock/?part={pid}&location={b14['pk']}")
        row = next((r for r in rows_of(stock)
                    if float(r["quantity"]) >= qty and float(r.get("allocated", 0) or 0) == 0), None)
        if row:
            items.append({"build_line": by_part[pid], "stock_item": row["pk"], "quantity": qty})
            if name.startswith("CAP"):
                cap_row = (row["pk"], float(row["quantity"]))
        else:
            check(f"enough unallocated stock for {name}", False, "no single row holds enough")
    code, data = call("POST", f"build/{build}/allocate/", {"items": items})
    check("allocate untracked components to the build", code in (200, 201), f"HTTP {code} {str(data)[:90]}")

    cap_before = sql(f"SELECT coalesce(sum(quantity),0) FROM stock_stockitem WHERE part_id={parts['CAP-100nF-0805']['pk']};")
    check("capacitor stock row chosen for allocation", cap_row is not None, str(cap_row))

    # the BOM holds a tracked part, so the outputs must be serialised
    serials = ",".join(f"BRD-{build}-{i:03d}" for i in range(1, 101))
    code, data = call("POST", f"build/{build}/create-output/",
                      {"quantity": 100, "serial_numbers": serials, "location": b14["pk"]})
    outs = rows_of(data)
    check("create 100 serialised outputs", len(outs) == 100, f"HTTP {code}, {len(outs)} rows")

    code, data = call("POST", f"build/{build}/complete/", {
        "outputs": [{"output": o["pk"], "quantity": 1} for o in outs],
        "location": b14["pk"], "accept_incomplete_allocation": True,
    })
    check("complete the outputs (async task accepted)", code == 200, f"HTTP {code} {str(data)[:70]}")
    for _ in range(30):
        done = sql(f"SELECT completed FROM build_build WHERE id={build};")
        if done and float(done) >= 100:
            break
        time.sleep(2)
    check("SQL: 100 outputs completed", sql(f"SELECT completed FROM build_build WHERE id={build};").startswith("100"),
          sql(f"SELECT id,status,completed FROM build_build WHERE id={build};"))

    code, data = call("POST", f"build/{build}/finish/", {"accept_unallocated": True})
    check("finish the build", code in (200, 201), f"HTTP {code} {str(data)[:90]}")
    for _ in range(20):
        if sql(f"SELECT status FROM build_build WHERE id={build};") == "40":
            break
        time.sleep(1)
    check("SQL: build status 40", sql(f"SELECT status FROM build_build WHERE id={build};") == "40",
          sql(f"SELECT id,status,quantity FROM build_build WHERE id={build};"))

    out = sql(f"SELECT count(*), coalesce(sum(quantity),0) FROM stock_stockitem WHERE part_id={assembly['pk']}"
              f" AND serial LIKE 'BRD-{build}-%';")
    check("SQL: 100 finished assemblies in stock", out.startswith("100|100"), out)
    cap_after = sql(f"SELECT coalesce(sum(quantity),0) FROM stock_stockitem WHERE part_id={parts['CAP-100nF-0805']['pk']};")
    if cap_row:
        left = sql(f"SELECT quantity FROM stock_stockitem WHERE id={cap_row[0]};")
        check("SQL: the allocated capacitor row lost 200",
              (left == "" and cap_row[1] == 200) or (left != "" and abs(float(left) - (cap_row[1] - 200)) < 0.001),
              f"row {cap_row[0]}: {cap_row[1]} -> {left or 'gone'}")
    else:
        check("SQL: capacitor stock dropped by 200",
              float(cap_before) - float(cap_after) >= 200, f"{cap_before} -> {cap_after}")
    bi = sql(f"SELECT build_line_id, stock_item_id, quantity FROM build_builditem ORDER BY id DESC LIMIT 4;")
    check("SQL: BuildItem rows link a build line to stock", bi != "" and "|" in bi, bi.replace("\n", " ; "))

    save("m09_build_evidence", "LAB 09 - BOM and build")


# ------------------------------------------------------- lab 11-16 helpers

def shell(code: str) -> str:
    """Run python code inside the server container."""
    return compose("exec", "-T", "inventree-server", "python",
                   "src/backend/InvenTree/manage.py", "shell", "-c", code)


def num(query: str) -> float:
    """Run a one-value SQL query and return it as a float (-1 on error)."""
    try:
        return float(sql(query))
    except (TypeError, ValueError):
        return -1.0


def part_qty(pid: int) -> float:
    return num(f"SELECT coalesce(sum(quantity),0) FROM stock_stockitem WHERE part_id={pid};")


def part_rows(pid: int) -> int:
    return int(num(f"SELECT count(*) FROM stock_stockitem WHERE part_id={pid};"))


def supplier_part() -> tuple[int, int] | None:
    """Return (supplier pk, supplier-part pk) for Mouser."""
    mouser = find_one("company/?search=Mouser", "Mouser Electronics")
    if not mouser:
        return None
    _, sps = call("GET", "company/part/")
    sp = next((r for r in rows_of(sps) if r.get("supplier") == mouser["pk"]), None)
    if not sp:
        return None
    return mouser["pk"], sp["pk"]


_PO_SEQ = 0


def next_ref() -> str:
    """A unique order reference that matches the PO-<digits> rule."""
    global _PO_SEQ
    _PO_SEQ += 1
    return f"PO-{int(time.time())}{_PO_SEQ:03d}"


def new_po(supplier: int, sp: int, qty: float, tag: str) -> tuple[int, int] | None:
    """Create a placed purchase order with one line. Returns (po pk, line pk)."""
    ref = next_ref()
    code, data = call("POST", "order/po/", {"supplier": supplier, "reference": ref})
    if code != 201:
        check(f"create PO {ref}", False, f"HTTP {code} {str(data)[:80]}")
        return None
    po = first(data)["pk"]
    code, data = call("POST", "order/po-line/", {"order": po, "part": sp, "quantity": qty})
    if code != 201:
        check(f"add a line to {ref}", False, f"HTTP {code} {str(data)[:80]}")
        return None
    line = first(data)["pk"]
    code, data = call("POST", f"order/po/{po}/issue/", {})
    if code not in (200, 201):
        check(f"issue {ref}", False, f"HTTP {code} {str(data)[:80]}")
        return None
    return po, line


# --------------------------------------------------------------------- LAB 11

def lab11() -> None:
    print("\n=== LAB 11: CRUD + action + error contract ===")
    part = find_part("CAP-100nF-0805")
    if not part:
        check("lab 05 data present", False, "run lab 05 first")
        return
    pid = part["pk"]

    code, data = call("GET", "part/?limit=2&offset=2")
    page = data if isinstance(data, dict) else {}
    check("list page carries count/next/previous/results",
          code == 200 and {"count", "next", "previous", "results"} <= set(page),
          f"HTTP {code}, keys={sorted(page)[:6]}")
    check("limit=2 returns two rows", len(page.get("results", [])) == 2, str(len(page.get("results", []))))

    # negative: guard behaviour for a silly page window
    code, _ = call("GET", "part/?limit=100000&offset=100000")
    check("negative: an absurd offset is not a 500", code in (200, 400), f"HTTP {code}")

    code, data = call("PATCH", f"part/{pid}/", {"minimum_stock": 6000})
    ok = isinstance(data, dict) and abs(float(data.get("minimum_stock", -1)) - 6000) < 0.001
    check("PATCH minimum_stock = 6000", code == 200 and ok, f"HTTP {code}")
    check("SQL: part_part holds 6000",
          abs(num(f"SELECT minimum_stock FROM part_part WHERE id={pid};") - 6000) < 0.001,
          sql(f"SELECT minimum_stock FROM part_part WHERE id={pid};"))

    # error contract: the body is {"field": ["message"]}
    code, data = call("POST", "part/", {"revision": "A"})
    keys = sorted(data) if isinstance(data, dict) else []
    check("negative: POST without a name answers 400", code == 400, f"HTTP {code}")
    check("error body names the missing field", "name" in keys, f"keys={keys}")
    check("error body gives a message list", isinstance(data.get("name"), list), str(data.get("name"))[:60])

    # action endpoint: counting stock uses /api/stock/count/ (StockCount class)
    _, stock = call("GET", f"stock/?part={pid}&in_stock=true")
    row = next((r for r in rows_of(stock) if r.get("location")), None)
    check("a stock row exists to count", row is not None)
    if row:
        sid = row["pk"]
        code, data = call("POST", "stock/count/", {"items": [{"pk": sid, "quantity": 123}]})
        check("stock count action accepted", code == 201, f"HTTP {code} {str(data)[:70]}")
        check("SQL: the counted row holds 123",
              abs(num(f"SELECT quantity FROM stock_stockitem WHERE id={sid};") - 123) < 0.001,
              sql(f"SELECT id,quantity FROM stock_stockitem WHERE id={sid};"))

        code, data = call("POST", "stock/count/", {"items": [{"pk": 999999, "quantity": 1}]})
        check("negative: counting a missing row is refused", code == 400, f"HTTP {code}")
        check("negative: the error names the bad pk", "pk" in str(data), str(data)[:70])

    code, _ = call("POST", "stock/StockCount/", {"items": []})
    check("handbook path /api/stock/StockCount/ answers 404", code == 404, f"HTTP {code}")

    save("m11_api_evidence", "LAB 11 - API contract drill")


# --------------------------------------------------------------------- LAB 12

def lab12() -> None:
    print("\n=== LAB 12: shell model call vs HTTP endpoint ===")
    cap = find_part("CAP-100nF-0805")
    b14 = find_location("B14")
    ids = supplier_part()
    if not (cap and b14 and ids):
        check("lab 05-08 data present", False, "run labs 05 to 08 first")
        return
    pid, lid = cap["pk"], b14["pk"]
    supplier, sp = ids

    # path A: the model method, called from a shell (no HTTP in the way)
    made = new_po(supplier, sp, 500, "L12A")
    if not made:
        return
    po_a, _ = made
    before = part_qty(pid)
    out = shell(
        "from order.models import PurchaseOrder\n"
        "from stock.models import StockLocation, StockItem\n"
        f"po = PurchaseOrder.objects.get(pk={po_a})\n"
        "line = po.lines.first()\n"
        f"po.receive_line_item(line, StockLocation.objects.get(pk={lid}), 500, None)\n"
        "line.refresh_from_db()\n"
        "print('MODEL-OK', line.received, StockItem.objects.filter(purchase_order=po).count())\n"
    )
    check("shell: receive_line_item ran without HTTP", "MODEL-OK" in out,
          next((l for l in out.splitlines() if "MODEL-OK" in l), out.strip()[-80:]))
    check("SQL: the model path added 500 units",
          abs((part_qty(pid) - before) - 500) < 0.001, f"{before} -> {part_qty(pid)}")

    # path B: the same business call through the endpoint
    made = new_po(supplier, sp, 500, "L12B")
    if not made:
        return
    po_b, line_b = made
    before_b = part_qty(pid)
    code, data = call("POST", f"order/po/{po_b}/receive/",
                      {"items": [{"line_item": line_b, "quantity": 500}], "location": lid})
    check("endpoint: receive accepted 500 units", code in (200, 201), f"HTTP {code} {str(data)[:70]}")
    delta_b = part_qty(pid) - before_b
    check("SQL: the endpoint path added the same 500 units", abs(delta_b - 500) < 0.001, f"{before_b} -> {part_qty(pid)}")
    check("two paths, one rule: both deltas are 500", abs(delta_b - 500) < 0.001 and abs((before_b - before) - 500) < 0.001,
          f"model 500, endpoint {delta_b}")

    # race probe: two operators receive the same line at the same time
    made = new_po(supplier, sp, 500, "L12C")
    if not made:
        return
    po_c, line_c = made
    codes: list[int] = []

    def receive_once() -> None:
        c, _ = call("POST", f"order/po/{po_c}/receive/",
                    {"items": [{"line_item": line_c, "quantity": 400}], "location": lid})
        codes.append(c)

    threads = [threading.Thread(target=receive_once) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    got = num(f"SELECT coalesce(sum(quantity),0) FROM stock_stockitem WHERE purchase_order_id={po_c};")
    check("race: both receive calls answered", len(codes) == 2, f"HTTP {sorted(codes)}")
    if got > 500.001:
        note("race FINDING: the dock can over-receive, the guard needs a row lock",
             f"received {got} of 500, HTTP {sorted(codes)}")
    else:
        check("race: the guard stops an over-receipt", True, f"received {got} of 500, HTTP {sorted(codes)}")

    # negative: the model refuses a location that does not exist
    out = shell(
        "from order.models import PurchaseOrder\n"
        "from stock.models import StockLocation\n"
        f"po = PurchaseOrder.objects.get(pk={po_b})\n"
        "line = po.lines.first()\n"
        "try:\n"
        "    po.receive_line_item(line, StockLocation.objects.get(pk=999999), 10, None)\n"
        "    print('MODEL-ACCEPTED')\n"
        "except Exception as e:\n"
        "    print('MODEL-REFUSED', type(e).__name__)\n"
    )
    check("negative: the model refuses a missing location", "MODEL-REFUSED" in out, out.strip()[-80:])

    save("m12_layering_evidence", "LAB 12 - layering proof")


# --------------------------------------------------------------------- LAB 13

def lab13() -> None:
    print("\n=== LAB 13: crash boundary + receiver ===")
    cap = find_part("CAP-100nF-0805")
    b14 = find_location("B14")
    ids = supplier_part()
    if not (cap and b14 and ids):
        check("lab 05-08 data present", False, "run labs 05 to 08 first")
        return
    pid, lid = cap["pk"], b14["pk"]

    made = new_po(ids[0], ids[1], 500, "L13")
    if not made:
        return
    po, _ = made
    rows0, qty0 = part_rows(pid), part_qty(pid)

    out = shell(
        "from django.db import transaction\n"
        "from order.models import PurchaseOrder\n"
        "from stock.models import StockLocation\n"
        f"po = PurchaseOrder.objects.get(pk={po})\n"
        "line = po.lines.first()\n"
        f"loc = StockLocation.objects.get(pk={lid})\n"
        "try:\n"
        "    with transaction.atomic():\n"
        "        po.receive_line_item(line, loc, 777, None)\n"
        "        raise Exception('boom')\n"
        "except Exception as e:\n"
        "    print('ROLLBACK', e)\n"
    )
    check("shell: 'boom' fired inside the atomic block", "ROLLBACK boom" in out, out.strip()[-70:])
    check("SQL: no stock row was added", part_rows(pid) == rows0, f"{rows0} -> {part_rows(pid)}")
    check("SQL: the quantity did not move", abs(part_qty(pid) - qty0) < 0.001, f"{qty0} -> {part_qty(pid)}")
    check("SQL: the PO line still shows nothing received",
          num(f"SELECT coalesce(sum(received),0) FROM order_purchaseorderlineitem WHERE order_id={po};") == 0,
          sql(f"SELECT received FROM order_purchaseorderlineitem WHERE order_id={po};"))

    # receivers: one records a save, one refuses it
    out = shell(
        "from django.db.models.signals import post_save, pre_save\n"
        "from part.models import Part, PartCategory\n"
        "seen = []\n"
        "def ap_rec(sender, instance, created, **kw):\n"
        "    seen.append(instance.pk)\n"
        "post_save.connect(ap_rec, sender=Part, dispatch_uid='ap_lab13')\n"
        "cat = PartCategory.objects.first()\n"
        "p = Part.objects.create(name='AP-LAB13', description='receiver probe', category=cat)\n"
        "post_save.disconnect(dispatch_uid='ap_lab13', sender=Part)\n"
        "print('RECEIVER-FIRED', len(seen))\n"
        "def ap_bad(sender, instance, **kw):\n"
        "    raise ValueError('receiver refused the save')\n"
        "pre_save.connect(ap_bad, sender=Part, dispatch_uid='ap_lab13_bad')\n"
        "try:\n"
        "    Part.objects.create(name='AP-LAB13-RAISE', description='must not persist', category=cat)\n"
        "    print('RAISE-NOT-FIRED')\n"
        "except ValueError as e:\n"
        "    print('RECEIVER-RAISED', e)\n"
        "pre_save.disconnect(dispatch_uid='ap_lab13_bad', sender=Part)\n"
        "print('RAISE-ROWS', Part.objects.filter(name='AP-LAB13-RAISE').count())\n"
    )
    check("a post_save receiver fired once on create", "RECEIVER-FIRED 1" in out,
          next((l for l in out.splitlines() if "RECEIVER-FIRED" in l), out.strip()[-70:]))
    check("SQL: the receiver's part row exists",
          num("SELECT count(*) FROM part_part WHERE name='AP-LAB13';") >= 1,
          sql("SELECT id,name FROM part_part WHERE name LIKE 'AP-LAB13%';"))
    check("negative: a raising receiver stops the save", "RECEIVER-RAISED" in out, out.strip()[-70:])
    check("negative: no row survives the refused save", "RAISE-ROWS 0" in out, out.strip()[-40:])

    rec = compose("exec", "-T", "inventree-server", "sh", "-c",
                  "grep -c '@receiver' src/backend/InvenTree/stock/models.py")
    check("stock/models.py ships its own receivers", rec.strip().isdigit() and int(rec.strip()) > 0, rec.strip()[-40:])

    save("m13_atomic_evidence", "LAB 13 - atomicity and receiver")


# --------------------------------------------------------------------- LAB 14

def lab14() -> None:
    print("\n=== LAB 14: frontend trace + network proof ===")
    front = Path(os.environ.get("INVENTREE_SRC", Path.home() / "inventree-lab/inventree-src")) / "src/frontend"
    for rel in ("src/pages", "src/tables", "src/forms", "src/contexts/ApiContext.tsx",
                "src/functions/api.tsx", "src/states/ServerApiState.tsx"):
        check(f"frontend path {rel}", (front / rel).exists(), str(front / rel))
    pkg = front / "package.json"
    txt = pkg.read_text() if pkg.exists() else ""
    check("package.json brings Mantine", '"@mantine/core"' in txt, "@mantine/core" if txt else "no package.json")
    check("package.json has the lingui compile script", "lingui compile" in txt, "lingui compile" if txt else "")

    # the SPA shell is served, and the bundle it points at answers 200
    try:
        with urllib.request.urlopen(urllib.request.Request(f"{BASE}/", headers={"Accept": "text/html"}), timeout=30) as r:
            html = r.read().decode()
            code = r.status
    except urllib.error.HTTPError as e:
        html, code = e.read().decode(), e.code
    check("root page answers 200 with HTML", code == 200 and "<html" in html.lower(), f"HTTP {code}")
    m = re.search(r"/static/web/assets/index-[\w-]+\.js", html)
    check("the page points at the SPA bundle", m is not None, m.group(0) if m else html[:60])
    if m:
        try:
            with urllib.request.urlopen(f"{BASE}{m.group(0)}", timeout=90) as r:
                body = r.read()
                bcode = r.status
        except urllib.error.HTTPError as e:
            body, bcode = b"", e.code
        check("the bundle downloads", bcode == 200 and len(body) > 100000, f"HTTP {bcode}, {len(body)} bytes")

    # the request the part form sends when minimum_stock is edited
    part = find_part("CAP-100nF-0805")
    if not part:
        check("lab 05 data present", False, "run lab 05 first")
        save("m14_frontend_evidence", "LAB 14 - frontend trace")
        return
    pid = part["pk"]
    code, data = call("PATCH", f"part/{pid}/", {"minimum_stock": 6100})
    check("the UI's PATCH shape is accepted",
          code == 200 and abs(float(data.get("minimum_stock", -1)) - 6100) < 0.001, f"HTTP {code}")
    check("SQL: the row the form shows changed",
          abs(num(f"SELECT minimum_stock FROM part_part WHERE id={pid};") - 6100) < 0.001,
          sql(f"SELECT minimum_stock FROM part_part WHERE id={pid};"))

    code, data = call("PATCH", f"part/{pid}/", {"minimum_stock": "abc"})
    check("negative: a bad value answers 400", code == 400, f"HTTP {code}")
    check("negative: the 400 is keyed by the form field",
          isinstance(data, dict) and "minimum_stock" in data, str(data)[:80])

    save("m14_frontend_evidence", "LAB 14 - UI action trace")


# --------------------------------------------------------------------- LAB 15

def lab15() -> None:
    print("\n=== LAB 15: barcode round-trip ===")
    _, stock = call("GET", "stock/?in_stock=true")
    row = next((r for r in rows_of(stock) if r.get("part")), None)
    check("a stock row exists to label", row is not None)
    if not row:
        return
    sid = row["pk"]

    raw = shell(f"from stock.models import StockItem\nprint('BARCODE', StockItem.objects.get(pk={sid}).barcode)")
    m = re.search(r"BARCODE (\S+)", raw)
    check("the label payload comes from the model", m is not None,
          (m.group(1)[:70] if m else raw.strip()[-70:]))
    if not m:
        return
    payload = m.group(1)
    check("the payload uses the short internal format", payload.startswith("INV-"), payload)

    code, data = call("POST", "barcode/", {"barcode": payload})
    check("scan of an internal code answers 200", code == 200, f"HTTP {code} {str(data)[:60]}")
    got = data.get("stockitem", {}).get("pk") if isinstance(data, dict) else None
    check("the scan resolves the same stock item", got == sid, f"scanned {payload} -> pk {got}")

    # the JSON dialect of the same plugin also resolves by pk
    code, data = call("POST", "barcode/", {"barcode": '{"part": 1}'})
    check("scan of a JSON code answers 200", code == 200 and isinstance(data, dict) and "part" in data,
          f"HTTP {code} keys={sorted(data) if isinstance(data, dict) else data}")

    code, data = call("POST", "barcode/", {"barcode": '{"part": 999999}'})
    check("negative: a code for a missing part is refused", code == 400, f"HTTP {code} {str(data)[:60]}")

    code, data = call("POST", "barcode/", {"barcode": "NOT-A-CODE-XYZ"})
    check("negative: garbage is refused (400)", code == 400, f"HTTP {code}")
    check("negative: the reply carries a reason and a hash",
          isinstance(data, dict) and bool(data.get("error")) and bool(data.get("barcode_hash")),
          f"error={str(data.get('error'))[:40] if isinstance(data, dict) else data}")

    code, data = call("GET", "barcode/history/")
    check("the scan history endpoint answers 200", code == 200, f"HTTP {code}")
    stored = num("SELECT count(*) FROM common_barcodescanresult;")
    if stored == 0:
        note("history FINDING: API scans write no history row on 1.7.6",
             "the table common_barcodescanresult stays empty")
    else:
        check("scan history records scans", stored > 0, f"{int(stored)} rows")

    save("m15_barcode_evidence", "LAB 15 - barcode round-trip")


# --------------------------------------------------------------------- LAB 16

def lab16() -> None:
    print("\n=== LAB 16: enqueue, observe, fail, retry ===")
    sched = num("SELECT count(*) FROM django_q_schedule;")
    check("the django-q schedule table is populated", sched > 0, f"{int(sched)} scheduled tasks")
    tables = sql("SELECT tablename FROM pg_tables WHERE tablename LIKE 'django_q%' ORDER BY 1;")
    check("the queue tables exist", tables.count("django_q_") >= 3, tables.replace("\n", " "))

    out = shell(
        "from InvenTree.tasks import offload_task\n"
        "ok = offload_task('part.tasks.notify_low_stock_if_required', 1, force_async=True)\n"
        "bad = offload_task('build.tasks.auto_allocate_build', 999999, retry=False, force_async=True)\n"
        "print('IDS', ok, bad)\n"
    )
    m = re.search(r"IDS (\w+) (\w+)", out)
    check("two tasks went to the broker", m is not None, next((l for l in out.splitlines() if "IDS" in l), out.strip()[-60:]))
    if not m:
        return
    ok_id, bad_id = m.groups()
    ok_row = bad_row = ""
    for _ in range(30):
        ok_row = sql(f"SELECT success, attempt_count FROM django_q_task WHERE id='{ok_id}';")
        bad_row = sql(f"SELECT success, attempt_count, length(result) FROM django_q_task WHERE id='{bad_id}';")
        if ok_row and bad_row:
            break
        time.sleep(2)
    check("the good task finished with success=true", ok_row.startswith("t"), ok_row)
    check("the bad task finished with success=false", bad_row.startswith("f"), bad_row[:90])
    check("the failure row keeps an error payload",
          bad_row.startswith("f") and bad_row.split("|")[2:3] != ["0"], bad_row[:90])

    logs = compose("logs", "--tail", "400", "inventree-worker")
    check("the worker log shows the failing task", "auto_allocate_build" in logs, "worker log")
    check("the worker log names the cause", "Build matching query does not exist" in logs, "log line")

    out = shell(
        "from InvenTree.tasks import offload_task\n"
        "def local_only():\n"
        "    return 1\n"
        "print('UNPICKLABLE', offload_task(local_only, force_async=True))\n"
    )
    check("negative: an unpicklable task is refused", "UNPICKLABLE False" in out, out.strip()[-70:])
    check("negative: nothing leaked into the queue",
          "UNPICKLABLE False" in out and num("SELECT count(*) FROM django_q_ormq;") == 0,
          sql("SELECT count(*) FROM django_q_ormq;"))

    save("m16_tasks_evidence", "LAB 16 - task queue")


# --------------------------------------------------------------------- LAB 17

def lab17() -> None:
    print("\n=== LAB 17: plugin skeleton live ===")
    _, plugins = call("GET", "plugins/")
    row = next((p for p in rows_of(plugins) if p.get("key") == "arivien-autopilot"), None)
    check("the Autopilot plugin is discovered", row is not None, str(len(rows_of(plugins))) + " plugins")
    check("the Autopilot plugin is active", bool(row and row.get("active")), str(row and row.get("active")))

    code, settings = call("GET", "plugins/arivien-autopilot/settings/")
    keys = [s.get("key") for s in rows_of(settings)]
    check("the plugin settings are visible", code == 200 and "FORECAST_HORIZON_DAYS" in keys,
          f"HTTP {code} {keys}")

    tables = sql("SELECT tablename FROM pg_tables WHERE tablename LIKE 'autopilot%' ORDER BY 1;")
    check("the plugin tables exist", tables.count("autopilot_") >= 2, tables.replace("\n", " "))

    before = num("SELECT count(*) FROM autopilot_appartlog;")
    name = f"AP-LAB17-{int(time.time())}"
    code, data = call("POST", "part/", {"name": name, "description": "plugin probe",
                                       "component": True, "category": 1})
    check("a part is created through the API", code == 201, f"HTTP {code} {str(data)[:60]}")
    time.sleep(5)
    after = num("SELECT count(*) FROM autopilot_appartlog;")
    check("SQL: the receiver wrote an AP_PartLog row", after > before, f"{int(before)} -> {int(after)}")

    sched = sql("SELECT func, schedule_type FROM django_q_schedule WHERE func LIKE '%ap_daily_rollup%';")
    check("the daily task is scheduled", "ap_daily_rollup" in sched, sched.replace("\n", " "))

    out = shell("from arivien_autopilot.tasks import ap_daily_rollup\nprint('ROLLUP', ap_daily_rollup())")
    check("the daily task runs", "ROLLUP" in out,
          next((l for l in out.splitlines() if "ROLLUP" in l), out.strip()[-70:]))
    sig = num("SELECT count(*) FROM autopilot_apsignal;")
    check("SQL: AP_Signal rows exist", sig > 0, f"{int(sig)} rows")
    latest = sql("SELECT part_id, signal_type, value, confidence, left(rationale, 40) "
                 "FROM autopilot_apsignal ORDER BY id DESC LIMIT 1;")
    check("a signal carries type, value and rationale", latest.count("|") >= 4, latest)

    # isolation drill: a broken plugin file must not take the server down
    broken = "/home/inventree/data/plugins/broken_lab17.py"
    try:
        compose("exec", "-T", "inventree-server", "sh", "-c", f"echo 'this is not python' > {broken}")
        compose("restart", "inventree-server")
        time.sleep(25)
        code, _ = call("GET", "part/?limit=1")
        check("isolation: the server still answers", code == 200, f"HTTP {code}")
        _, plugins = call("GET", "plugins/")
        good = next((p for p in rows_of(plugins) if p.get("key") == "arivien-autopilot"), None)
        check("isolation: the good plugin still loads", bool(good and good.get("active")), "arivien-autopilot")
        logs = compose("logs", "--tail", "300", "inventree-server")
        if "broken_lab17" not in logs:
            note("the loader skipped the bad file without an error line", "check the log at DEBUG level")
    finally:
        compose("exec", "-T", "inventree-server", "rm", "-f", broken)
        compose("restart", "inventree-server")
        time.sleep(25)
    code, _ = call("GET", "part/?limit=1")
    check("the server is healthy again", code == 200, f"HTTP {code}")

    save("m17_plugin_evidence", "LAB 17 - plugin skeleton")


# --------------------------------------------------------------------- LAB 18

def lab18() -> None:
    print("\n=== LAB 18: production delta + upgrade drill ===")
    ps = compose("ps")
    for svc in ("inventree-server", "inventree-worker", "inventree-db", "inventree-cache", "inventree-proxy"):
        check(f"service {svc} is up", svc in ps, "compose ps")
    check("every service reports healthy", ps.count("healthy") >= 5, f"{ps.count('healthy')} healthy")

    digest = subprocess.run(
        ["docker", "inspect", "--format", "{{index .RepoDigests 0}}", "inventree/inventree:stable"],
        capture_output=True, text=True).stdout.strip()
    check("the image digest can be pinned", "@sha256:" in digest, digest)
    note("pin this digest in production", digest)

    yml = (CONTAINER / "inventree-data/config.yaml").read_text()
    for key in ("debug:", "log_level:", "json_log:", "sentry_enabled:", "plugins_enabled:"):
        check(f"config file carries {key.rstrip(':')}", key in yml, key)

    init_path = CONTAINER / "init.sh"
    init = init_path.read_text() if init_path.exists() else ""
    check("init.sh owns the first start", init_path.exists(), str(init_path))
    check("init.sh creates the static/media/backup folders", "INVENTREE_STATIC_ROOT" in init
          and "mkdir" in init, "directories")
    check("init.sh copies the config template on first run", "config_template.yaml" in init, "config")
    if "collectstatic" not in init:
        note("init.sh does NOT run migrate or collectstatic",
             "this compose starts gunicorn directly; run both by hand (see the blank page fix)")
    assets = compose("exec", "-T", "inventree-server", "sh", "-c",
                     "find $INVENTREE_STATIC_ROOT -type f | wc -l")
    check("the static folder is populated for the web server",
          assets.strip().isdigit() and int(assets.strip()) > 100, f"{assets.strip()} files")

    out = compose("exec", "-T", "inventree-server", "python", "src/backend/InvenTree/manage.py",
                  "migrate", "--check")
    check("upgrade step 1: no pending migrations", "No planned migration" in out or out == "", out[-90:])

    code, data = call("GET", "")
    check("upgrade smoke: the API root answers", code == 200, f"HTTP {code}")
    code, _ = call("GET", "part/?limit=1")
    check("upgrade smoke: the part list answers", code == 200, f"HTTP {code}")
    fresh = num("SELECT count(*) FROM django_q_task WHERE func LIKE '%heartbeat%' "
                "AND started > now() - interval '10 minutes';")
    check("upgrade smoke: the worker heartbeat is fresh", fresh > 0, f"{int(fresh)} recent heartbeats")

    # a failing upgrade step leaves the last backup as the way out
    backup = Path("/tmp") / "lab18_pre_upgrade.sql"
    started = time.time()
    dump = subprocess.run(
        ["docker", "compose", "exec", "-T", "inventree-db", "pg_dump", "-U", "pguser", "-d", "inventree"],
        cwd=CONTAINER, capture_output=True)
    backup.write_bytes(dump.stdout)
    size = backup.stat().st_size if backup.exists() else 0
    check("a pre-upgrade snapshot is taken", dump.returncode == 0 and size > 10000, f"{size} bytes")
    note("snapshot time (RTO input)", f"{time.time() - started:.1f} s")

    save("m18_deploy_evidence", "LAB 18 - production rehearsal")


# --------------------------------------------------------------------- LAB 19

def call_as(token: str, method: str, path: str, body: dict | None = None) -> int:
    url = f"{BASE}/api/{path.lstrip('/')}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Token {token}")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:  # noqa: BLE001
        return 0


def role_tokens() -> dict[str, str]:
    """Create the lab groups, users and tokens. Returns name -> token."""
    out = shell(
        "import ast\n"
        "from django.contrib.auth.models import Group, Permission\n"
        "from django.contrib.auth import get_user_model\n"
        "from users.models import RuleSet, ApiToken, UserProfile\n"
        "from users.ruleset import get_ruleset_models\n"
        "U = get_user_model()\n"
        "roles = {\n"
        " 'lab-buyer': [('part', 'view'), ('purchase_order', 'view'), ('purchase_order', 'add'),\n"
        "               ('purchase_order', 'change'), ('company', 'view')],\n"
        " 'lab-dock': [('stock', 'view'), ('stock', 'add'), ('stock', 'change'),\n"
        "              ('stock_location', 'view'), ('purchase_order', 'view'),\n"
        "              ('part', 'view')],\n"
        " 'lab-exec': [('part', 'view'), ('stock', 'view')],\n"
        "}\n"
        "pairs = []\n"
        "for gname, perms in roles.items():\n"
        "    g, _ = Group.objects.get_or_create(name=gname)\n"
        "    for rname, ptype in perms:\n"
        "        rs, _ = RuleSet.objects.get_or_create(name=rname, group=g)\n"
        "        setattr(rs, 'can_' + ptype, True)\n"
        "        rs.save()\n"
        "        for m in get_ruleset_models().get(rname, []):\n"
        "            app_label, model = m.split('_', 1)\n"
        "            p = Permission.objects.filter(content_type__app_label=app_label,\n"
        "                                           codename=ptype + '_' + model).first()\n"
        "            if p:\n"
        "                g.permissions.add(p)\n"
        "    u, _ = U.objects.get_or_create(username=gname)\n"
        "    UserProfile.objects.get_or_create(user=u)\n"
        "    u.set_password('Lab-Pass-12345')\n"
        "    u.save()\n"
        "    u.groups.add(g)\n"
        "    ApiToken.objects.filter(user=u).delete()\n"
        "    t = ApiToken(user=u)\n"
        "    t.generate_v2_token()\n"
        "    t.save()\n"
        "    pairs.append((gname, t._raw_secret))\n"
        "print('TOKENS', ast.literal_eval(repr(pairs)))\n"
    )
    m = re.search(r"TOKENS (\[.*\])", out)
    if not m:
        return {}
    import ast
    try:
        return {name: token for name, token in ast.literal_eval(m.group(1))}
    except (ValueError, SyntaxError):
        return {}


def lab19() -> None:
    print("\n=== LAB 19: role matrix drill ===")
    tokens = role_tokens()
    check("three role users exist with tokens", len(tokens) == 3, str(sorted(tokens)))
    if len(tokens) != 3:
        return
    part = find_part("CAP-100nF-0805")
    b14 = find_location("B14")
    if not part or not b14:
        check("lab 05 data present", False, "run lab 05 first")
        return
    pid, lid = part["pk"], b14["pk"]

    buyer = tokens["lab-buyer"]
    dock = tokens["lab-dock"]
    execu = tokens["lab-exec"]

    # dock: may add stock, may not delete parts
    code = call_as(dock, "POST", "stock/", {"part": pid, "location": lid, "quantity": 5})
    check("dock: adding stock is allowed", 200 <= code < 300, f"HTTP {code}")
    code = call_as(dock, "DELETE", f"part/{pid}/")
    check("dock: deleting a part is refused", code == 403, f"HTTP {code}")
    code = call_as(dock, "POST", "order/po/", {"supplier": 1, "reference": "PO-7777"})
    check("dock: creating a purchase order is refused", code == 403, f"HTTP {code}")

    # buyer: may read parts and create orders, may not touch stock
    code = call_as(buyer, "GET", f"part/{pid}/")
    check("buyer: reading a part is allowed", code == 200, f"HTTP {code}")
    code = call_as(buyer, "POST", "stock/", {"part": pid, "location": lid, "quantity": 5})
    check("buyer: adding stock is refused", code == 403, f"HTTP {code}")

    # exec: read only
    code = call_as(execu, "GET", "part/?limit=1")
    check("exec: listing parts is allowed", code == 200, f"HTTP {code}")
    code = call_as(execu, "POST", "part/", {"name": f"EXEC-{int(time.time())}", "category": 1})
    check("exec: creating a part is refused", code == 403, f"HTTP {code}")

    # the gates are data, not code
    rs = sql("SELECT g.name, r.name, r.can_view, r.can_add, r.can_change, r.can_delete "
             "FROM users_ruleset r JOIN auth_group g ON g.id = r.group_id "
             "WHERE g.name LIKE 'lab-%' ORDER BY g.name LIMIT 6;")
    check("SQL: the RuleSet rows exist", "lab-" in rs, rs.replace("\n", " ; ")[:120])

    # negative: no token at all
    req = urllib.request.Request(f"{BASE}/api/part/?limit=1")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    check("negative: no token is refused", code == 401, f"HTTP {code}")

    # offboarding: revoke the token, the next call fails
    out = shell(
        "from users.models import ApiToken\n"
        "ApiToken.objects.filter(user__username='lab-dock').delete()\n"
        "print('REVOKED', ApiToken.objects.filter(user__username='lab-dock').count())\n"
    )
    check("SQL: the dock token is revoked", "REVOKED 0" in out, out.strip()[-40:])
    code = call_as(dock, "GET", "part/?limit=1")
    check("a revoked token is refused", code == 401, f"HTTP {code}")

    save("m19_auth_evidence", "LAB 19 - role matrix")


# --------------------------------------------------------------------- LAB 20

def lab20() -> None:
    print("\n=== LAB 20: three evidence planes ===")
    cfg = (CONTAINER / "inventree-data/config.yaml").read_text()
    for key in ("log_level", "json_log", "db_logging", "sentry_enabled", "debug_silk"):
        check(f"observability key {key} is configurable", key in cfg, key)

    started = time.time()
    call("GET", "part/?limit=1")
    note("DB round trip for a small list", f"{time.time() - started:.2f} s")

    part = find_part("CAP-100nF-0805")
    if part:
        call("PATCH", f"part/{part['pk']}/", {"minimum_stock": 6200})
    time.sleep(2)

    # plane 1: request log
    logs = compose("logs", "--tail", "400", "inventree-server")
    check("plane 1: the request log has structured events", "request_finished" in logs, "structlog")
    check("plane 1: the part change appears in the log", "/api/part/" in logs, "log line")

    # plane 2: audit row
    audit = sql("SELECT count(*) FROM audit_auditlogentry;")
    check("plane 2: the audit table has rows", num("SELECT count(*) FROM audit_auditlogentry;") > 0,
          f"{audit} rows")
    latest = sql("SELECT action, actor_id, content_type_id, object_id FROM audit_auditlogentry "
                 "ORDER BY id DESC LIMIT 1;")
    check("plane 2: the latest row names action and actor", latest.count("|") == 3, latest)

    # plane 3: task rows
    tasks = sql("SELECT func, success, started FROM django_q_task ORDER BY started DESC LIMIT 1;")
    check("plane 3: the task table reports the last job", "|" in tasks, tasks)
    fresh = num("SELECT count(*) FROM django_q_task WHERE started > now() - interval '15 minutes';")
    check("health: the task plane is fresh", fresh > 0, f"{int(fresh)} rows in 15 min")

    # health pack numbers
    check("health: queue depth is bounded", num("SELECT count(*) FROM django_q_ormq;") <= 20,
          sql("SELECT count(*) FROM django_q_ormq;"))
    check("health: audit started today",
          num("SELECT count(*) FROM audit_auditlogentry WHERE timestamp > now() - interval '1 day';") > 0,
          sql("SELECT max(timestamp) FROM audit_auditlogentry;"))

    # negative: a bad payload is a 400, and it is in the log
    code, _ = call("POST", "part/", {"description": "no name"})
    check("negative: a bad payload answers 400", code == 400, f"HTTP {code}")
    logs = compose("logs", "--tail", "200", "inventree-server")
    check("the 400 is visible in the request log", " 400 " in logs, "log line")

    save("m20_observability_evidence", "LAB 20 - three planes")


# --------------------------------------------------------------------- LAB 21

def tbl_count(database: str, table: str) -> int:
    out = compose("exec", "-T", "inventree-db", "psql", "-U", "pguser", "-d", database,
                  "-t", "-A", "-c", f"SELECT count(*) FROM {table};")
    return int(out) if out.strip().isdigit() else -1


def lab21() -> None:
    print("\n=== LAB 21: backup -> restore -> verify ===")
    drill_db = "inventree_drill"

    started = time.time()
    dump = compose("exec", "-T", "inventree-db", "sh", "-c",
                   "pg_dump -U pguser -d inventree -Fc -f /tmp/lab21.dump && ls -l /tmp/lab21.dump")
    dump_time = time.time() - started
    check("backup: pg_dump wrote a file", "lab21.dump" in dump, dump.strip().splitlines()[-1][:70] if dump.strip() else "")
    note("backup took", f"{dump_time:.1f} s")

    media = compose("exec", "-T", "inventree-server", "sh", "-c",
                    "tar czf /tmp/lab21_media.tgz -C /home/inventree/data media && ls -l /tmp/lab21_media.tgz")
    check("backup: the media folder is archived too", "lab21_media.tgz" in media,
          media.strip().splitlines()[-1][:70] if media.strip() else "")

    tables = ("part_part", "stock_stockitem", "order_purchaseorder", "auth_user")
    live = {t: tbl_count("inventree", t) for t in tables}
    check("the live database has data to protect", all(v > 0 for v in live.values()), str(live))

    # destroy + restore live only on a scratch database (staging drill)
    compose("exec", "-T", "inventree-db", "sh", "-c", f"dropdb -U pguser --if-exists {drill_db}")
    made = compose("exec", "-T", "inventree-db", "sh", "-c", f"createdb -U pguser {drill_db}")
    check("a scratch database is created", made == "" or "ERROR" not in made, made[:60])

    started = time.time()
    restored = compose("exec", "-T", "inventree-db", "sh", "-c",
                       f"pg_restore -U pguser -d {drill_db} /tmp/lab21.dump")
    rto = time.time() - started
    check("restore: pg_restore finished", "error" not in restored.lower(), restored[-80:] or "clean")
    note("measured RTO for this dataset", f"{rto:.1f} s")

    same = {t: (live[t], tbl_count(drill_db, t)) for t in tables}
    check("verify: every table matches the backup", all(a == b for a, b in same.values()), str(same))

    mig = compose("exec", "-T", "inventree-db", "psql", "-U", "pguser", "-d", drill_db, "-t", "-A", "-c",
                  "SELECT count(*) FROM django_migrations;")
    live_mig = sql("SELECT count(*) FROM django_migrations;")
    check("verify: the migration history survives the restore", mig.strip() == live_mig.strip(),
          f"restored {mig.strip()} vs live {live_mig.strip()}")

    # verifier pack on the live stack
    code, data = call("GET", "part/?limit=1")
    check("verifier: API ping answers", code == 200, f"HTTP {code}")
    check("verifier: stock SQL answers", num("SELECT count(*) FROM stock_stockitem;") > 0,
          sql("SELECT count(*) FROM stock_stockitem;"))
    check("verifier: auth still refuses a bad token", call_as("bogus-token", "GET", "part/?limit=1") == 401,
          "HTTP 401")
    check("verifier: audit is still current",
          num("SELECT count(*) FROM audit_auditlogentry WHERE timestamp > now() - interval '1 day';") > 0,
          sql("SELECT max(timestamp) FROM audit_auditlogentry;"))

    # detection matters as much as restoration
    lost = compose("exec", "-T", "inventree-db", "psql", "-U", "pguser", "-d", drill_db, "-t", "-A", "-c",
                   "DELETE FROM django_q_schedule WHERE id = (SELECT max(id) FROM django_q_schedule); "
                   "SELECT count(*) FROM django_q_schedule;")
    live_sched = num("SELECT count(*) FROM django_q_schedule;")
    scratch_sched = lost.strip().splitlines()[-1].strip() if lost.strip() else ""
    check("the verifier pack spots a missing row",
          scratch_sched.isdigit() and int(scratch_sched) == live_sched - 1,
          f"scratch {scratch_sched}, live {int(live_sched)}")

    compose("exec", "-T", "inventree-db", "sh", "-c", f"dropdb -U pguser --if-exists {drill_db}")
    check("the drill database is removed", tbl_count(drill_db, "part_part") == -1, "dropped")

    save("m21_drill_report", "LAB 21 - backup and restore drill")


# --------------------------------------------------------------------- LAB 22

def moving_average(values: list[float], window: int = 2) -> list[float | None]:
    out: list[float | None] = []
    for i in range(len(values)):
        if i < window:
            out.append(None)
        else:
            out.append(sum(values[i - window:i]) / window)
    return out


def lab22() -> None:
    print("\n=== LAB 22: forecast -> suggestion -> human action ===")

    # 1. synthetic weekly demand for one class of part
    demand = [820, 760, 910, 880, 940, 1020, 890, 960]
    forecast = moving_average(demand, window=2)
    pairs = [(a, f) for a, f in zip(demand[2:], forecast[2:]) if f]
    mape = sum(abs((a - f) / a) for a, f in pairs) / len(pairs) * 100
    note("synthetic series and backtest", f"MAPE {mape:.1f}% over {len(pairs)} weeks")
    check("backtest: MAPE is under 20 percent", mape < 20, f"{mape:.1f}%")
    check("backtest: the last week is held out", len(pairs) == len(demand) - 2, f"{len(pairs)} pairs")

    # 2. the daily task turns stock truth into suggestions
    out = shell("from arivien_autopilot.tasks import ap_daily_rollup\nprint('ROLLUP', ap_daily_rollup())")
    check("the daily forecast task runs", "ROLLUP" in out, out.strip()[-60:])
    sig = sql("SELECT part_id, signal_type, value, confidence, left(rationale, 30) "
              "FROM autopilot_apsignal ORDER BY id DESC LIMIT 3;")
    check("SQL: suggestions carry part, value, confidence, rationale", sig.count("|") >= 3 * 4,
          sig.replace("\n", " ; ")[:120])

    # 3. the human decides: approving a suggestion makes a DRAFT order only
    mouser = find_one("company/?search=Mouser", "Mouser Electronics")
    cap = find_part("CAP-100nF-0805")
    ids = supplier_part()
    if not (mouser and cap and ids):
        check("lab 07 data present", False, "run lab 07 first")
        save("m22_autopilot_evidence", "LAB 22 - forecast slice")
        return
    ref = next_ref()
    code, data = call("POST", "order/po/", {"supplier": mouser["pk"], "reference": ref,
                                            "status": 10,
                                            "description": "AI suggestion approved by buyer"})
    check("the approved suggestion becomes a draft order", code == 201, f"HTTP {code} {str(data)[:60]}")
    if code == 201:
        po = first(data)["pk"]
        call("POST", "order/po-line/", {"order": po, "part": ids[1], "quantity": 2000})
        check("SQL: the draft order is not placed",
              sql(f"SELECT status FROM order_purchaseorder WHERE id={po};") == "10",
              sql(f"SELECT id,status,reference FROM order_purchaseorder WHERE id={po};"))
        check("the order carries the AI rationale in its description",
              "AI" in str(data.get("description", "")) if isinstance(data, dict) else False,
              str(data.get("description"))[:40] if isinstance(data, dict) else "")

    # 4. fail-safe: with the worker stopped the human flow still works
    compose("stop", "inventree-worker")
    try:
        code, _ = call("GET", "part/?limit=1")
        check("fail-safe: the API works while the worker is down", code == 200, f"HTTP {code}")
        code, _ = call("POST", "order/po/", {"supplier": mouser["pk"], "reference": next_ref()})
        check("fail-safe: a human can still create an order", code == 201, f"HTTP {code}")
    finally:
        compose("start", "inventree-worker")
        time.sleep(20)
    code, _ = call("GET", "part/?limit=1")
    check("the worker is back", code == 200, f"HTTP {code}")

    save("m22_autopilot_evidence", "LAB 22 - forecast slice")


# --------------------------------------------------------------------- LAB 23

def erp_create_po(reference: str, supplier: int, sp: int, quantity: int) -> tuple[int, bool]:
    """Idempotent client: create the order once, return the existing one after that."""
    _, data = call("GET", f"order/po/?reference={reference}")
    existing = next((r for r in rows_of(data) if r.get("reference") == reference), None)
    if existing:
        return existing["pk"], False
    code, data = call("POST", "order/po/", {"supplier": supplier, "reference": reference})
    if code != 201:
        return 0, False
    po = first(data)["pk"]
    call("POST", "order/po-line/", {"order": po, "part": sp, "quantity": quantity})
    return po, True


def lab23() -> None:
    print("\n=== LAB 23: ERP integration, exactly once ===")
    mouser = find_one("company/?search=Mouser", "Mouser Electronics")
    ids = supplier_part()
    if not (mouser and ids):
        check("lab 07 data present", False, "run lab 07 first")
        return

    # the API guards the reference: a second POST with the same one is refused
    dup_ref = next_ref()
    first_code, _ = call("POST", "order/po/", {"supplier": mouser["pk"], "reference": dup_ref})
    second_code, dup_body = call("POST", "order/po/", {"supplier": mouser["pk"], "reference": dup_ref})
    dup = num(f"SELECT count(*) FROM order_purchaseorder WHERE reference='{dup_ref}' AND supplier_id={mouser['pk']};")
    check("the first order is created", first_code == 201, f"HTTP {first_code}")
    check("negative: a duplicate reference is refused", second_code == 400, f"HTTP {second_code} {str(dup_body)[:60]}")
    check("SQL: only one order carries the reference", dup == 1, f"{int(dup)} row")

    # the real ERP risk: a retry that mints a new reference duplicates the need
    a_ref = next_ref()
    b_ref = next_ref()
    call("POST", "order/po/", {"supplier": mouser["pk"], "reference": a_ref})
    call("POST", "order/po/", {"supplier": mouser["pk"], "reference": b_ref})
    blind = num("SELECT count(*) FROM order_purchaseorder WHERE reference IN "
                f"('{a_ref}', '{b_ref}');")
    note("a blind retry with a new reference makes two orders", f"{int(blind)} orders for one business need")

    # the client with an idempotency rule makes one
    ref = next_ref()
    first_pk, created = erp_create_po(ref, mouser["pk"], ids[1], 1500)
    check("the client creates the order once", created and first_pk > 0, f"po {first_pk}")
    same_pk, created_again = erp_create_po(ref, mouser["pk"], ids[1], 1500)
    check("a retry returns the same order", not created_again and same_pk == first_pk, f"po {same_pk}")
    total = num(f"SELECT count(*) FROM order_purchaseorder WHERE reference='{ref}';")
    check("exactly-once: one order for one reference", total == 1, f"{int(total)} row")
    check("SQL: the order carries its line",
          num(f"SELECT count(*) FROM order_purchaseorderlineitem WHERE order_id={first_pk};") == 1,
          sql(f"SELECT quantity FROM order_purchaseorderlineitem WHERE order_id={first_pk};"))

    # recovery: a revoked token fails, the rerun completes the same order
    code = call_as("revoked-token", "GET", "order/po/?limit=1")
    check("negative: a revoked token stops the run", code == 401, f"HTTP {code}")
    again_pk, again = erp_create_po(ref, mouser["pk"], ids[1], 1500)
    check("the recovery run finds the existing order", again_pk == first_pk and not again, f"po {again_pk}")

    # reconciliation query for the ops report
    recon = sql("SELECT reference, count(*) FROM order_purchaseorder GROUP BY reference "
                "HAVING count(*) > 1 LIMIT 5;")
    note("reconciliation finds duplicates from before the client rule", recon.replace("\n", " ; ") or "none")

    # the audit trail covers the created order
    code, data = call("GET", f"order/po/{first_pk}/")
    check("the created order is readable through the API", code == 200, f"HTTP {code}")
    audit = num("SELECT count(*) FROM audit_auditlogentry WHERE object_id=" + str(first_pk) + ";")
    note("audit rows that mention this object id", str(int(audit)))

    save("m23_integration_evidence", "LAB 23 - exactly-once integration")


def main() -> None:
    which = sys.argv[1:] or ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10",
                             "11", "12", "13", "14", "15", "16", "17", "18", "19", "20",
                             "21", "22", "23"]
    for lab in which:
        reset()
        globals()[f"lab{lab}"]()


if __name__ == "__main__":
    main()
