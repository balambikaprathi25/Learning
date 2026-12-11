# Module 01: End-to-End Component Funnel & Recall Chain

## 1. Stock Item State for Batch RB-2291
 id | part_id | location_id |  quantity  |  batch  | serial 
----+---------+-------------+------------+---------+--------
  2 |       1 |           5 | 1000.00000 | RB-2291 | 
  1 |       1 |           5 | 9000.00000 | RB-2291 | 
(2 rows)


## 2. Build Consumption / Allocation Trace (build_builditem)
 id | build_id | stock_item_id | quantity 
----+----------+---------------+----------
(0 rows)


## 3. Failure Simulation: Receive/Add Stock into Non-Existent Location (99999)
{"location":["Invalid pk \"99999\" - object does not exist."]}
HTTP_STATUS:400

## 4. Completed Lab 01 Recall Chain (Stock Item 1 -> Build 1 -> Serials 2001-2005)
 id | part_id | location_id |  quantity  |  batch  
----+---------+-------------+------------+---------
  1 |       1 |           5 | 9000.00000 | RB-2291
(1 row)

 id | part_id | serial | is_building 
----+---------+--------+-------------
 15 |       3 | 2001   | t
 16 |       3 | 2002   | t
 17 |       3 | 2003   | t
 18 |       3 | 2004   | t
 19 |       3 | 2005   | t
(5 rows)

