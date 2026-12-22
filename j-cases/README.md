# J test cases: results

**All four pass.** Run on 22 December 2026 with that travel date, on commit `e523635`.

| Case | What it seems to test | Result | Fares |
|---|---|---|---|
| J01 | A greedy choice could strand P2 | D1 takes P2, D2 takes P1 | D1 ₹64.00, P2 ₹16.00 · D2 ₹76.00, P1 ₹20.00 |
| J02 | Pickup order | D1 picks up P2, then P1 | D1 ₹45.34, P2 ₹29.33, P1 ₹5.33 |
| J06, before | Cancellation | D1 takes P2, D2 takes P1 | D1 ₹56.00, P2 ₹24.00 · D2 ₹48.00, P1 ₹32.00 |
| J06, after D1 cancels | Cancellation | D2 keeps P1. P2 is unmatched, because D2 has only one seat | D2 ₹48.00, P1 ₹32.00 |
| J07 | Fare splitting | D1 picks up P1, then P2 | D1 ₹46.67, P1 ₹22.67, P2 ₹10.66 |

The input files don't say what each case is for, so the second column is our reading of the data.

## Files

- `Jxx-input.json`: the dataset, as supplied
- `Jxx-output.json`: the app's plan. Fares are in paise (₹1 = 100 paise)
- `J06-output-after-D1-cancels.json`: the updated plan

## How these were checked

- QA's checker (`qa/carpool_qa.py`) found no broken rules or wrong fares, and agrees each starting plan is the best possible.
- The app's screens showed the same results, including approving the J06 cancellation. The files were swapped in for this, so the upload button wasn't tested.

## If your J06 result looks different

P1 and P2 may be swapped. Both starting plans are equally good, so the travel date settles the tie. The other three cases give the same plan on every date we tried.
