"""Quick checks for the stint tracker. Standard library only; Python 3.9+.

    python tools/stint_check.py                       # outbox status + newest car's timeline
    python tools/stint_check.py recent                # cars that sent events most recently
    python tools/stint_check.py timeline 86593512 2   # one car's timeline (session_id car_idx)
    python tools/stint_check.py outbox                # unsent events on this PC

API URL and key come from STINT_API_URL / STINT_API_KEY, or else from
ingester/appsettings.json (ApiBaseUrl / ApiKey). The key is never printed.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUTBOX = Path(os.environ.get("LOCALAPPDATA", "")) / "StintTracker" / "outbox"


# ---------- API ----------


def load_config() -> tuple[str, str]:
    url, key = os.environ.get("STINT_API_URL"), os.environ.get("STINT_API_KEY")
    if url and key:
        return url.rstrip("/"), key

    settings = REPO / "ingester" / "appsettings.json"
    try:
        cfg = json.loads(settings.read_text(encoding="utf-8-sig"))
        return cfg["ApiBaseUrl"].rstrip("/"), cfg["ApiKey"]
    except (OSError, KeyError, json.JSONDecodeError) as e:
        sys.exit(f"No API config: set STINT_API_URL and STINT_API_KEY, or check {settings} ({e})")


def get(path: str):
    base, key = load_config()
    req = urllib.request.Request(base + path, headers={"X-API-Key": key})
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:200]
        sys.exit(f"API error {e.code} for {path}: {detail}")
    except urllib.error.URLError as e:
        sys.exit(f"Can't reach the API ({base}): {e.reason}")


# ---------- formatting ----------


def hms(seconds) -> str:
    if seconds is None:
        return "-"
    s = int(round(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def num(value, fmt="{:.1f}") -> str:
    return "-" if value is None else fmt.format(value)


def tires(t: dict) -> str:
    changed = [k.upper() for k in ("lf", "rf", "lr", "rr") if t.get(k)]
    return " ".join(changed) if changed else "none"


# ---------- commands ----------


def cmd_recent(limit: int) -> list:
    cars = get(f"/v1/cars/recent?limit={limit}")
    if not cars:
        print("No events received yet.")
        return cars

    print(f"{'session_id':>11} {'car':>4}  {'last received (UTC)':<20} {'events':>6}  track / team / drivers")
    for c in cars:
        team = c["team_name"] or "?"
        if c["car_number"]:
            team += f" #{c['car_number']}"
        drivers = ", ".join(c["drivers"]) or "(no driver events)"
        received = c["last_received_at"].replace("T", " ")[:19]
        print(f"{c['session_id']:>11} {c['car_idx']:>4}  {received:<20} {c['event_count']:>6}  "
              f"{c['track'] or '?'} / {team} / {drivers}")
    return cars


def cmd_timeline(session_id: int, car_idx: int) -> None:
    t = get(f"/v1/sessions/{session_id}/cars/{car_idx}/timeline")
    s = t.get("session") or {}

    print(f"Session {session_id}, car {car_idx}: {s.get('track', '?')} / {s.get('team_name', '?')} #{s.get('car_number', '?')}")
    print(f"Race start {hms(t['race_start_time'])}, finish {hms(t['race_finish_time'])}")
    live = t["live"]
    driver = (live.get("driver") or {}).get("name", "nobody")
    print(f"Live: {live['location']}, driver {driver}, last update {hms(live['last_update_time'])}")

    print(f"\nStints ({len(t['stints'])})")
    for st in t["stints"]:
        laps = st["lap_numbers"]
        lap_txt = f"laps {laps[0]}-{laps[-1]} ({len(laps)})" if laps else "no laps"
        end_fuel = (st.get("end_state") or {}).get("fuel")
        print(f"  {st['number']:>2}  {st['driver']['name']:<22} {hms(st['start_time'])} -> {hms(st['end_time'])}"
              f"  ({hms(st['duration'])})  {lap_txt}  fuel {num(st['start_state']['fuel'])} -> {num(end_fuel)}"
              f"  inc {num(st['incidents'], '{}')}  end: {st['end_reason'] or 'open'}")

    print(f"\nPit stops ({len(t['pit_stops'])})")
    for p in t["pit_stops"]:
        swap = p.get("swap")
        swap_txt = f"  SWAP {swap['from_driver']['name']} -> {swap['to_driver']['name']} at {hms(swap['time'])}" if swap else ""
        print(f"  {p['number']:>2}  {p['status']:<9} pit lane {hms(p['road_enter_time'])} -> {hms(p['road_exit_time'])}"
              f" ({num(p['pit_lane_time'], '{:.0f}s')})  service {num(p['service_time'], '{:.0f}s')}"
              f"  fuel +{num(p['refuel_amount'])}  tires {tires(p['tires_changed'])}"
              f"  repairs {p['required_repair_s']:.0f}s/{p['optional_repair_s']:.0f}s{swap_txt}")

    if t["drive_throughs"]:
        print(f"\nDrive-throughs ({len(t['drive_throughs'])})")
        for d in t["drive_throughs"]:
            print(f"      {hms(d['road_enter_time'])} -> {hms(d['road_exit_time'])}{'  (tow)' if d['via_tow'] else ''}")

    laps = t["laps"]
    numbers = [lap["number"] for lap in laps]
    missing = sorted(set(range(min(numbers), max(numbers) + 1)) - set(numbers)) if numbers else []
    invalid = sum(1 for lap in laps if lap["lap_time"] is None)
    unassigned = sum(1 for lap in laps if lap["stint_number"] is None)
    print(f"\nLaps: {len(laps)} reported, {invalid} without a valid time, {unassigned} outside any stint")

    # ---------- checks ----------
    finished = t["race_finish_time"] is not None
    checks = []
    open_stops = [p["number"] for p in t["pit_stops"] if p["status"] != "complete"]
    checks.append((not open_stops or (not finished and open_stops == [t["pit_stops"][-1]["number"]]),
                   f"pit stops not complete: {open_stops}" if open_stops else "all pit stops complete"))
    partial = [p["number"] for p in t["pit_stops"] if not p["entry_observed"]]
    checks.append((not partial, f"stops with an unobserved entry: {partial}" if partial else "every stop's entry was observed"))
    swaps = [p for p in t["pit_stops"] if p.get("swap")]
    checks.append((True, f"driver swaps recorded: {len(swaps)}"))
    abnormal = [st["number"] for st in t["stints"] if st["ended_abnormally"]]
    checks.append((not abnormal, f"stints ended abnormally (disconnect / no exit): {abnormal}" if abnormal else "no stints ended abnormally"))
    open_stints = [st["number"] for st in t["stints"] if not st["is_complete"]]
    checks.append((not (finished and open_stints), f"open stints: {open_stints}" + ("" if finished else " (fine while racing)") if open_stints else "no open stints"))
    checks.append((not missing, f"missing lap numbers: {missing[:20]}" if missing else "no gaps in lap numbers"))
    checks.append((unassigned == 0, f"laps outside any stint: {unassigned}" if unassigned else "every lap belongs to a stint"))

    print("\nChecks")
    for ok, text in checks:
        print(f"  [{'OK' if ok else '!!'}] {text}")


def cmd_outbox() -> None:
    if not OUTBOX.exists():
        print(f"Outbox: none at {OUTBOX} (the new client hasn't run on this PC)")
        return

    pending = sorted(OUTBOX.glob("*.json"))
    bad = sorted((OUTBOX / "bad").glob("*.json")) if (OUTBOX / "bad").exists() else []
    if pending:
        age = time.time() - pending[0].stat().st_mtime
        print(f"Outbox: [!!] {len(pending)} events not yet delivered (oldest {hms(age)} ago) in {OUTBOX}")
        print("        They are retried automatically while the app runs; check the API status in the app.")
    else:
        print("Outbox: [OK] empty, everything was delivered")
    if bad:
        print(f"        [!!] {len(bad)} unreadable events set aside in {OUTBOX / 'bad'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd")
    r = sub.add_parser("recent", help="cars that sent events most recently")
    r.add_argument("--limit", type=int, default=10)
    tl = sub.add_parser("timeline", help="one car's derived timeline")
    tl.add_argument("session_id", type=int)
    tl.add_argument("car_idx", type=int)
    sub.add_parser("outbox", help="unsent events on this PC")
    args = parser.parse_args()

    if args.cmd == "recent":
        cmd_recent(args.limit)
    elif args.cmd == "timeline":
        cmd_timeline(args.session_id, args.car_idx)
    elif args.cmd == "outbox":
        cmd_outbox()
    else:
        cmd_outbox()
        print()
        cars = cmd_recent(1)
        if cars:
            print()
            cmd_timeline(cars[0]["session_id"], cars[0]["car_idx"])


if __name__ == "__main__":
    main()
