# Cancelling a driver: the app breaks two agreed rules

**For:** Engineering
**From:** Product
**Date:** 22 December 2026
**Checked on:** commit `5b6a75e`

The rules were decided on 22 December and are written down in `qa/TEST_CASES.md`, section F.

| | Agreed rule | What the app does | Priority |
|---|---|---|---|
| 1 | Everyone in another car **keeps their car**. Only the pickup order may change. | It can move someone to another car. | **Fix** |
| 2 | Free seats go **only to the cancelled driver's passengers**. | It can give one to someone who was already waiting. | Low |

The demo is not affected. Cancelling Kavya (D08) or Meera (D02) gives the right result.

## Problem 1: someone unaffected is moved to another car

**Steps**
1. In the app, choose **Upload a file** and open `bug-notes/passenger_changes_car.json`.
2. The plan is: A carries P, X carries C, and B drives alone.
3. On the **Cars** tab, open **A driver has cancelled** and choose X.

| | A | B | C's ride |
|---|---|---|---|
| **Expected** | P (no change) | nobody | C is unmatched |
| **Actual** | C | P | C rides with A |

P's driver didn't cancel, but P is moved from A to B.

**How often:** in 1,132 cancellations on small random datasets, 27 moved someone unaffected (about 2%).

**Why the tests miss it:** `test_passenger_changes_car_when_that_seats_one_more` in `tests/test_cancellation.py` expects the move. It was written for the earlier rule. QA's fixtures have no case like this one.

**Trade-off, already accepted:** following the rule can carry one person fewer. In return, nobody's ride changes at the last minute.

## Problem 2: a waiting passenger is given a free seat

**Where it shows:** QA's defect QA-01, fixture `R13_seat_stays_empty_if_stranded_dont_fit`. Driver S cancels, and P1 can't fit in D2's car.

- **Expected:** D2's seat stays empty. P1 and P_WAIT are both unmatched.
- **Actual:** P_WAIT is given D2's seat.

**Why it's low priority:** it needs a starting plan that the app didn't make. The app's own plan already carries as many people as possible, so anyone who could take a free seat without costing someone else theirs would already have it. It happened 0 times in the same 1,132 cancellations. It still fails QA's test, and it would matter if plans could be imported or edited by hand.

## Suggested fix

Both problems are in `cancel_driver` in `cancellation.py`. Its goals protect a person's *seat*, not their *car*, and nothing excludes people who were waiting.

Before choosing the new plan, remove any carload that:
- includes someone from another car who isn't in their current car, or
- includes someone who was already waiting. People stranded by an earlier cancellation don't count as waiting (see the decision below).

The rest of the method can stay the same.

These need to match:
- `why_not_after_cancel` and `improvements_after_cancel`, which build their own list of carloads
- the reasons shown for unmatched passengers, so they mention the agreed rules
- the tests written for the earlier rule: the one named above and `test_matches_brute_force_with_protected_seats`
- the wording "though some may change car" in `app.py` and "though they may change car" in `README.md`

## Done when

- [ ] In problem 1, P stays with A and C is unmatched.
- [ ] QA's `R13` fixture passes, and the other cancellation fixtures still pass.
- [ ] Kavya (D08) still gives 16 passengers and Meera (D02) still gives 15.
- [ ] Unmatched passengers still see a correct reason.
- [ ] After a second cancellation, someone stranded by the first can still be given a free seat.

## Product decision: more than one cancellation

**Decided 22 December 2026:** if another driver cancels later, people still stranded by an earlier cancellation **may** be given a free seat. They were promised a ride too. People who never had a ride stay unmatched.

The app already works this way (`displaced_from` in `cancellation.py`), so the fix must keep it.

## For QA

- Please add problem 1 as a fixture.
- Please update `validate_replan` in `qa/carpool_qa.py` for the decision above. It currently treats anyone unmatched in the previous plan as waiting, so it would reject this. The rule in `qa/TEST_CASES.md`, section F, needs the same change.
- Problem 2 is the defect you logged as QA-01 on the `qa/test-suite` branch. Problem 1 is new.
- Your adapter for running the app tests is on that branch and still needs merging to `main`. Until then, those tests are skipped on `main`.
