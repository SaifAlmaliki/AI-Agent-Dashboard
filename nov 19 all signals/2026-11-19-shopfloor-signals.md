# 19 Nov 2026 shopfloor signals

Context note for `_Clone__MAA_Query.csv` in this folder. Read this before re-scanning the CSV. The file is 5.4 GB.

## What this file is

One bronze extract of PowerCo site SZ shopfloor traffic for the morning of 19 Nov 2026. Machines talk to MES on an MAA contract, and process values flow one-way to a data platform.

| Fact | Value |
|---|---|
| File | `_Clone__MAA_Query.csv` |
| Rows | 2,043,034 |
| Size | 5.4 GB |
| Calendar partition | `year=2026`, `month=11`, `day=19` on every row |
| Window (UTC) | 2026-11-19 06:11:44 → 12:22:56 |
| Window (Berlin) | 07:11 → 13:23 |
| Source | Azure Event Hub `evhns-shopfloor-…-qa`, topic recorded per row |
| Topics | `evh-timeseries` 1,501,670 · `evh-events` 541,364 |
| Partitions | 0–3, about 510,700 rows each |
| `valid` | true 2,043,019 · false 15 |
| `_rescued_data` | null on every row |
| Rate | about 330,000 messages/hour, about 5,500/minute |

The 12:00 UTC hour is short because the extract stops at 12:22. The line is still sending at the cutoff. Timeseries stays near 240,000 messages per full hour. The event topic climbs from about 44,000 in the opening hour to 115,000 in the 11:00 hour. The morning gets busier in alarms and transactions. The sensor rate stays flat.

This is the QA hub, with real PLCs in the loop. Dummy orders (`1111111111`, `test_cleaning`, `test_wrapping`, `2nd_Filing_HC_Order`) sit next to real SAP-style orders (`0000058122_0080_0`).

## Clocks

- `gateway_ts` is Unix epoch milliseconds, real UTC.
- `eventhub_ts` and `timestamp` are UTC receive time, usually within 100 ms of `gateway_ts`. A few percent of samples show the gateway clock ahead of the hub.
- `gateway_ts_berlin` is that same instant in Europe/Berlin with a `Z` suffix. Treating it as UTC makes every event look one hour late.
- `landing_ts` and `bronze_ts` match. Bronze lands about 1–5 seconds after the hub.

## Addresses and the `mcap` column

Equipment ids look like `de.sz.cp:1.stacking:8.machine` and `de.sz.fa:1.fa-system:1.final-inspection:…`.

- `de.sz` — PowerCo site SZ
- `cp` — cell production (1,839,013 endpoint hits)
- `fa` — cell finishing (204,017)
- 619 distinct equipment addresses (stations, cameras, valves, unwinders, carriers — not 619 machines)

`mcap` is the message-contract name. In this extract it is 1:1 with `payload_type` (MCAP05 is only type 46, MCAP01-02 is only type 33). It is not a production line. A handful of integration-test rows use the literal mcap value `similar to MCAP08-01 without order ID`.

## Envelope

Each row is one MAA message. `value` is JSON `{ meta, data }`.

- `interface_class_id` 0 — equipment publish. `http_code` is 0.
- `interface_class_id` 1 — MES answer. Same `event_id` as the request.
- MES status: **204** empty accept (250,448), **200** answer with a body (15,369), **400** business reject (608), **412** `MAA request validation failed` (4,245). Eight rows have a null http code.
- Counts: equipment→dataplatform 1,501,670 · equipment→MES 270,686 · MES→equipment 270,670. Requests and answers pair. About 1.8% of MES answers are 400 or 412.
- Eight further messages go to `de.sz.traceability` (types 76 and 77) and skip this envelope. Source on the type 77 rows is `INTEGRATION_TEST`.

## Process the bus covers

One cell line, end to end.

**Electrode (anode and cathode).** Mixing (powder, solvent, slurry mixer, slurry buffers), coating (unwinder, mass-loading sensor, CCD), baking, calendering, notching (unwinder, rewinder, full-width CCD).

**Assembly.** Stacking (machine numbers into the high 20s), foil welding, mylar wrap, can insertion, hot press, cathode-adapter welding, lid-can welding, first leak test, X-ray, NG sorting 1–4.

**Finishing.** First and second electrolyte fill, nail insertion, final seal, second leak test, OCV, vacuum bake, humidity test, plasma and brush cleaning, wrap, surface inspection, VW label, sort and pack.

Loudest station families by message volume: stacking, cell-assembly (foil welding, lid-can welding, mylar, can insertion, first leak, adapter welding, hot press), anode notching, anode calendering, anode baking, cathode notching, cathode coating, FA second leak and final seal, cleaning, first filling.

## Identity model

A cell changes id as it moves.

| Layer | Shape | Example pattern |
|---|---|---|
| In-line workpiece | `sz1.s{station}.st{track}.{date}-{serial}` | `sz1.s2.st2.20261119-0191` |
| PowerCo data matrix | `#SEMMO…#{date}#SZ…` | cell id once it exists |
| VW customer label | field `vw_code` / `vw_code_after_patch` | applied at final inspection |
| Carrier | `SFSZ-CP1-SA00-EQ-…` fixture, `EVWF` / `EVWO` / `EVWA` tray | workpiece carrier (WPC) |
| Slurry lot | `sz1.am1.slm{n}.1.{date}-{seq}` | mixing |
| Other material | coating roll ids, separator reel `1JUN…` | intakes and unwinders |
| MES order | `00000xxxxx_{op}_{split}` | also dummy and named test orders |

## Message catalog

Names below are readings of the payloads. The repo has no official MAA dictionary.

### Telemetry

| Type | MCAP | Rows | Meaning |
|---|---|---|---|
| 46 | MCAP05 | 1,501,670 | Process values, equipment → `dataplatform`, topic `evh-timeseries`. No MES reply. 1,472 signal names. Each point has value, name, setpoint, limits, `orig_ts`. |

Loudest tags: `plc_current_cycletime`, separator tension, cutter and traction air speed, dust extraction, unwinding tension, vacuum boxes, weld negative pressure, chiller flow, running metres. **63%** of type 46 messages (950,298) still contain tags named `deprecated_…`. Old and new names are published together. In sampled type 46 bodies, setpoint and limits were 0. Real limits show up on result contracts (bake, cleaning, double-stack), not on this firehose.

### Alarms and mode

| Type | MCAP | Rows | Meaning |
|---|---|---|---|
| 33 | MCAP01-02 | 440,651 | Alert raise/reset. Half are the MES ack. Machine side: 110,209 active, 110,122 reset. Types: alarm 165,057, info 40,642, warning 14,633. About 4,112 rejected with 412. |
| 34 | MCAP01-03 | 7,936 | Operating mode. Automatic 2,815, manual 1,105, step 30. More `mode_deactivated` (2,326) than `mode_activated` (1,647). |

Alarm noise concentrates on stacking: duplex sheet detection left disabled, GRAPH interlocks, HMI link down, Siemens CPU session abort (`6ES7 514-2SN03-0AB0`, a 1514SP), hot-knife life exceeded, tape surplus, Balluff IO-Link undervoltage (BNI), pairing-manipulator step fault. Active and reset counts are nearly equal, so alarms are cycling. The leftover gap is mostly alarms (about 2,100 more activations than resets in the window).

81% of `evh-events` is type 33. Genealogy and quality are the other ~100,000 event-topic rows (about 50,000 request/answer pairs).

### Orders, ids, material

| Type | Role |
|---|---|
| 38 | Machine asks the active order (86). MES returns `order_id` with HTTP 200. |
| 42 | Station asks the next workpiece id (5,179). MES returns an `sz1…` identifier. HTTP 400 `order not found` for equipment 167 and 168. |
| 43 | Final inspection sends a PowerCo serial to `request-customer-label` (2,346). MES returns the VW identifier string. |
| 49 | Material id and amount from a valve or unwinder (322). HTTP 400 `material not found` for anode slurry lots dated 13–17 Nov. Reported amount is often 0. |
| 51 | Material id, amount, target amount (132). MES may return `expiry_date`. Many 412 validation failures. |
| 55 | Separator (and similar) intake. MES returns `material_id` and remaining `quantity` (70). |
| 83 | Same shape as 55, aimed at the coating unwinder (16). |
| 48 | Solvent/binder batch transfer: transferred batch, target amount, intermix (6). MES returns expiry. |
| 53, 54, 63, 73 | Coil position. `wpc_id` (coil id such as `101589#0184` or `401561#0170`) plus `running_meter`. 63 also carries `plc_timestamp` and `order_id`. |

### Carriers and genealogy

| Type | Role |
|---|---|
| 60 | Workpiece ids leaving a jig (X-ray outfeed). MES acks 204 (5,950). |
| 64 | Tray of cells at OCV-3 outfeed / filling-tray transfer (30). |
| 65 | Carrier infeed: `wpc_id` plus workpiece positions (1,694). Hot press and similar. |
| 69 | Carrier id only, wrapping infeed (56). |
| 70 | Carrier outfeed content (5,258). |
| 71 | MES pushes the carrier contents and each part's ok/ng to the station (6,216). States seen: ok 8,081, undefined 65, ng 65. |
| 75 | NG sorter reports the cells it loaded (148). |
| 80 | Cells placed on a baking tray (6). |

### Routing, weights, results

| Type | Role | Outcome in this window |
|---|---|---|
| 56 | Second filling asks MES for first-fill weights (390). Body has empty-cell weight and filled-cell weight per workpiece. | — |
| 57 | MES tells a station `part_state` and `ng_reason_*` / `nok_bits_*` (9,020). | ok 2,875 · ng 245 (about 8% ng) |
| 72 | MES tells a station whether the part is for it: `part_for_station`, `part_state`, `rework_cycle`, `working_code` (7,276). | ok 3,585 · ng 52 |
| 58 | Inspection / process result upload (34,804). Final-inspection surface checks (bubbles, scratches) with limits. Large bodies: 1,827 over 100 KB. | ok 33,436 · ng 2,168 · scrap 244 · undefined 7 (about 6.7% not ok) |
| 59 | CCD events along the electrode web (5,487 messages). Each message holds several metre-marks with `ccd_system_area_state` and bitmask `ng_code`. | events: ng 12,846 · ok 12,734. This is web segments, not cell yield. Code 256 is the most common; other codes are bit masks (1, 16, 32, and large 2^n values). |
| 62 | Label result, including `vw_code_after_patch` (4,920). `mcap` blank. | ok 4,195 · ng 26. HTTP 400 × 538, including `cell id (PowerCo DMC)` not found for placeholder ids `OP630_1_1_PART_ID_…`. |
| 79 | Cleaning station result (1,270). Order `test_cleaning`. | ok 635 (the machine-side half) |
| 74 | Baking chamber result (6): oven, chamber, program, duration, temperature avg/min/max, vacuum, per-tray state. | Order `CellBaking_HC_202606`, program `CRF202601142`. Sample chamber near 88 °C, setpoint 85, duration 510. |
| 81 | Humidity test (2). Can mark `state: scrap`. | One scrap in the sample. |
| 82 | Double-stack geometry at foil welding (1,831): angular offset and servo X/Y/R with limits. | — |
| 76 | OCV k-value to `de.sz.traceability` (4). Fields `k_value`, `fitted_k_value`, `dynamic_k_value`, `powerco_dmc`. | Integration-test shape. `powerco_dmc` = `INTEGRATION_TEST`. |
| 77 | Defect release to traceability (4). Sample defect `hot-press hi-pot-test defect` with `state: release`. | Source `INTEGRATION_TEST`. |

## Reading of this morning

The factory path is complete and the handshake is healthy. The data platform is already receiving the process-value stream from coating through weld.

The run looks like line integration on the QA hub. The single biggest order id is the dummy `1111111111` (4,411 messages). Stations are being switched between automatic and manual. Stacking is the alarm source. Anode slurry lots from the previous days are refused as unknown. Electrode CCD flags about half of the web segments it reports. Final inspection sits near 7% ng or scrap. Labeling fails where the PowerCo data-matrix id is not in MES yet.

## How to use this as context

Keep three streams separate:

1. **Type 46** — process behavior (cycle time, tension, vacuum, flow, running metres). Ignore or map `deprecated_` names before trending.
2. **Type 33** — what the PLCs think is wrong. Pair active with reset on `(equipment, alert_number)`. Stacking dominates.
3. **Event contracts** — where each cell went and how it was judged. Trace with 42, 43, 58, 59, 62, 70, 71. Weights and material use 49, 51, 55, 56.

Do not treat `gateway_ts_berlin` as UTC. Do not treat `mcap` as a line id. Do not treat CCD ng rate as cell yield. Do not read type 46 setpoints as real limits until a given tag is checked. The file is not time-sorted; last-row state is not the latest state.
