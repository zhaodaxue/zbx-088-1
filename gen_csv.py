import csv
import random
from datetime import datetime, timedelta

random.seed(42)
dock_ids = ["A01", "A02", "B01", "B02", "C01"]
start = datetime(2026, 6, 1)
end = datetime(2026, 6, 14)

peak_hours_borrow = [(7, 9), (17, 19)]
peak_hours_return = [(8, 10), (18, 20)]

rows = []
current = start
while current < end:
    for dock in dock_ids:
        hour = current.hour
        weekday = current.weekday()
        is_weekend = weekday >= 5

        if is_weekend:
            borrow_prob = 0.08
            return_prob = 0.07
        else:
            borrow_prob = 0.05
            return_prob = 0.05
            for lo, hi in peak_hours_borrow:
                if lo <= hour < hi:
                    borrow_prob = 0.25
            for lo, hi in peak_hours_return:
                if lo <= hour < hi:
                    return_prob = 0.22

        if 0 <= hour < 6:
            borrow_prob *= 0.1
            return_prob *= 0.1

        if random.random() < borrow_prob:
            rows.append([current.strftime("%Y-%m-%d %H:%M"), dock, "borrow"])
        if random.random() < return_prob:
            rows.append([current.strftime("%Y-%m-%d %H:%M"), dock, "return"])

    current += timedelta(minutes=15)

bad_rows = [
    ["", "A01", "borrow"],
    ["2026-06-05 08:30", "", "return"],
    ["", "", "borrow"],
    ["2026-06-10 14:15", "", "return"],
    ["", "C01", "borrow"],
]

with open("data/sample.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["timestamp", "dock_id", "event_type"])
    w.writerows(rows)
    w.writerows(bad_rows)

print(f"Generated {len(rows)} valid rows + {len(bad_rows)} bad rows")
