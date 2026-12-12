# Handbook labs: run report

Source: `ARIVIEN_INVENTREE_Inventory_Autopilot_Mastery_Handbook.pdf` (23 modules).
Target: the local stack from `inventree-setup` (InvenTree 1.7.6, API 570, commit `661af73ed`).
Runner: `run_labs.py`. Evidence: `~/inventree-lab/evidence/labs/`.

## Status

| Lab | Title | Result |
|-----|-------|--------|
| 01 | Funnel of a single component | 4/4 pass |
| 02 | Prove every box of Fig 2.1 | 11/11 pass |
| 03 | Orientation pass on the source | 8/8 pass |
| 04 | Full stack up, verified | 6/6 pass |
| 05 | Category tree + parts via UI and API | 12/12 pass |
| 06 | Locations, stock, count, transfer | 13/13 pass |
| 07 | Company, supplier part, price breaks | 9/9 pass |
| 08 | Place, receive, complete | 14/14 pass |
| 09 | BOM, allocate, build, stock | 19/19 pass |
| 10 | Shell query pack | 3/3 pass |
| 11 | CRUD + action + error contract | 14/14 pass |
| 12 | Shell model call vs HTTP endpoint | 8/8 pass |
| 13 | Crash boundary + receiver | 9/9 pass |
| 14 | Frontend trace + network proof | 15/15 pass |
| 15 | Barcode round-trip | 11/11 pass |
| 16 | Enqueue, observe, fail, retry | 10/10 pass |
| 17 | Plugin skeleton live | 14/14 pass |
| 18 | Production delta + upgrade drill | 24/24 pass |
| 19 | Role matrix drill | 12/12 pass |
| 20 | Three evidence planes | 16/16 pass |
| 21 | Backup, destroy, restore, verify | 15/15 pass |
| 22 | Forecast, suggestion, human action | 11/11 pass |
| 23 | ERP integration, exactly once | 13/13 pass |

271 checks, 0 fail. Every lab also ran its negative steps (see below).

## Negative scenarios that behaved as the handbook says

- Part without a name: 400.
- Stock into a location that does not exist: 400.
- Transfer into a structural location: 400.
- SupplierPart for a company that is not a supplier: 400 (`Invalid pk`).
- Complete a PO before it is placed: 400.
- Complete a PO with an open line: 400 `Order has incomplete line items`.
- Receive against a cancelled PO: 400 `Lines can only be received against an order marked as 'PLACED'`.
- Complete build outputs with no allocation: 400 (outputs and location required).
- Finish a build with nothing allocated: 400 `Required stock has not been fully allocated`.
- Bad API token: 401.
- Absurd page window (`limit=100000&offset=100000`): 200 with an empty page, not a 500.
- POST a part without a name: 400 with `{"name": ["This field is required."]}`.
- Count stock on a row that does not exist: 400 with the keyed field error.
- PATCH `minimum_stock` with `"abc"`: 400 `{"minimum_stock": ["Invalid value"]}`.
- Model method with a location that does not exist: `DoesNotExist`, no stock written.
- A receiver that raises: the part save is rolled back, no row remains.
- Barcode garbage: 400 with `error` and `barcode_hash`.
- Barcode for a missing part: 400.
- Task that cannot be pickled: refused, nothing left in the queue.
- Broken plugin file in the plugins folder: the server stays up and the good plugin still loads.
- Revoked token, no token, legacy v1 token: 401.
- Dock user deleting a part, or creating a PO: 403.
- Duplicate PO reference: 400 `Purchase Order with this Reference already exists.`

## Findings from the labs (not handbook steps, but real behaviour)

1. Two parallel receives can over-receive a placed line. Two calls of 400 units on a
   500 line both returned 201 and put 800 units in stock. The guard is missing at this
   version, so the fix belongs in a row lock (`select_for_update`) as M12 suggests.
2. `/api/barcode/` scans write nothing to `common_barcodescanresult`. The history
   endpoint answers 200 with an empty list, so scans are not user-attributed here.
3. `init.sh` does **not** run migrations or `collectstatic` in this compose; it only
   makes folders and copies the config. The server starts gunicorn directly. This is
   why a fresh stack showed a blank page until `collectstatic` was run.
4. InvenTree 1.7.6 has no "part saved" plugin event (`part/events.py` is empty), so an
   `EventMixin` reaction on parts cannot fire. A `post_save` receiver does the job.
5. A receiver defined inside a function is dropped by Django's default weak references.
   `weak=False` is needed, or the receiver never runs. This is what stopped `AP_PartLog`
   from filling.
6. Old 20-character API tokens no longer authenticate. Only the v2 format
   `inv-2-<id>.<secret>-<date>` is accepted.
7. `update_group_roles()` does nothing inside `manage.py shell` because the
   app-ready guard is false there. Group permissions must be granted directly when
   you seed roles from a script.
8. A purchase order has no `notes` field at this version; use `description`.
9. A plugin model whose class name has an underscore in the middle (`AP_PartLog`) makes
   permission codes like `add_ap_partlog`. InvenTree splits each code on `_` into two
   parts (`users/serializers.py`), so `/api/user/me/?roles=true` answers 500 and the web
   login shows an error after the password. The plugin sets `default_permissions = ()`
   to avoid it.

## What changed in the Autopilot plugin (`Learning/arivien_autopilot`)

- `apps.py` and `plugin.py`: a `post_save` receiver on `Part` writes `AP_PartLog`,
  with `weak=False` and a `dispatch_uid`.
- `migrations/0001_initial.py`: created from the models, so `migrate` makes
  `autopilot_appartlog` and `autopilot_apsignal`.

## Where the handbook does not match this version

1. `SELECT part, location ... FROM stock_stockitem` fails. The columns are `part_id`
   and `location_id`.
2. `company_supplierpart` and `company_supplierpricebreak` do not exist. The tables are
   `part_supplierpart` and `part_supplierpricebreak`.
3. `build_builditem` has `build_line_id`, not `build`; join `build_buildline` to reach
   the build.
4. The BOM API is `/api/bom/`, not `/api/part/bom/`.
5. PO "place" is `/api/order/po/<id>/issue/`; `place/` answers 404.
6. PO receive items use `line_item`, not `pk`.
7. A full receipt closes the order by itself (status 30). The extra `complete/` call
   may answer 400.
8. Build allocation items need `build_line` and `stock_item`, not the BOM item `pk`.
9. Completing build outputs is a background task. The API answers 200 with a
   `task_id`, and the worker fills `completed` a few seconds later.
10. Outputs must carry `serial_numbers` when the BOM holds a trackable part, even if
    the assembly itself is not trackable. One output row per serial.
11. `finish/` closes the build (status 40). Without full allocation, pass
    `accept_unallocated`.
12. Stock create takes `serial_numbers`; a `serial` field is ignored.
13. The stock transfer endpoint does not reject a quantity larger than the row holds.
    It moves the whole row and answers 201. Do not use it as a negative test.
14. A new company is created with `is_supplier` true. Set the role flags explicitly.
15. `/home/inventree/gunicorn.conf.py` holds the worker formula. The bind address comes
    from the start command: `gunicorn -c ./gunicorn.conf.py ... -b ${INVENTREE_WEB_ADDR}:...`.
16. `config_template.yaml` is in the source tree, not in the running image.
17. The source pins API version 595, but the running `stable` image is 1.7.6 with API
    version 570. Record both numbers when you work with integrations.
18. The stock count action is `/api/stock/count/`. `/api/stock/StockCount/` answers 404.
    Its items take `pk`, not `item`.
19. The staff `total` on a list page is `count`; `next`/`previous` are full URLs
    (limit/offset), as the handbook says.
20. PO references must match `PO-<digits>`; `L12A-...` is refused.
21. The plugin app is only added to `INSTALLED_APPS` when the global setting
    `ENABLE_PLUGINS_APP` is on, and the plugin is activated with
    `PATCH /api/plugins/<key>/activate/` (POST answers 405).
22. Plugin tables with no migrations are created by
    `manage.py migrate --run-syncdb`; with an empty `migrations/` package you must run
    `makemigrations` first.
23. `/api/plugins/<slug>/settings/` lists settings; the slug is the plugin key
    (`arivien-autopilot`).

## Repeat a lab

```bash
cd ~/Downloads/inventree-setup/labs
source ~/inventree-lab/evidence/.lab_env
export CONTAINER_DIR=~/inventree-lab/inventree-src/contrib/container
python3 run_labs.py 05 06 07
```

All labs: `python3 run_labs.py` (runs 01 to 23; about 15 minutes).
