"""Confirmed days, kept in a small JSON file, so fairness can look back.

People are stored as "id:name", so a different dataset that reuses the same IDs
does not inherit someone else's history.
"""
import json
import os
from collections import Counter
from pathlib import Path

LOOKBACK = 30  # confirmed days that count towards fairness


class History:
    def __init__(self, path):
        self.path = Path(path)

    def days(self):
        """{date: record}. Raises ValueError if the file is damaged."""
        if not self.path.exists():
            return {}
        try:
            days = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{self.path.name} is damaged: {exc}") from exc
        if not isinstance(days, dict):
            raise ValueError(f"{self.path.name} is damaged: expected an object.")
        return days

    def _write(self, days):
        # Write beside the file and swap, so a crash cannot leave half a file.
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(days, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, self.path)

    def confirm(self, date, data, result):
        """Save a day. Confirming the same date again replaces it."""
        key = {e["id"]: f"{e['id']}:{e['name']}" for e in data["employees"]}
        days = self.days()
        days[str(date)] = {
            "drivers": {key[r["driver_id"]]: {"detour_km": r["detour_km"],
                                              "passengers": len(r["pickup_order"])}
                        for r in result["routes"]},
            "unmatched": [key[p] for p in result["unmatched_passenger_ids"]],
        }
        self._write(days)

    def clear(self):
        self.path.unlink(missing_ok=True)

    def totals(self, data, date):
        """Running totals, by employee id, from confirmed days before `date`."""
        ids = {f"{e['id']}:{e['name']}": e["id"] for e in data["employees"]}
        days = self.days()
        used = sorted(d for d in days if d < str(date))[-LOOKBACK:]
        km, riders, missed = Counter(), Counter(), Counter()
        for d in used:
            for person, load in days[d]["drivers"].items():
                if person in ids:
                    km[ids[person]] += load["detour_km"]
                    riders[ids[person]] += load["passengers"]
            missed.update(ids[p] for p in days[d]["unmatched"] if p in ids)
        return {"driver_detour_km": dict(km), "driver_passengers": dict(riders),
                "passenger_missed": dict(missed), "days": len(used)}
