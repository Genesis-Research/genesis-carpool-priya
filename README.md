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
| `dataset.py` | Reads and validates the employee JSON |
| `history.py` | Saves confirmed days to `history.json` |
| `app.py` | Streamlit interface |
| `employees.json` | The 30-employee Pune dataset |
| `tests/` | Automated tests |

## Matching rules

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

## How it works

For each driver the engine lists every passenger group that passes the hard rules, with its best route.
Integer programming (SciPy's HiGHS solver) then picks one group per driver, optimising the rules in order.
This is exact, unlike the earlier greedy version.

## Test cases as JSON

Each folder in `tests/cases/` is one test: `input.json` goes in, `output.json` is the expected result.
To add one, create a folder with both files; `python -m pytest tests/test_cases.py` picks it up.

- `input.json`: `description`, `travel_date`, `take_turns` and optional `history`, plus the usual `office` and
  `employees`. The app can also open it with **Upload a file**, but it reads only the office and employees:
  set the date and the take-turns option in the sidebar. `history` is used by the tests only.
- `output.json`: `routes` with passengers in pickup order, `unmatched_passenger_ids`, a reason code for each
  unmatched passenger, and a `summary` with passengers carried and total detour.

Work out `output.json` from the rules, not by copying what the engine returns.

## Limits

- Distances are Manhattan distances on the dataset's grid, not real roads.
- Solving time grows quickly with size: tens of employees are near-instant, larger sets can take much longer.
- `history.json` is a single local file with no logins, so run one copy of the app per office.
