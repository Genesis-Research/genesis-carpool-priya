"""Genesis Carpool: Streamlit interface. The matching logic is in matcher.py."""
import hashlib
import json
from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from cancellation import (cancel_driver, compare_plans, improvements_after_cancel, why_not_after_cancel,
                          without_drivers)
from dataset import normalize_dataset, validate_dataset
from fares import PAISE_PER_KM, route_fares, route_legs, rupees
from history import History
from matcher import MatchingError, driver_options, generate_carpools, improvements, split_roles, why_not

HERE = Path(__file__).parent
SOURCES = {"Pune dataset": "employees.json", "Small sample": "sample_employees.json"}
COLOURS = ["#1f6f8b", "#d1495b", "#66a182", "#8d5a97", "#e08e2b", "#3d5a99", "#7a6a53", "#c2569b"]

st.set_page_config(page_title="Genesis Carpool", layout="wide")
history = History(HERE / "history.json")


@st.cache_data(show_spinner="Finding the best arrangement…")
def solve(data, past, seed, take_turns):
    return generate_carpools(data, past, seed, take_turns)


@st.cache_data(show_spinner=False)
def explain(data, result, driver_id, passenger_id, past, seed, take_turns):
    if result.get("cancelled_driver_ids"):
        return why_not_after_cancel(data, result, driver_id, passenger_id, past, seed, take_turns)
    return why_not(data, result, driver_id, passenger_id, past, seed, take_turns)


@st.cache_data(show_spinner="Trying changes driver by driver…")
def suggest(data, result):
    if result.get("cancelled_driver_ids"):
        return improvements_after_cancel(data, result)
    return improvements(data, result["summary"])


@st.cache_data(show_spinner="Updating the plan…")
def replan(data, plan, driver_id, past, seed, take_turns):
    return cancel_driver(data, plan, driver_id, past, seed, take_turns)


def plural(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def show_changes(change):
    """Before/after differences between two plans, by name."""
    def block(title, lines):
        if lines:
            st.markdown(f"**{title}**\n" + "\n".join(f"- {line}" for line in lines))
    def order(ids):
        return " → ".join([names[p] for p in ids] + ["Office"])
    block("Lost their seat", [f"{label(c['passenger_id'])}, was with {names[c['from']]}" for c in change["lost_seat"]])
    block("Change car", [f"{label(c['passenger_id'])}: {names[c['from']]} → {names[c['to']]}"
                         for c in change["changed_car"]])
    block("Gained a seat", [f"{label(c['passenger_id'])}, now with {names[c['to']]}" for c in change["gained_seat"]])
    block("Drivers with a new route", [
        f"{label(c['driver_id'])}: {order(c['after'])} (was {order(c['before'])}; "
        f"detour {c['detour_before_km']} → {c['detour_after_km']} km)" for c in change["new_routes"]])
    if not change["new_routes"]:
        st.markdown("No other driver's route changes.")


def saved_day_matches(day, data, plan):
    """True if history.json holds this day for the same drivers as `plan`."""
    people = {e["id"]: f"{e['id']}:{e['name']}" for e in data["employees"]}
    record = history.days().get(str(day))
    return bool(record) and set(record["drivers"]) == {people[r["driver_id"]] for r in plan["routes"]}


def set_plan(key, entry, day, data, current, new, message):
    """Button callback: make `new` the plan, and update the day if it was already saved."""
    if entry is None:
        st.session_state.cancellations.pop(key, None)
    else:
        st.session_state.cancellations[key] = entry
    st.session_state.cancel_pick = None
    try:
        if saved_day_matches(day, data, current):
            history.confirm(day, data, new)
            message += " The saved record for this day was updated too."
        elif str(day) in history.days():
            message += (" The saved record for this day was made with different inputs, so it was left alone. "
                        "Press Confirm to replace it.")
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        message += f" The saved record for this day could not be updated: {exc}"
    st.session_state.notice = message


def draw_map(data, result, only=None):
    """Routes on the grid. Each leg is drawn along x, then along y."""
    people = {e["id"]: e for e in data["employees"]}
    office = data["office"]
    lines, points = [], []
    shown = [r for r in result["routes"] if only in (None, r["driver_id"])]
    for r in shown:
        stops = [people[r["driver_id"]]] + [people[p] for p in r["pickup_order"]]
        places = [s["location"] for s in stops] + [office]
        step = 0
        for a, b in zip(places, places[1:]):
            for x, y in ((a["x"], a["y"]), (b["x"], a["y"]), (b["x"], b["y"])):
                lines.append({"Driver": r["driver_name"], "x": x, "y": y, "step": step})
                step += 1
        for n, s in enumerate(stops):
            points.append({"Driver": r["driver_name"], "x": s["location"]["x"], "y": s["location"]["y"],
                           "Label": s["name"] if n == 0 else f"{n}. {s['name']}",
                           "Type": "Driver" if n == 0 else "Passenger", "Area": s["locality"]})
    left_out = [{"x": people[p]["location"]["x"], "y": people[p]["location"]["y"],
                 "Label": people[p]["name"], "Type": "Unmatched", "Area": people[p]["locality"]}
                for p in result["unmatched_passenger_ids"]]

    everyone = [e["location"] for e in data["employees"]] + [office]
    def axis(k):
        values = [p[k] for p in everyone]
        return alt.Scale(domain=[min(values) - 1, max(values) + 2], nice=False)
    x = alt.X("x:Q", title="Grid x (km)", scale=axis("x"))
    y = alt.Y("y:Q", title="Grid y (km)", scale=axis("y"))
    names = [r["driver_name"] for r in result["routes"]]
    colour = alt.Color("Driver:N", title="Car", scale=alt.Scale(
        domain=names, range=[COLOURS[i % len(COLOURS)] for i in range(len(names))]))
    tip = ["Label:N", "Type:N", "Area:N"]

    layers = []
    if lines:
        layers.append(alt.Chart(pd.DataFrame(lines)).mark_line(strokeWidth=3, opacity=0.65).encode(
            x=x, y=y, color=colour, detail="Driver:N", order="step:Q"))
        stops = alt.Chart(pd.DataFrame(points))
        layers.append(stops.mark_point(filled=True, size=130, opacity=1).encode(
            x=x, y=y, color=colour, tooltip=tip, shape=alt.Shape("Type:N", title="Stop", scale=alt.Scale(
                domain=["Driver", "Passenger"], range=["square", "circle"]))))
        layers.append(stops.mark_text(dy=-13, fontSize=12, color="#24323a").encode(x=x, y=y, text="Label:N"))
    if left_out and only is None:
        missing = alt.Chart(pd.DataFrame(left_out))
        layers.append(missing.mark_point(shape="cross", size=110, filled=True, color="#6b7780").encode(
            x=x, y=y, tooltip=tip))
        layers.append(missing.mark_text(dy=16, fontSize=12, fontStyle="italic", color="#56626a").encode(
            x=x, y=y, text="Label:N"))
    hub = alt.Chart(pd.DataFrame([{"x": office["x"], "y": office["y"], "Label": "Office"}]))
    layers.append(hub.mark_point(shape="diamond", filled=True, size=380, color="#15232b", opacity=1).encode(x=x, y=y))
    layers.append(hub.mark_text(dy=22, fontSize=13, fontWeight="bold", color="#15232b").encode(x=x, y=y, text="Label:N"))
    return alt.layer(*layers).properties(height=620)


# ------------------------------------------------------------------ inputs

with st.sidebar:
    st.header("Today's inputs")
    source = st.radio("Employee data", [*SOURCES, "Upload a file"])
    raw = None
    if source == "Upload a file":
        upload = st.file_uploader("Employee JSON", type=["json"])
        if upload:
            raw = upload.getvalue()
    else:
        raw = (HERE / SOURCES[source]).read_bytes()

st.title("Genesis Carpool")

if raw is None:
    st.info("Upload an employee JSON file in the sidebar to begin.")
    st.stop()
try:
    everyone = normalize_dataset(json.loads(raw.decode("utf-8-sig")))
except (UnicodeDecodeError, json.JSONDecodeError) as exc:
    st.error(f"This file is not valid JSON: {exc}")
    st.stop()
problems = validate_dataset(everyone)
if problems:
    st.error("Please fix these problems in the file:\n\n" + "\n".join(f"- {p}" for p in problems))
    st.stop()

names = {e["id"]: e["name"] for e in everyone["employees"]}
def label(pid):
    return f"{names[pid]} ({pid})"

with st.sidebar:
    day = st.date_input("Travel date", date.today())
    away = st.multiselect("Not travelling on this date", list(names), format_func=label, key=f"away-{source}")
    take_turns = st.radio(
        "When not everyone fits", [False, True],
        format_func=lambda x: "Take turns being left out" if x else "Best overall experience",
        help="Best overall experience picks the least detour and extra travel. "
             "Taking turns seats people left out on earlier confirmed days first, which can add detour. "
             "Both always carry the most passengers possible.")

data = {**everyone, "employees": [e for e in everyone["employees"] if e["id"] not in away]}
drivers, passengers = split_roles(data)
people = {e["id"]: e for e in data["employees"]}

try:
    past = history.totals(data, day)
except (ValueError, KeyError, TypeError, AttributeError):
    st.warning("history.json can't be read, so earlier days are ignored. Clear history on the Fairness tab to fix this.")
    past = {"days": 0}
try:
    result = solve(data, past, str(day), take_turns)
except MatchingError as exc:
    st.error(str(exc))
    st.stop()

# ----------------------------------------------------------- cancellations
# Approved cancellations live in this browser session, one entry per exact set of inputs.

approved = st.session_state.setdefault("cancellations", {})
key = hashlib.sha256(json.dumps([data, str(day), take_turns], sort_keys=True).encode()).hexdigest()
entry = approved.get(key)
full_data, original, past_used = data, result, past
if entry:
    result, original, past_used = entry["plan"], entry["original"], entry["past"]
    data = without_drivers(data, result["cancelled_driver_ids"])
    drivers, passengers = split_roles(data)
elif any(e["day"] == str(day) and e["source"] == source for e in approved.values()):
    st.warning("A driver cancellation was approved for this date with different sidebar settings, so it is "
               "not applied here. Change the settings back, or cancel the driver again.")
if "notice" in st.session_state:
    st.success(st.session_state.pop("notice"))

# ------------------------------------------------------------------ results

summary = result["summary"]
fares = {r["driver_id"]: route_fares(data, r) for r in result["routes"]}
a, b, c, d = st.columns(4)
a.metric("Passengers on time", f"{summary['accommodated']} of {summary['passengers']}")
b.metric("Total detour", f"{summary['total_detour_km']} km")
c.metric("Extra travel per passenger", f"{summary['extra_km'] / max(summary['accommodated'], 1):.1f} km",
         help="How much further a passenger travels on average than going straight to the office.")
d.metric("Drivers with passengers", f"{sum(bool(r['pickup_order']) for r in result['routes'])} of {summary['drivers']}")


cars, map_tab, costs, why, fairness, raw_tab = st.tabs(
    ["Cars", "Map", "Costs", "Why this result?", "Fairness", "Employee data"])

with cars:
    if not drivers:
        st.info("No drivers are travelling on this date, so nobody can be matched.")
    if drivers:
        with st.expander("A driver has cancelled", expanded=bool(st.session_state.get("cancel_pick"))):
            gone = st.selectbox("Driver who can no longer drive", [None] + [d["id"] for d in drivers],
                                format_func=lambda x: "Choose a driver" if x is None else label(x), key="cancel_pick")
            if gone:
                try:
                    new = replan(full_data, result, gone, past_used, str(day), take_turns)
                except MatchingError as exc:
                    st.error(str(exc))
                else:
                    st.markdown(
                        f"Passengers on time: **{summary['accommodated']} → {new['summary']['accommodated']}** "
                        f"of {summary['passengers']} · Total detour: **{summary['total_detour_km']} → "
                        f"{new['summary']['total_detour_km']} km**")
                    show_changes(compare_plans(result, new))
                    st.caption("Everyone riding with another driver keeps a seat, though some may change car. "
                               "Nothing changes until you approve.")
                    st.button(f"Approve plan without {names[gone]}", type="primary", on_click=set_plan, args=(
                        key, {"plan": new, "original": original, "past": past_used, "day": str(day), "source": source},
                        day, full_data, result, new, f"{names[gone]} is cancelled and the plan is updated."))
    if entry:
        with st.expander("Changes since the original plan"):
            show_changes(compare_plans(original, result))
            st.button("Undo all cancellations", on_click=set_plan, args=(
                key, None, day, full_data, result, original, "The original plan is back."))
    columns = st.columns(2)
    for i, r in enumerate(result["routes"]):
        with columns[i % 2].container(border=True):
            st.markdown(f"**{label(r['driver_id'])}** · {people[r['driver_id']]['locality']}")
            stops = [f"{people[p]['name']} ({people[p]['locality']})" for p in r["pickup_order"]]
            st.markdown(" → ".join(stops + ["**Office**"]) if stops else "Drives alone, straight to the office")
            st.caption(f"Arrives {r['arrival_time']} · {len(stops)} of {plural(r['available_seats'], 'seat')} used · "
                       f"{r['route_distance_km']} km route · detour {r['detour_km']} of {r['max_detour_km']} km allowed")
            share = fares[r["driver_id"]]
            st.markdown(f"**Cost {rupees(sum(share.values()))}** · " + " · ".join(
                f"{people[p]['name']} {rupees(paise)}" for p, paise in share.items()))

    for i, did in enumerate(result.get("cancelled_driver_ids", []), len(result["routes"])):
        with columns[i % 2].container(border=True):
            st.markdown(f"**{label(did)}** · {people[did]['locality']}")
            st.markdown(":red[**Cancelled**] · no route")

    st.subheader("Unmatched passengers")
    if result["unmatched_passenger_ids"]:
        for pid in result["unmatched_passenger_ids"]:
            st.markdown(f"**{label(pid)}** · {people[pid]['locality']}  \n{result['unmatched_reasons'][pid]['text']}")
    else:
        st.success("Everyone has a seat." if passengers else "No passengers are travelling on this date.")

    if result["unmatched_passenger_ids"] and drivers and st.toggle("Show what would let more people travel"):
        ideas = suggest(data, result)
        if ideas:
            st.table(pd.DataFrame([{"If": i["change"], "Passengers carried": f"{i['carried']} of {summary['passengers']}",
                                    "Total detour": f"{i['total_detour_km']} km"} for i in ideas]).set_index("If"))
        else:
            st.write("No single driver offering one more seat or 2 km more detour would help. "
                     "Another driver, or a wider arrival window, is needed.")

    st.divider()
    left, right = st.columns(2)
    left.download_button(
        "Download arrangement (JSON)",
        json.dumps({"routes": [{"driver_id": r["driver_id"], "pickup_order": r["pickup_order"],
                                "fares_paise": fares[r["driver_id"]]}
                               for r in result["routes"]],
                    "unmatched_passenger_ids": result["unmatched_passenger_ids"],
                    **({"cancelled_driver_ids": result["cancelled_driver_ids"]} if entry else {})}, indent=2),
        file_name=f"carpool_{day}.json", mime="application/json")
    if right.button(f"Confirm arrangement for {day:%d %b %Y}", type="primary",
                    help="Saves this day so later days can balance detours and missed rides."):
        try:
            history.confirm(day, data, result)
            st.success("Saved. It will count towards fairness from the next travel date.")
        except (ValueError, OSError) as exc:
            st.error(f"Not saved: {exc}")

with map_tab:
    pick = st.selectbox("Show", [None] + [r["driver_id"] for r in result["routes"]],
                        format_func=lambda x: "All cars" if x is None else label(x))
    st.altair_chart(draw_map(data, result, pick))
    st.caption("Grid coordinates, not real roads. Numbers show pickup order; grey crosses are unmatched passengers.")

with costs:
    st.metric("Total running cost", rupees(sum(sum(f.values()) for f in fares.values())),
              help="Every car's full route, including cars where the driver travels alone.")
    st.markdown(f"Every kilometre costs **{rupees(PAISE_PER_KM)}**. Each leg is split equally between the people in the "
                "car on that leg, including the driver. Passengers start paying when they are picked up.")
    rows = [{"Person": label(p), "Role": "Driver" if p == did else "Passenger", "Car": names[did], "Pays": rupees(paise)}
            for did, share in fares.items() for p, paise in share.items()]
    rows += [{"Person": label(p), "Role": "Passenger", "Car": "Unmatched", "Pays": rupees(0)}
             for p in result["unmatched_passenger_ids"]]
    rows += [{"Person": label(p), "Role": "Driver", "Car": "Cancelled", "Pays": rupees(0)}
             for p in result.get("cancelled_driver_ids", [])]
    if fares:
        did = st.selectbox("Show how a car's cost is split", list(fares), format_func=label)
        route = next(r for r in result["routes"] if r["driver_id"] == did)
        def place(pid):
            return "Office" if pid is None else names[pid]
        st.table(pd.DataFrame([{
            "Leg": f"{place(leg['from'])} → {place(leg['to'])}", "Distance": f"{leg['km']} km",
            "Cost": rupees(leg["cost_paise"]),
            "Split": ", ".join(f"{names[p]} {rupees(leg['shares_paise'][p])}"
                               for p in fares[did] if p in leg["shares_paise"])}
            for leg in route_legs(data, route)]).set_index("Leg"))
        st.markdown(f"**Total for this car: {rupees(sum(fares[did].values()))}**")
    st.subheader("What everyone pays")
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True)
    st.caption("When a leg does not divide evenly, the leftover paise go one each to the lowest employee IDs.")

with why:
    if passengers and drivers:
        pid = st.selectbox("Passenger", [p["id"] for p in passengers], format_func=label)
        p = people[pid]
        car = next((r for r in result["routes"] if pid in r["pickup_order"]), None)
        st.markdown(f"Needs to arrive between **{p['arrival_earliest']}** and **{p['arrival_latest']}**.")
        if car:
            st.success(f"Rides with {label(car['driver_id'])}.")
        else:
            st.warning(result["unmatched_reasons"][pid]["text"])
        rows = []
        for o in driver_options(data, p):
            rows.append({"Driver": f"{o['driver']} ({o['driver_id']})", "Arrives": o["arrives"],
                         "Detour for this passenger alone": f"{o['detour_alone_km']} km",
                         "Limit": f"{o['limit_km']} km",
                         "Result": explain(data, result, o["driver_id"], pid, past_used, str(day), take_turns)})
        st.table(pd.DataFrame(rows).set_index("Driver"))
    else:
        st.info("At least one driver and one passenger must be travelling.")

    with st.expander("How the arrangement is chosen"):
        st.markdown("""
1. Nobody gets a car that is full, arrives at the wrong time, or goes too far out of its way.
2. We carry as many people as possible.
3. We choose the plan with the least extra driving.

If plans still tie, we pick the easier trip for passengers, then whoever missed out before, then a fair share for
drivers. Any last tie is settled by the travel date, never by employee ID or file order.

**Take turns being left out:** people who missed out before go first, even if it means a bit more driving.

**If a driver cancels:** everyone else keeps their seat, and we fit in as many of that driver's passengers as we can.
""")

with fairness:
    st.markdown(f"Based on **{plural(past['days'], 'confirmed day')}** before {day:%d %b %Y}, plus this arrangement.")
    km, riders, missed = (past.get(k, {}) for k in ("driver_detour_km", "driver_passengers", "passenger_missed"))
    with st.container():
        st.subheader("Drivers")
        st.dataframe(pd.DataFrame([{
            "Driver": label(r["driver_id"]), "Detour today (km)": r["detour_km"],
            "Detour before (km)": km.get(r["driver_id"], 0), "Passengers today": len(r["pickup_order"]),
            "Passengers before": riders.get(r["driver_id"], 0)} for r in result["routes"]]), hide_index=True)
    with st.container():
        st.subheader("Passengers left out")
        out = [{"Passenger": label(p["id"]),
                "Today": "Left out" if p["id"] in result["unmatched_passenger_ids"] else "Seated",
                "Days left out before": missed.get(p["id"], 0)} for p in passengers
               if missed.get(p["id"]) or p["id"] in result["unmatched_passenger_ids"]]
        if out:
            st.dataframe(pd.DataFrame(out), hide_index=True)
        else:
            st.write("Nobody has been left out.")
    if history.path.exists():
        sure = st.checkbox("I want to delete all confirmed days")
        if st.button("Clear history", disabled=not sure):
            history.clear()
            st.rerun()

with raw_tab:
    if drivers:
        st.subheader("Drivers")
        st.dataframe(pd.DataFrame([{
            "ID": e["id"], "Name": e["name"], "Area": e["locality"], "x": e["location"]["x"], "y": e["location"]["y"],
            "Arrives": e["arrival_time"], "Seats": e["passenger_seats"], "Max detour (km)": e["max_detour_km"]}
            for e in drivers]), hide_index=True)
    if passengers:
        st.subheader("Passengers")
        st.dataframe(pd.DataFrame([{
            "ID": e["id"], "Name": e["name"], "Area": e["locality"], "x": e["location"]["x"], "y": e["location"]["y"],
            "Earliest": e["arrival_earliest"], "Latest": e["arrival_latest"]} for e in passengers]), hide_index=True)
