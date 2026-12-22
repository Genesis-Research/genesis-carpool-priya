# Genesis Carpool

Web app that matches passengers to drivers for a single office arrival. Built with Streamlit; the
matching engine is plain Python and does not depend on the interface.

## Run

Needs Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Then open http://localhost:8501.

Tests: `pip install -r requirements-dev.txt`, then `python -m pytest`.

## Files

| File | Purpose |
| --- | --- |
| `matcher.py` | Matching engine and explanations |
| `cancellation.py` | Add-on: updates a plan when a driver cancels |
| `fares.py` | Add-on: shares each car's running cost |
| `dataset.py` | Reads and validates the employee JSON |
| `history.py` | Saves confirmed days to `history.json` |
| `app.py` | Streamlit interface |
| `employees.json` | The 30-employee Pune dataset |
| `tests/` | Automated tests |

## Matching rules

In short: nobody gets a car that is full, arrives at the wrong time, or goes too far out of its way. Then we carry as
many people as possible, with the least extra driving.

In full:

Each rule only decides between arrangements that tie on every rule above it.

1. Hard rules, never broken: seats, arrival window (both ends included), one car per passenger, maximum detour.
2. Most passengers carried.
3. Lowest total detour for drivers.
4. Least extra travel for passengers, compared with going straight to the office.
5. People left out on earlier confirmed days.
6. Balance for drivers: detours first, then number of passengers, including earlier days.
7. Neutral tie-break based on the travel date, never on employee ID or file order.

The aim is the best experience for the most people, not equal treatment. Choosing **Take turns being left
out** in the app (`take_turns=True` in code) moves rule 5 above rule 3. It never reduces the number carried.

Every car uses its shortest pickup order; between equally short orders, the one with less in-car distance.
Arrival is a direct comparison of the driver's fixed time with the passenger's window. Pickup times are not calculated.

## When a driver cancels

On the **Cars** tab, open **A driver has cancelled** and choose the driver. The app shows who loses a seat, changes
car or gains a seat, and which drivers get a new route. Nothing changes until you approve. The hard rules stay the
same, and these goals come before the usual order:

1. Seats are protected: everyone riding with another driver still travels, though they may change car.
2. Most passengers carried.
3. As many people as possible stay in their current car.
4. The cancelled driver's passengers come before people who had no seat anyway.

For example, choose **Kavya (D08)** in the Pune dataset for 22 December 2026. Passengers on time go from 18 to 16: Riya
and Avni lose their seats, and nobody else is affected. Rebuilding the whole plan could carry 17, but only by taking
Diya's seat, so the app does not do that.

If the day was already confirmed, approving also updates its saved record, and undoing restores it. Approved
cancellations last only while the browser session is open; `history.json` stores totals, not the plan itself.
Normal daily matching is unaffected.

## Sharing the cost

Every kilometre costs ₹8. Each leg of a route is split equally between the people in the car on that leg, including the
driver, so passengers start paying only when they are picked up. A driver travelling alone pays for the whole route.
Unmatched passengers and cancelled drivers pay nothing. Costs never affect who is matched with whom.

Amounts are kept in whole paise. If a leg does not divide evenly, the leftover paise go one each to the lowest employee
IDs in that car, compared as text (so `P10` comes before `P2`; IDs of equal length such as `P02` sort as expected).
Contributions always add up exactly to the car's cost.

The app shows this on the **Cars** and **Costs** tabs, and the JSON download has `fares_paise` for each route.

## How it works

For each driver the engine lists every passenger group that passes the hard rules, with its best route.
Integer programming (SciPy's HiGHS solver) then picks one group per driver, optimising the rules in order.
This is exact, unlike the earlier greedy version.

## Test cases as JSON

Each folder in `tests/cases/` is one test: `input.json` goes in, `output.json` is the expected result.
To add one, create a folder with both files; `python -m pytest tests/test_cases.py` picks it up.

- `input.json`: `description`, `travel_date`, `take_turns`, optional `history` and optional `cancelled_driver_ids`
  (drivers who cancel after the plan is made, in order), plus the usual `office` and `employees`. The app can also open it with **Upload a file**, but it reads only the office and employees:
  set the date and the take-turns option in the sidebar. `history` and `cancelled_driver_ids` are used by the tests only.
- `output.json`: `routes` with passengers in pickup order, `unmatched_passenger_ids`, a reason code for each
  unmatched passenger, and a `summary` with passengers carried and total detour. A route may also have `fares_paise`.

Work out `output.json` from the rules, not by copying what the engine returns.

## Limits

- Distances are Manhattan distances on the dataset's grid, not real roads.
- Solving time grows quickly with size: tens of employees are near-instant, larger sets can take much longer.
- `history.json` is a single local file with no logins, so run one copy of the app per office.
