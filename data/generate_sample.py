"""
Seeded generator for the SYNTHETIC sample used by this repository.

Nothing here is real data. The trip file mirrors the column layout of the
NYC-TLC-style yellow-taxi schema that the Kaggle dataset
`diishasiing/revenue-for-cab-drivers` (file `data.csv`) is described as using.
The column list is ASSUMED from the dataset description - verify after download.

Three supporting files are SIMULATED ENRICHMENT that do not exist in the Kaggle
dataset (public TLC trip records carry no driver or vehicle identifiers):
  - taxi_zone_lookup_sample.csv  : zone reference (stands in for the public TLC zone lookup)
  - fleet_trip_log_sample.csv    : telematics match of trip -> driver_id / vehicle_id
  - fleet_shift_sample.csv       : vehicle shift windows (for utilization)

Known data-quality defects are injected on purpose and written to
dq_injection_manifest.json so tests/validate.py can assert the quarantine logic.

Usage:  python data/generate_sample.py            (writes to data/sample/)
"""
import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

SEED = 20240101
N_TRIPS = 460
OUT = Path(__file__).resolve().parent / "sample"

TRIP_COLUMNS = [
    "VendorID", "tpep_pickup_datetime", "tpep_dropoff_datetime", "passenger_count",
    "trip_distance", "RatecodeID", "store_and_fwd_flag", "PULocationID", "DOLocationID",
    "payment_type", "fare_amount", "extra", "mta_tax", "tip_amount", "tolls_amount",
    "improvement_surcharge", "total_amount", "congestion_surcharge",
]

BOROUGHS = ["Manhattan"] * 8 + ["Queens"] * 4 + ["Brooklyn"] * 4 + ["Bronx"] * 2 + ["EWR"] + ["Staten Island"]
HOUR_WEIGHTS = [2, 1, 1, 1, 1, 2, 4, 7, 9, 7, 5, 5, 6, 6, 6, 7, 8, 10, 10, 9, 7, 6, 4, 3]


def money(x: float) -> float:
    return round(x + 1e-9, 2)


def write_csv(path: Path, rows: list, fields: list) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    rng = random.Random(SEED)
    OUT.mkdir(parents=True, exist_ok=True)

    # ---- zone reference -------------------------------------------------
    zones = []
    for i, b in enumerate(BOROUGHS, start=1):
        service = "Airports" if b == "EWR" else ("Yellow Zone" if b == "Manhattan" else "Boro Zone")
        zones.append({"LocationID": i, "Borough": b, "Zone": f"{b.replace(' ', '')}-Z{i:02d}", "service_zone": service})
    write_csv(OUT / "taxi_zone_lookup_sample.csv", zones, list(zones[0]))
    zone_ids = [z["LocationID"] for z in zones]
    manhattan = [z["LocationID"] for z in zones if z["Borough"] == "Manhattan"]

    # ---- trips ----------------------------------------------------------
    start = datetime(2024, 1, 1)
    trips = []
    for _ in range(N_TRIPS):
        day = rng.randint(0, 13)
        hour = rng.choices(range(24), weights=HOUR_WEIGHTS)[0]
        pickup = start + timedelta(days=day, hours=hour, minutes=rng.randint(0, 59), seconds=rng.randint(0, 59))
        dist = round(min(rng.lognormvariate(0.6, 0.7), 30.0), 2)
        speed_mph = rng.uniform(7, 22) if 7 <= hour <= 19 else rng.uniform(14, 30)
        duration_min = max(2.0, dist / speed_mph * 60 + rng.uniform(0, 4))
        dropoff = pickup + timedelta(minutes=duration_min)
        rate = 2 if rng.random() < 0.03 else 1
        fare = 70.0 if rate == 2 else money(3.0 + 1.75 * dist + 0.35 * duration_min)  # illustrative tariff
        extra = 2.5 if (hour >= 20 or hour < 6) else (1.0 if 16 <= hour < 20 else 0.0)
        payment = rng.choices([1, 2, 3, 4], weights=[72, 25, 2, 1])[0]
        tip = money(fare * rng.uniform(0.12, 0.25)) if payment == 1 else 0.0
        tolls = 6.94 if (rate == 2 or (dist > 12 and rng.random() < 0.5)) else 0.0
        pu = rng.choice(manhattan) if rng.random() < 0.65 else rng.choice(zone_ids)
        do = rng.choice(manhattan) if rng.random() < 0.55 else rng.choice(zone_ids)
        cong = 2.5 if (pu in manhattan or do in manhattan) else 0.0
        mta, imp = 0.5, 1.0
        total = money(fare + extra + mta + tip + tolls + imp + cong)
        trips.append({
            "VendorID": rng.choice([1, 2, 2]), "tpep_pickup_datetime": pickup, "tpep_dropoff_datetime": dropoff,
            "passenger_count": rng.choices([1, 2, 3, 4, 5, 6], weights=[70, 15, 5, 3, 4, 3])[0],
            "trip_distance": dist, "RatecodeID": rate, "store_and_fwd_flag": "Y" if rng.random() < 0.01 else "N",
            "PULocationID": pu, "DOLocationID": do, "payment_type": payment, "fare_amount": fare, "extra": extra,
            "mta_tax": mta, "tip_amount": tip, "tolls_amount": tolls, "improvement_surcharge": imp,
            "total_amount": total, "congestion_surcharge": cong,
        })

    # ---- injected defects (each on a distinct row) ----------------------
    manifest = {}
    idx = rng.sample(range(N_TRIPS), 18)
    for i in idx[0:5]:      # negative amounts (void/refund records)
        for c in ("fare_amount", "total_amount"):
            trips[i][c] = -abs(trips[i][c])
    manifest["NEG_AMOUNT"] = 5
    for i in idx[5:9]:      # dropoff before pickup
        t = trips[i]
        t["tpep_dropoff_datetime"] = t["tpep_pickup_datetime"] - timedelta(minutes=5)
    manifest["BAD_DURATION"] = 4
    for i in idx[9:12]:     # unknown pickup zone
        trips[i]["PULocationID"] = 999
    manifest["UNKNOWN_ZONE"] = 3
    for i in idx[12:15]:    # implausible distance
        trips[i]["trip_distance"] = 450.0
    manifest["BAD_DISTANCE"] = 3
    for i in idx[15:18]:    # exact duplicates (re-delivered file rows)
        trips.append(dict(trips[i]))
    manifest["EXACT_DUPLICATES"] = 3
    rng.shuffle(trips)

    rows = []
    for t in trips:
        row = dict(t)
        for c in ("tpep_pickup_datetime", "tpep_dropoff_datetime"):
            row[c] = row[c].strftime("%Y-%m-%d %H:%M:%S")
        rows.append(row)
    write_csv(OUT / "trips_sample.csv", rows, TRIP_COLUMNS)

    # ---- simulated fleet enrichment ------------------------------------
    drivers = [f"D{n:03d}" for n in range(1, 25)]
    vehicles = [f"V{n:03d}" for n in range(1, 19)]
    driver_vehicle = {d: vehicles[k % len(vehicles)] for k, d in enumerate(drivers)}
    unique_trips = {}
    for t in trips:
        unique_trips[(t["VendorID"], t["tpep_pickup_datetime"], t["PULocationID"])] = t
    log, unmatched, used_vehicle_days = [], 0, set()
    for (vendor, pickup, pu) in sorted(unique_trips, key=lambda k: (k[1], k[0], k[2])):
        if rng.random() < 0.06:       # telematics gap -> Unknown member in gold
            unmatched += 1
            continue
        d = rng.choice(drivers)
        v = driver_vehicle[d]
        used_vehicle_days.add((v, pickup.date()))
        log.append({"vendor_id": vendor, "pickup_datetime": pickup.strftime("%Y-%m-%d %H:%M:%S"),
                    "pickup_location_id": pu, "driver_id": d, "vehicle_id": v})
    manifest["FLEET_UNMATCHED_KEYS"] = unmatched
    write_csv(OUT / "fleet_trip_log_sample.csv", log, list(log[0]))

    shifts = []
    for v, d in sorted(used_vehicle_days):
        s = datetime.combine(d, datetime.min.time()) + timedelta(hours=6)
        shifts.append({"vehicle_id": v, "shift_date": d.isoformat(),
                       "shift_start": s.strftime("%Y-%m-%d %H:%M:%S"),
                       "shift_end": (s + timedelta(hours=12)).strftime("%Y-%m-%d %H:%M:%S")})
    write_csv(OUT / "fleet_shift_sample.csv", shifts, list(shifts[0]))

    manifest.update({"seed": SEED, "trip_rows_written": len(trips), "unique_trip_rows": N_TRIPS})
    (OUT / "dq_injection_manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
