import os
import csv
from datetime import datetime
from collections import defaultdict
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")

app_data = {
    "rows": [],
    "agg": {},
    "all_slots": [],
    "docks": [],
    "import_report": {},
}


def _snap_to_15min(dt):
    m = dt.minute
    snapped = m - (m % 15)
    return dt.replace(minute=snapped, second=0, microsecond=0)


def _slot_key(dt):
    s = _snap_to_15min(dt)
    return s.strftime("%H:%M")


def load_csv(filepath):
    rows = []
    skipped = 0
    with open(filepath, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for raw in reader:
            ts_val = (raw.get("timestamp") or "").strip()
            dk_val = (raw.get("dock_id") or "").strip()
            if not ts_val or not dk_val:
                skipped += 1
                continue
            try:
                dt = datetime.strptime(ts_val, "%Y-%m-%d %H:%M")
            except ValueError:
                try:
                    dt = datetime.strptime(ts_val, "%Y-%m-%dT%H:%M")
                except ValueError:
                    skipped += 1
                    continue
            evt = (raw.get("event_type") or "").strip().lower()
            slot = _slot_key(dt)
            weekday = dt.weekday()
            rows.append({
                "timestamp": dt.strftime("%Y-%m-%d %H:%M"),
                "dock_id": dk_val,
                "event_type": evt,
                "weekday": weekday,
                "slot_time": slot,
            })

    agg = defaultdict(int)
    for r in rows:
        if r["event_type"] == "borrow":
            agg[(r["dock_id"], r["weekday"], r["slot_time"])] += 1

    slot_set = set()
    dock_set = set()
    for r in rows:
        slot_set.add(r["slot_time"])
        dock_set.add(r["dock_id"])

    all_slots = sorted(slot_set, key=lambda t: (int(t.split(":")[0]), int(t.split(":")[1])))
    docks = sorted(dock_set)

    app_data["rows"] = rows
    app_data["agg"] = dict(agg)
    app_data["all_slots"] = all_slots
    app_data["docks"] = docks
    app_data["import_report"] = {
        "total_rows": len(rows) + skipped,
        "valid_rows": len(rows),
        "skipped_rows": skipped,
    }


sample_path = os.path.join(DATA_DIR, "sample.csv")
if os.path.exists(sample_path):
    load_csv(sample_path)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/upload", methods=["POST"])
def upload():
    if "file" not in request.files:
        return jsonify({"error": "no file"}), 400
    f = request.files["file"]
    if not f.filename.endswith(".csv"):
        return jsonify({"error": "only csv"}), 400
    tmp = os.path.join(DATA_DIR, "upload.csv")
    f.save(tmp)
    load_csv(tmp)
    return jsonify(app_data["import_report"])


@app.route("/api/docks")
def docks():
    return jsonify(app_data["docks"])


@app.route("/api/heatmap/<dock_id>")
def heatmap(dock_id):
    all_slots = app_data["all_slots"]
    agg = app_data["agg"]
    if not all_slots or not agg:
        return jsonify({"slots": [], "data": [], "max_count": 0})

    slot_index = {s: i for i, s in enumerate(all_slots)}
    records = []
    mx = 0
    for (dk, wd, st), cnt in agg.items():
        if dk != dock_id:
            continue
        if cnt > mx:
            mx = cnt
        records.append([wd, slot_index[st], cnt])

    return jsonify({"slots": all_slots, "data": records, "max_count": mx})


@app.route("/api/events/<dock_id>/<weekday>/<slot_time>")
def events(dock_id, weekday, slot_time):
    wd = int(weekday)
    result = []
    for r in app_data["rows"]:
        if r["dock_id"] == dock_id and r["event_type"] == "borrow" and r["weekday"] == wd and r["slot_time"] == slot_time:
            result.append({
                "timestamp": r["timestamp"],
                "dock_id": r["dock_id"],
                "event_type": r["event_type"],
            })
    result.sort(key=lambda x: x["timestamp"])
    return jsonify(result)


@app.route("/api/import-report")
def import_report():
    return jsonify(app_data["import_report"])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
