"""Reading and validating the employee JSON."""
import re

from matcher import minutes


def normalize_dataset(data):
    """Accept `office.location` / `area` as well as `office.x,y` / `locality`."""
    if not isinstance(data, dict):
        return data
    data = dict(data)
    office = data.get("office")
    if isinstance(office, dict) and isinstance(office.get("location"), dict) and "x" not in office:
        data["office"] = {"name": office.get("name", "Office"), **office["location"]}
    if isinstance(data.get("employees"), list):
        data["employees"] = [
            {**e, "locality": e.get("locality", e.get("area"))} if isinstance(e, dict) else e
            for e in data["employees"]]
    return data


def _whole(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _time(value):
    return isinstance(value, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value) is not None


def validate_dataset(data):
    """Return a list of readable problems; empty means the data is usable."""
    if not isinstance(data, dict):
        return ["The file must contain a JSON object."]
    errors = []
    office, employees = data.get("office"), data.get("employees")
    if not isinstance(office, dict) or not all(_whole(office.get(k)) for k in "xy"):
        errors.append("Office needs x and y as whole numbers, 0 or more.")
    if not isinstance(employees, list):
        return errors + ["'employees' must be a list."]

    seen = set()
    for i, e in enumerate(employees, 1):
        if not isinstance(e, dict):
            errors.append(f"Employee {i} must be an object.")
            continue
        label = f"Employee {i} ({e.get('id', 'no id')})"
        for field in ("id", "name", "locality"):
            if not isinstance(e.get(field), str) or not e[field].strip():
                errors.append(f"{label}: '{field}' is missing or not text.")
        if isinstance(e.get("id"), str):
            if e["id"] in seen:
                errors.append(f"{label}: this ID is used more than once.")
            seen.add(e["id"])
        loc = e.get("location")
        if not isinstance(loc, dict) or not all(_whole(loc.get(k)) for k in "xy"):
            errors.append(f"{label}: location needs x and y as whole numbers, 0 or more.")

        role = e.get("role")
        if role == "driver":
            for field in ("passenger_seats", "max_detour_km"):
                if not _whole(e.get(field)):
                    errors.append(f"{label}: '{field}' must be a whole number, 0 or more.")
            times = ("arrival_time",)
        elif role == "passenger":
            times = ("arrival_earliest", "arrival_latest")
        else:
            errors.append(f"{label}: role must be 'driver' or 'passenger'.")
            continue
        bad = [f for f in times if not _time(e.get(f))]
        errors += [f"{label}: '{f}' must be a 24-hour HH:MM time." for f in bad]
        if role == "passenger" and not bad and minutes(e["arrival_earliest"]) > minutes(e["arrival_latest"]):
            errors.append(f"{label}: arrival window starts after it ends.")
    return errors
