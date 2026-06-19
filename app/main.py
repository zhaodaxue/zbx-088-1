import os
import csv
import json
import errno
from datetime import datetime
from collections import defaultdict
from flask import Flask, render_template, request, jsonify

try:
    import fcntl

    def _lock_file(fd):
        fcntl.flock(fd.fileno(), fcntl.LOCK_EX)

    def _unlock_file(fd):
        fcntl.flock(fd.fileno(), fcntl.LOCK_UN)
except ImportError:
    try:
        import msvcrt

        def _lock_file(fd):
            fd.seek(0)
            msvcrt.locking(fd.fileno(), msvcrt.LK_LOCK, 1)

        def _unlock_file(fd):
            fd.seek(0)
            msvcrt.locking(fd.fileno(), msvcrt.LK_UNLCK, 1)
    except ImportError:
        def _lock_file(fd):
            pass

        def _unlock_file(fd):
            pass

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)
DATA_DIR = os.environ.get("APP_DATA_DIR", os.path.join(PROJECT_ROOT, "data"))
STATE_FILE = os.path.join(DATA_DIR, ".app_state.json")
DEFAULT_CSV = os.path.join(DATA_DIR, "sample.csv")
UPLOAD_CSV = os.path.join(DATA_DIR, "upload.csv")

DEFAULT_STATE = {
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


def _acquire_lock():
    os.makedirs(DATA_DIR, exist_ok=True)
    lock_path = os.path.join(DATA_DIR, ".lock")
    lock_fd = open(lock_path, "a+")
    _lock_file(lock_fd)
    return lock_fd


def _release_lock(lock_fd):
    try:
        _unlock_file(lock_fd)
    finally:
        lock_fd.close()


def read_state():
    try:
        if not os.path.exists(STATE_FILE):
            return dict(DEFAULT_STATE)
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        agg = {}
        for k, v in data.get("agg_flat", {}).items():
            parts = k.split("||")
            if len(parts) == 3:
                try:
                    agg[(parts[0], int(parts[1]), parts[2])] = v
                except (ValueError, TypeError):
                    continue
        return {
            "rows": data.get("rows", []),
            "agg": agg,
            "all_slots": data.get("all_slots", []),
            "docks": data.get("docks", []),
            "import_report": data.get("import_report", {}),
        }
    except Exception:
        return dict(DEFAULT_STATE)


def write_state(state):
    os.makedirs(DATA_DIR, exist_ok=True)
    agg_flat = {"||".join(str(x) for x in k): v for k, v in state["agg"].items()}
    payload = {
        "rows": state["rows"],
        "agg_flat": agg_flat,
        "all_slots": state["all_slots"],
        "docks": state["docks"],
        "import_report": state["import_report"],
    }
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, STATE_FILE)


def parse_csv(filepath):
    rows = []
    skipped_missing = 0
    skipped_bad_ts = 0
    with open(filepath, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for raw in reader:
            ts_val = (raw.get("timestamp") or "").strip()
            dk_val = (raw.get("dock_id") or "").strip()
            if not ts_val or not dk_val:
                skipped_missing += 1
                continue
            dt = None
            for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
                try:
                    dt = datetime.strptime(ts_val, fmt)
                    break
                except ValueError:
                    continue
            if dt is None:
                skipped_bad_ts += 1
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

    total_rows = len(rows) + skipped_missing + skipped_bad_ts
    return {
        "rows": rows,
        "agg": dict(agg),
        "all_slots": all_slots,
        "docks": docks,
        "import_report": {
            "total_rows": total_rows,
            "valid_rows": len(rows),
            "skipped_rows": skipped_missing + skipped_bad_ts,
            "skipped_missing": skipped_missing,
            "skipped_bad_timestamp": skipped_bad_ts,
        },
    }


def load_and_save(filepath):
    lock_fd = _acquire_lock()
    try:
        state = parse_csv(filepath)
        write_state(state)
        return state["import_report"]
    finally:
        _release_lock(lock_fd)


def _init_state():
    lock_fd = _acquire_lock()
    try:
        if os.path.exists(STATE_FILE) and os.path.getsize(STATE_FILE) > 0:
            return
        if os.path.exists(DEFAULT_CSV):
            state = parse_csv(DEFAULT_CSV)
            write_state(state)
        else:
            write_state(dict(DEFAULT_STATE))
    except Exception:
        try:
            write_state(dict(DEFAULT_STATE))
        except Exception:
            pass
    finally:
        _release_lock(lock_fd)


_init_state()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/upload", methods=["POST"])
def upload():
    if "file" not in request.files:
        return jsonify({"error": "未选择文件，请选择 CSV 文件后再上传"}), 400
    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "文件名不能为空"}), 400
    if not f.filename.lower().endswith(".csv"):
        return jsonify({"error": "仅支持 .csv 格式的文件，当前文件：" + f.filename}), 400
    os.makedirs(DATA_DIR, exist_ok=True)
    try:
        f.save(UPLOAD_CSV)
    except OSError as e:
        if e.errno == errno.EROFS:
            return jsonify({"error": "数据目录为只读，无法写入上传文件。请检查 Docker Compose volume 挂载是否去掉了 :ro 选项"}), 500
        return jsonify({"error": "保存文件失败：" + str(e)}), 500
    except Exception as e:
        return jsonify({"error": "保存文件失败：" + str(e)}), 500
    try:
        report = load_and_save(UPLOAD_CSV)
        return jsonify(report)
    except Exception as e:
        return jsonify({"error": "解析 CSV 失败：" + str(e)}), 400


@app.route("/api/docks")
def docks():
    state = read_state()
    return jsonify(state["docks"])


@app.route("/api/heatmap/<dock_id>")
def heatmap(dock_id):
    state = read_state()
    all_slots = state["all_slots"]
    agg = state["agg"]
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
        try:
            wd_int = int(wd) if isinstance(wd, str) else wd
        except (ValueError, TypeError):
            continue
        if st not in slot_index:
            continue
        records.append([wd_int, slot_index[st], cnt])

    return jsonify({"slots": all_slots, "data": records, "max_count": mx})


@app.route("/api/events/<dock_id>/<weekday>/<slot_time>")
def events(dock_id, weekday, slot_time):
    try:
        wd = int(weekday)
    except (ValueError, TypeError):
        return jsonify({"error": "weekday 参数非法，必须是 0-6 的整数，当前值：" + str(weekday)}), 400
    if wd < 0 or wd > 6:
        return jsonify({"error": "weekday 超出范围，必须在 0（周一）到 6（周日）之间，当前值：" + str(wd)}), 400
    state = read_state()
    result = []
    for r in state["rows"]:
        if (
            r["dock_id"] == dock_id
            and r["event_type"] == "borrow"
            and int(r["weekday"]) == wd
            and r["slot_time"] == slot_time
        ):
            result.append({
                "timestamp": r["timestamp"],
                "dock_id": r["dock_id"],
                "event_type": r["event_type"],
            })
    result.sort(key=lambda x: x["timestamp"])
    return jsonify(result)


@app.route("/api/import-report")
def import_report():
    state = read_state()
    return jsonify(state.get("import_report", {}))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
