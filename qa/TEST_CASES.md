# Carpool: QA Test Plan and Test Cases

**Team goal under test:** get as many people as possible to the office (max passengers matched), then use as little detour as possible (min total detour km).

**Order of priorities:** (1) the hard rules are never broken, then (2) the most people are matched, then (3) the least total detour.

## 1. Known facts about the supplied dataset (`employees.json`)

Worked out independently by QA with an exact solver (`qa/oracle.py`):

| Fact | Value |
|---|---|
| Drivers / passengers / total seats | 8 / 22 / 21 |
| **Best possible matched** | **18 of 22 (81.8%)** |
| **Min total detour at 18 matched** | **8 km** |
| Passengers no valid solution can carry | **P17** (only 09:00 drivers fit the window; D06 needs a 4 km detour against a 2 km limit, D03 even more) and **P21** (Undri, 09:00 exactly; too far for D03/D06) |
| Other unmatched in one optimal answer | P12, P14 (capacity, not rules) |

One optimal arrangement (other answers with the same score may exist):

| Driver | Pickup order | Detour |
|---|---|---|
| D01 Aarav | P01 → P02 | 2 |
| D02 Meera | P05 → P04 → P03 | 2 |
| D03 Nikhil | P07 → P08 | 0 |
| D04 Priya | P10 → P11 | 2 |
| D05 Rohan | P13 → P09 | 0 |
| D06 Sneha | P15 → P16 | 2 |
| D07 Aditya | P18 → P19 → P22 | 0 |
| D08 Kavya | P20 → P06 | 0 |

**Pass bar for the app on the main dataset:** 0 rule violations, 18 matched, 8 km total detour. Fewer than 18 matched is a defect against our goal. A simple greedy approach gets 17.

## 2. Acceptance criteria

| ID | Criterion | Priority |
|---|---|---|
| AC1 | Loads `employees.json` and **any other file in the same format** without code changes | Must |
| AC2 | No passenger appears in more than one car | Must |
| AC3 | Passengers in a car never exceed `passenger_seats` | Must |
| AC4 | Driver's `arrival_time` is within each passenger's window, **endpoints inclusive** | Must |
| AC5 | Route = driver home → pickups in the shown order → office. Detour (Manhattan) ≤ `max_detour_km`, **equality allowed** | Must |
| AC6 | Every passenger is either in a car or in the unmatched list, never both, never missing | Must |
| AC7 | Every driver is listed, including drivers with no passengers | Must |
| AC8 | UI/output clearly shows who rides with whom, pickup order and who is unmatched | Must |
| AC9 | Can export JSON in the `routes` / `unmatched_passenger_ids` shape | Should |
| AC10 | Matches the maximum possible number of passengers (18 on main data) | Must (team goal) |
| AC11 | At the maximum match count, uses the minimum total detour (8 km on main data) | Should (team goal) |
| AC12 | Same input → same output. Shuffled input order does not matter | Should |
| AC13 | Bad/missing file shows a friendly error and does not crash | Could |

## 3. Test cases

The **Auto** column names the automated test that covers each case (in `qa/`).

### A. Hard constraints on the main dataset

| TC | Test | Expected | Auto |
|---|---|---|---|
| TC01 | Run on `employees.json`, validate export | 0 violations of AC2–AC7 | `MainDataset.TC01` |
| TC02 | All 8 drivers appear in routes | D01–D08 each exactly once | `TC02` |
| TC03 | P17 and P21 status | Both unmatched (no legal ride exists) | `TC03` |
| TC04 | Count matched | **18** | `TC04` |
| TC05 | Total detour | **8 km** | `TC05` |
| TC06 | Run twice | Identical output | `TC06` |
| TC07 | Shuffle employee order in file | Still valid, still 18 matched | `TC07` |
| TC08 | Input file untouched after run | Byte-identical content | `TC08` |

### B. Boundary and edge cases (datasets in `qa/fixtures/`, loadable in the UI too)

| TC | Fixture | Scenario | Expected |
|---|---|---|---|
| TC10 | F01 | Passenger `latest` == driver arrival | Matched (inclusive) |
| TC11 | F02 | Passenger `earliest` == driver arrival | Matched (inclusive) |
| TC12 | F03 | Window misses by 1 minute either side | Both unmatched |
| TC13 | F04 | Zero-length window `09:30–09:30` | Matches a 09:30 driver only |
| TC14 | F05 | Detour **exactly equals** limit (4 = 4) | Matched |
| TC15 | F06 | Detour exceeds limit by 1 | Unmatched |
| TC16 | F07 | Passenger behind driver (away from office) | Correct detour (6) and rejected at limit 5 |
| TC17 | F08 | Pickup inside driver–office rectangle (Manhattan) | 0 detour, matched with limit 0 |
| TC18 | F09 | Driver with 0 seats | Listed with empty route, passenger unmatched |
| TC19 | F10 | 3 eligible passengers, 2 seats | Exactly 2 matched, 1 unmatched |
| TC20 | F11 | Pickup order decides legality | Order must be `P2 → P1` (other order = 6 km detour) |
| TC21 | F12 | **Greedy trap**: shared passenger could block another | Both matched (D1←P_SHARED, D2←P_ONLY) |
| TC22 | F13 | Two drivers at the same spot with different arrival times | Early passenger → 09:00 driver, late → 10:00 driver |
| TC23 | F14 | No drivers | Routes empty, all passengers unmatched, no crash |
| TC24 | F15 | No passengers | All drivers listed with empty routes, no crash |
| TC25 | F16 | Passenger at driver's home / at the office | Both matched, 0 detour |
| TC26 | F17 | Driver lives at the office | Direct distance 0, detour math still right |
| TC27 | F18 | Everyone at the same point | All 6 matched across 3 cars |
| TC28 | F19 | Non-standard IDs (`emp-007`, `X`, passenger `D99`) | Role field decides, not the ID prefix |
| TC29 | F20 | Different office location + extra unknown JSON fields | Loads fine, matched |
| TC30 | F21 | Main dataset, shuffled | Same quality as unshuffled |

All of the above run automatically in `EdgeCases.test_fixtures`.

### C. Scale and robustness

| TC | Test | Expected | Auto |
|---|---|---|---|
| TC40 | 300 employees (F22) | Valid output in < 30 s | `TC40` |
| TC41 | Missing input file | Non-zero exit / friendly message, no stack trace | `TC41` |
| TC42 | Malformed JSON | Friendly error | manual |
| TC43 | Employee missing a field (e.g. no `max_detour_km`) | Clear error naming the record | manual |

### D. Presentation (manual: check against the screen)

| TC | Check | Expected |
|---|---|---|
| TC50 | Each car shows the driver name/ID and passengers in pickup order | Readable without looking at IDs only |
| TC51 | Unmatched passengers are shown with a **reason** (window / detour / no seats) | e.g. "P17: no driver within detour for 09:00–09:15" |
| TC52 | Per-route detour and limit shown (e.g. `2 / 4 km`) | Matches validator numbers |
| TC53 | Summary: matched X of Y, total detour | Matches `qa/validate.py` metrics |
| TC54 | Export JSON copy/download | Passes `qa/validate.py` |
| TC55 | Load a second dataset in the same session | Old results fully replaced, nothing carried over |

### E. Changing requirements (regression checklist)

When the customer changes a rule, Product updates the rule, Engineering changes the app, and QA updates `qa/carpool_qa.py` (validate + oracle). Then re-run everything.

| Likely change | QA impact |
|---|---|
| Add a speed/time model (e.g. 30 km/h, pickups must still meet windows) | Add a per-passenger arrival time check to `validate` |
| Fairness, e.g. cap each driver's detour share, spread passengers across cars | New metric plus an assertion |
| Driver can't pick up more than N km from home | Extra rule in `validate` and oracle eligibility |
| Return trip / evening commute | New dataset shape, so new fixtures |
| Gender/preferences/"don't pair X with Y" | Extra constraint in `validate` |
| Different objective (e.g. min cars on the road) | Change oracle tie-break; set `CARPOOL_REQUIRE_OPTIMAL=0` meanwhile |

### F. Change request: organiser cancels a driver who called in sick

**Customer requirement (official):**
> Allow the organiser to cancel an active driver and update the plan. Passengers who were travelling with them should be reassigned where possible, respecting the same seat, time and detour constraints. The cancelled driver must have no route and all passengers must still be accounted for. Use **D02** from the main dataset to demonstrate the change. Product should decide how much rearranging of existing carpools is acceptable and how to communicate that to users.

| Requirement phrase | Covered by |
|---|---|
| "organiser to cancel an active driver" | TC75 (UI), TC74, TC77 (reject non-driver / already cancelled) |
| "update the plan" | Re-plan starts from the existing plan: TC72, TC76 (cancel one after another) |
| "reassigned where possible" | TC60–TC70 (R-fixtures prove re-assignment really happens) |
| "same seat, time and detour constraints" | AC21; TC61–TC64 |
| "cancelled driver must have no route" | AC20: **absent from `routes`**, not merely empty |
| "all passengers must still be accounted for" | AC22 |
| "Use D02 to demonstrate" | Section F.1 below; `D02DemoScenario`, `AppReplanMainDataset.test_D02_demo` |
| "how much rearranging is acceptable" | **Decided: `keep_car`** (see below) |
| "how to communicate that to users" | Section F.2: TC80–TC86 |

**✅ Product decision (22 Dec 2026): `keep_car`.** Everyone already in a healthy car **keeps their car**. Only that car's **pickup order may change** to fit a stranded passenger into a vacant seat, and only if the new route still meets the seat, time and detour rules. Nobody is moved between healthy cars or bumped. A stranded passenger who doesn't fit is reported unmatched.

**✅ Product decision (22 Dec 2026): vacant seats go only to the cancelled driver's passengers.** They were already told they had a ride. Passengers who were unmatched before the cancellation **stay unmatched**, even if a vacant seat would fit them. If no stranded passenger fits, the seat stays empty.

QA tests `keep_car` by default. The other policies stay in the toolkit for comparison only (`CARPOOL_REPLAN_POLICY`):

| Policy | Promise to people already in healthy cars | QA recommendation |
|---|---|---|
| **`keep_car` (CHOSEN)** | Same car. Pickup order may change to fit newcomers in | ✅ Least surprise at the last moment |
| `keep_ride` | Still get a ride, maybe in another car | Not chosen |
| `full` | None: complete re-plan, someone may lose their ride | Not chosen; see TC71 |

**Acceptance criteria (all policies):**

| ID | Criterion | Priority |
|---|---|---|
| AC20 | Cancelled driver has **no route**: not in `routes` at all (and carries nobody) | Must |
| AC21 | Every hard rule (AC2–AC6) still holds for the new plan | Must |
| AC22 | Every stranded passenger is re-homed or listed unmatched, never lost | Must |
| AC23 | The promise of the chosen policy holds (table above) | Must |
| AC24 | Max stranded re-homed, then min total detour | Must / Should |
| AC25 | UI shows what changed: who was moved, which cars got a new pickup order, who is newly unmatched | Should |
| AC26 | Unknown/non-driver sick ID is rejected with a clear message | Should |
| AC27 | Several drivers sick at once | Should |
| AC28 | Passengers unmatched **before** the cancellation stay unmatched. Vacant seats are only for the cancelled driver's passengers | Must |

**Results on the supplied data**, starting from QA's optimal plan (18 matched, 8 km). This is a **key finding**:

| Sick | Stranded | `keep_car` / `keep_ride` | `full` |
|---|---|---|---|
| D01 | P01, P02 | 16 matched, 0 re-homed | 16, but **P05 is bumped** to fit P01: same count, a worse experience for P05 |
| D02 | P03, P04, P05 | 15, 0 re-homed | 15 |
| D03 | P07, P08 | 16, 0 re-homed | 16 |
| D04 | P10, P11 | 16, 0 re-homed | 16 |
| D05 | P09, P13 | 16, 0 re-homed | 16 |
| D06 | P15, P16 | 16, 0 re-homed | 16 |
| D07 | P18, P19, P22 | 15, 0 re-homed | 15 |
| D08 | P06, P20 | 16, 0 re-homed | **17**, but **P05 loses their ride** |

> On the supplied data, the 3 spare seats (D01, D04, D06) never fit a stranded passenger's window or detour. So **"nobody could be re-homed" is the correct answer** under `keep_car`. Only a full re-plan gains anyone, and only by bumping P05. Because of this, the supplied data alone **cannot prove the feature works**: an app that does nothing passes. The R-fixtures below are required.

| TC | Fixture (`qa/fixtures/replan/`) | Scenario | Expected (`keep_car`) |
|---|---|---|---|
| TC60 | R01 | Free seat on the way | Re-homed, **inserted before** existing pickup: D2 = `P1 → P2` |
| TC61 | R02 | No free seat anywhere | Stranded stays unmatched, D2 unchanged |
| TC62 | R03 | Free seat, wrong arrival time | Unmatched |
| TC63 | R04 | Free seat, detour too big | Unmatched |
| TC64 | R05 | New detour **exactly equals** limit | Re-homed |
| TC65 | R06 | 2 stranded, 1 free seat | Exactly 1 re-homed, 1 unmatched |
| TC66 | R07 | **Greedy trap**: car X could take A or B, car Y only A | Both re-homed (Y←A, X←B) |
| TC67 | R08 | Sick driver had no passengers | Nothing else changes |
| TC68 | R09 | Two drivers sick at once | Both stranded fit into D3, ordered `P1 → P2 → P3` |
| TC69 | R10 | The only driver is sick | Everyone unmatched, no crash |
| TC70 | R11 | Previously unmatched passenger exists | Still listed, not silently dropped |
| TC70a | R12 | Vacant seat fits both a stranded passenger and a waiting (previously unmatched) passenger, who would even be the cheaper detour | Stranded P1 gets the seat. P_WAIT stays unmatched |
| TC70b | R13 | Vacant seat fits only the waiting passenger | Seat **stays empty**. P_WAIT stays unmatched. P1 unmatched (detour too big) |
| TC71 | main, D08 cancelled | Does re-planning bump an innocent passenger? | **No.** P05 keeps their seat in D02. P06 and P20 stay unmatched (a full re-plan would carry 17 by bumping P05: rejected by policy) |
| TC72 | main, each D01–D08 sick | Starting from the **app's own** plan | Valid, and matched = best possible for the policy |
| TC73 | main, D01+D08 sick | Two sick on real data | Valid |
| TC74 | sick ID `NOBODY` | Invalid input | Rejected, non-zero exit / clear message |
| TC75 | UI (manual) | Organiser cancels a driver in the UI | Plan updates. Changes highlighted. The original plan is not silently forgotten |
| TC76 | main, cancel D02 then D08 | Second cancellation applied to the **updated** plan | Valid. D02 still has no route. Nobody re-homed by the first step loses their ride |
| TC77 | main, cancel `P01` / an already-cancelled driver | Invalid organiser action | Rejected with a clear message, plan unchanged |

#### F.1 D02 demo: expected result (verify the live demo against this)

D02 Meera (Wakad, 09:30, 3 seats, max 4 km) carries **P05 → P04 → P03** in QA's optimal plan.

**Expected after cancelling D02: 15 matched (was 18). P03, P04 and P05 are unmatched. No other car changes. Total detour 6 km.** This is the best possible result. **No amount of rearranging does better.** Even a full re-plan of all 22 passengers tops out at 15.

| Passenger | Why they can't be re-homed |
|---|---|
| P04 Ananya (Wakad, 09:15–09:45) | **No other driver can ever carry them.** D01 needs 8 km (max 4), D08 needs 8 km (max 2), D05 needs 22 km. Other drivers' arrival times are outside the window |
| P03 Arjun (Balewadi, 09:30–10:00) | D01 has a free seat and P03 alone costs exactly 4/4 km, but with D01's existing P01, P02 it becomes **6 km > 4**. D07 fits (2 km) but is **full**. D08 needs 4 km (max 2) |
| P05 Vihaan (Tathawade, 09:30–10:00) | Only D07 fits (4/4 km), and D07 is **full** |

Any swap (e.g. putting P03 into D07 in place of P18) just strands someone else. That's the same count, but someone who was told they had a ride loses it.

> ⚠️ **Demo risk:** for D02, the correct output is "nobody could be reassigned". The audience may read that as "the feature doesn't work". Show the **reasons** above on screen, then demo fixture **R01** or **R07** to show a reassignment actually happening.
>
> If Engineering's starting plan differs from QA's (other 18-person plans exist), D02's passengers may differ. The black-box test compares against the best possible re-plan from **the app's own** starting plan, and P04 must always be unmatched.

#### F.2 Communicating the change (manual: Product decides the wording, QA checks it is accurate and complete)

| TC | Check | Expected |
|---|---|---|
| TC80 | Change summary after cancel | e.g. "D02 Meera cancelled: 3 passengers affected, 0 reassigned, 3 without a ride" |
| TC81 | Each **reassigned** passenger | Told their new driver and pickup position |
| TC82 | Each passenger **left without a ride** | Told clearly, with a reason (no seat / time / detour), so they can arrange other transport |
| TC83 | Each **healthy driver whose route changed** | Told the new pickup order and new detour (and that it is within their limit) |
| TC84 | Passengers/drivers **not affected** | No message, or an explicit "no change". Never a misleading "your plan changed" |
| TC85 | Numbers in messages | Match `qa/validate_replan.py` output exactly (matched, detour) |
| TC86 | Export after cancel | Passes `validate_replan.py`. Optional extra fields welcome, e.g. `cancelled_driver_ids` and per-passenger `status` (`unchanged` / `reassigned` / `unmatched_due_to_cancellation`) |

Automated in `qa/test_replan.py`. QA's own checker is proven by tests that feed it deliberately wrong re-plans: the sick driver still driving, a passenger dropped, a healthy passenger bumped, a detour broken, an unknown ID.

### G. Change request: fair cost sharing (₹8 per km)

**Customer requirement (official):**
> Every kilometre costs ₹8. For each leg of a route, split its cost equally among the people physically in the car during that leg, including the driver. A passenger only starts contributing when picked up. Show each person's contribution and the total cost. Unmatched passengers pay nothing. Use paise internally. Split each leg's cost into whole paise equally, allocating any remaining paise one at a time in ascending employee-ID order. All contributions must add up exactly to the cost. Zero-distance legs cost zero. Optional export: `fares_paise` per route, e.g. `{"driver_id":"D1","pickup_order":["P1"],"fares_paise":{"D1":6000,"P1":2000}}`.

**Acceptance criteria:**

| ID | Criterion | Priority |
|---|---|---|
| AC30 | Leg cost = km × 800 paise, split among those on board for that leg (driver included) | Must |
| AC31 | A passenger pays nothing for legs before their pickup | Must |
| AC32 | Whole paise only (integers). Leftover paise go 1 each in **ascending employee-ID order**, not pickup order and not driver-first | Must |
| AC33 | Each route's contributions add up **exactly** to its cost. Total = sum of all routes | Must |
| AC34 | Unmatched passengers pay nothing and appear in no `fares_paise` | Must |
| AC35 | Zero-distance legs cost 0. A driver with no passengers pays the whole direct trip | Must |
| AC36 | UI shows each person's contribution and the total cost | Must |
| AC37 | Export has `fares_paise` per route (int paise, keys = driver + passengers) | Should (QA needs it to automate) |
| AC38 | After a driver is cancelled, fares are **recomputed**: the cancelled driver has no fares, and cars with a new passenger get new splits | Must |

**Hand-worked test cases** (office at (10,0); each dataset forces one legal plan so fares are exact):

| TC | Fixture | Scenario | Expected `fares_paise` |
|---|---|---|---|
| TC90 | FA01 | Customer's example | D1 6000, P1 2000 (total 8000) |
| TC91 | FA02 | Last 1 km leg shared by 3 → 800/3 = 266 r 2 | D1 **7067**, P1 **667**, P2 **266** |
| TC92 | FA03 | Leftovers by **ID** not pickup order: driver `Z9`, picks up `B` then `A` | Z9 **7066**, B 667, A **267**. A driver-first or pickup-order implementation gives Z9 7067: **defect** |
| TC93 | FA04 | Pickup at the driver's home (0 km leg) and a passenger at the office | D1 4000, P1 4000, P2 **0** (matched, pays nothing) |
| TC94 | FA05 | Driver alone | D1 8000 |
| TC95 | FA06 | Driver lives at the office | D1 0 |
| TC96 | FA07 | Full car: 3-way leg then 4-way leg | D1 6467, P1 867, P2 466, P3 200 |
| TC97 | FA08 | Unmatched passenger | P_FAR in no fares. D1 6000, P1 2000 |
| TC98 | main | QA's plan, every route | Table below. Total **65600 paise = ₹656.00** (82 km × ₹8) |
| TC99 | main, D02 cancelled | Fares after cancellation | D02 has no fares. Others unchanged (nobody re-homed). Total **53600 = ₹536.00** |
| TC100 | R01 | A newcomer is squeezed into a car | That car's fares change: **stale fares = defect** |
| TC101 | UI (manual) | Display | ₹ with 2 decimals (6467 → ₹64.67). Per-person and total. Unmatched shown as ₹0.00 or "–" |
| TC102 | UI (manual) | Totals on screen | Per-car sum = car cost. Grand total = sum of cars, no rounding drift in ₹ display |

**Main dataset fares (QA's optimal plan).** If the app's plan differs, compare with `python3 qa/validate.py`, which prints the expected fares for any plan.

| Car | Fares (paise) | Car cost |
|---|---|---|
| D01 → P01, P02 | D01 4134 · P01 2533 · P02 1333 | 8000 |
| D02 → P05, P04, P03 | D02 4734 · P05 3133 · P04 2333 · P03 1800 | 12000 |
| D03 → P07, P08 | D03 4934 · P07 2533 · P08 1333 | 8800 |
| D04 → P10, P11 | D04 3334 · P10 2533 · P11 1333 | 7200 |
| D05 → P13, P09 | D05 4800 · P13 3200 · P09 800 | 8800 |
| D06 → P15, P16 | D06 2534 · P15 933 · P16 533 | 4000 |
| D07 → P18, P19, P22 | D07 5467 · P18 3067 · P19 1866 · P22 800 | 11200 |
| D08 → P20, P06 | D08 2534 · P20 1733 · P06 1333 | 5600 |
| **Total** | | **65600 (₹656.00)** |

**Wrong implementations the QA checker is proven to catch** (`test_validator.Fares`): whole trip split equally regardless of who was on board, rounding that loses a paisa, leftovers in pickup/driver-first order, rupee floats instead of int paise, an unmatched passenger charged, a wrong total, and stale fares after a re-home.

## 3H. Test run against the app (22 Dec 2026, branch `qa/test-suite`, app commit `ab32a94`)

**How it was tested:**
- **Black-box:** `qa/app_adapter.py` drives the app's own `generate_carpools`, `cancel_driver` and `route_fares`.
- **Differential fuzzing:** `qa/fuzz_app.py` ran about **5,000 random datasets** (sparse and dense), comparing every output with QA's independent oracle. That covered about 5,000 cancellations and 2,000 two-driver cancellations.
- **Hostile input files:** 35 of them.
- **Scale stress:** large cars and dense neighbourhoods.
- **UI:** headless Streamlit sessions (`qa/test_ui.py`).

**Result:** 64 automated tests, **58 pass, 6 fail**. The 6 failures come from **4 defects**, plus 1 minor finding.

### What is solid (no defect found)

| Area | Evidence |
|---|---|
| Daily plan: hard rules, **max passengers, min detour** | 5,000 random datasets, 0 violations, always optimal. Main data: 18 / 8 km |
| Reported numbers (detour, route km, summary) | Always match QA's independent calculation |
| Fares | Exact to the paisa everywhere. Leftover paise in ID order. Zero legs. ₹656.00 on main data |
| "Why unmatched" codes **and the numbers quoted in them** | All correct (no_driver_in_window / no_reachable_driver / outcompeted, "from 18 to 17") |
| "Why not this driver?" answers and numbers | All correct |
| "What would let more people travel" suggestions | Never bogus, never missing, numbers right |
| Fairness history + "take turns" mode | Never carries fewer people. Best-experience mode keeps min detour |
| Order of employees in the file, repeat runs | Same plan every time |
| Cancellation: protected seats, cancelled driver has no route, 2 cancellations in a row, fares after cancel | Correct |
| Bad input files | All 35 handled: clear message naming the employee and field, no crash |
| D02 demo | 15 matched. P03, P04, P05 unmatched. Nothing else changes ✅ |

### Defects

**QA-02 [HIGH]: a cancelled driver silently comes back after any sidebar change.**
- **Steps (UI):** cancel D02 and approve (15 of 22). Then mark **any** person "Not travelling" (e.g. P12, who had no seat anyway), or switch the fairness mode.
- **Expected:** D02 stays cancelled. The plan is updated for the new absence.
- **Actual:** the original plan returns. **D02 (who is sick) is shown driving P05, P04, P03**, and the screen shows "18 of 21". Only a yellow warning appears. Changing the setting back restores the cancellation.
- **Why it matters:** this breaks the requirement "the cancelled driver must have no route". A late "I'm not coming" from anyone undoes the cancellation.
- **Test:** `qa/test_ui.py` (2 tests).

**QA-03 [MEDIUM, conflicts with a Product decision]: a cancellation moves passengers to other cars.**
- **Found by fuzzing.** Repro: `qa/fixtures/replan/R14_*` (7 people).
- **Steps:** before the cancellation, D1 has P2, D2 has P3, and D3 has P1. Cancel D2.
- **Expected (decision: everyone keeps their car):** P1 stays in D3. P3 unmatched.
- **Actual:** the app moves **P1 from D3 to D1**, so that P3 can take D3. One more person is carried, but P1's car changes at the last minute.
- **Also:** the UI tells the organiser "Everyone riding with another driver keeps a seat, **though some may change car**". `cancellation.py` ranks "carry more people" above "nobody moves car".
- **Main data:** not triggered when a single driver is cancelled.
- **Action:** Product to choose. Either keep the decision (Engineering makes "nobody changes car" a rule, and the caption changes), or accept moves (QA switches to `CARPOOL_REPLAN_POLICY=keep_ride`).
- **Tests:** `test_replan` R14 and `test_ui`.

**QA-04 [MEDIUM]: some 30-person datasets take minutes, or are refused.**
- **Steps:** `qa/fixtures/F23_dense_neighbourhood.json`. 5 drivers with 4 seats, 25 passengers living within 4 km of each other, generous windows.
- **Expected:** a plan within seconds. The brief says the app must load other datasets in the same format.
- **Actual:**
  - more than 2 minutes: the plan alone takes about 75 s, and then each unmatched passenger's explanation re-solves the whole problem.
  - With 6-seat cars and an 8 km detour, it **refuses**: "Too many possible passenger groups…".
- **Cause:** every possible passenger group is listed per car, then solved goal by goal. The detour and extra-travel goals take about 30 s each.
- **Main data:** fine (0.3 s).
- **Test:** `test_app_blackbox` TC42.

**QA-01 [LOW, downgraded]: a freed seat can go to a previously unmatched passenger.**
- **Repro:** R13.
- **Why it's Low:** fuzzing shows this **can't happen from the app's own plan**. The app's plan is always optimal, so no healthy car has a free seat that a waiting passenger fits. It only appears when the starting plan wasn't made by the app.

**Minor:** IDs that differ only by a trailing space (`"D01"` and `"D01 "`) are accepted as two different people.

**Open question (not a defect):** leftover paise go to `P10` before `P9` (plain text order). This is consistent with QA's assumption in question 8.

## 4. How to run

```bash
# 1. QA's own tools: no app needed (proves the validator catches each rule break)
python3 -m unittest discover -s qa -v

# 2. Check any exported result from the app (file or paste via stdin)
python3 qa/validate.py employees.json result.json
pbpaste | python3 qa/validate.py employees.json -

# 3. Black-box tests against the real app (any stack). {input} = dataset path,
#    {output} optional (else the JSON is read from stdout)
CARPOOL_CMD="node app.js {input}" python3 -m unittest discover -s qa -v
CARPOOL_CMD="python3 main.py --data {input} --out {output}" python3 -m unittest discover -s qa -v

# 4. See the best possible answer for any dataset
python3 qa/oracle.py qa/fixtures/F12_greedy_trap.json

#    (validate.py also checks fares_paise if exported, and prints the expected fares if not)

# 5. Sick driver: validate the app's re-plan (export before and after)
python3 qa/validate_replan.py employees.json before.json after.json D08 [--policy keep_car|keep_ride|full]
python3 qa/oracle.py employees.json --previous before.json --sick D08   # best possible re-plan

# 5b. Against THIS app (Streamlit; adapter calls its engine directly, needs requirements.txt installed)
CARPOOL_CMD="python3 qa/app_adapter.py {input}" \
CARPOOL_REPLAN_CMD="python3 qa/app_adapter.py {input} --previous {previous} --sick {sick}" \
python3 -m unittest discover -s qa -v

# 5c. Aggressive differential fuzzing of the app engine (N datasets, random seed)
python3 qa/fuzz_app.py 2000 7          # smallest repro per defect -> qa/fuzz_findings/
python3 -m unittest qa.test_ui -v       # headless UI regression tests (needs streamlit)

# 6. Sick driver black-box tests: app gets the dataset, the previous plan and the cancelled IDs.
#    {sick} is ALL drivers cancelled so far (e.g. "D02,D08" for a second cancellation).
CARPOOL_CMD="node app.js {input}" \
CARPOOL_REPLAN_CMD="node app.js {input} --previous {previous} --sick {sick}" \
CARPOOL_REPLAN_POLICY=keep_car python3 -m unittest discover -s qa -v
# CARPOOL_REQUIRE_FARES=0 if the app shows fares on screen only (fare tests then skip)
```

**Interface ask for the re-plan:** the app must re-plan **from the previous arrangement** (`{previous}`), not compute a fresh plan without the sick driver. A fresh plan can silently move or bump people who were already told their ride (TC71).

**Ask for Engineering:** a CLI entry point (or flag) that takes a dataset path and prints or writes the JSON export. That makes every case above automatic, even if the main product is a web UI.

## 5. Open questions for Product to take to the customer

1. Does "arrive within window" mean only the driver's arrival time matters (no travel-time model)? QA assumes **yes**, per the brief.
2. Can a driver choose not to drive? Assumed **no**: all drivers are active and listed.
3. If two arrangements carry the same number of people, is lower total detour the right tie-breaker, or fewer cars / fairer detours?
4. Should unmatched passengers be told *why* (window vs detour vs no seats)?
5. ~~Sick driver: which re-plan policy?~~ **Answered: `keep_car`.** Nobody who has a ride loses it or changes car.
6. ~~Sick driver: may a healthy car's pickup order change?~~ **Answered: yes**, to fit stranded passengers into vacant seats.
7. ~~Sick driver: should freed seats help previously unmatched passengers?~~ **Answered: no.** Only the cancelled driver's passengers, who had already been notified of their rides.
8. **Fares:** "ascending employee-ID order": QA assumes **plain text order** (`D01 < P01 < P02`). Same as numeric for zero-padded IDs like ours, but different for `P9` vs `P10`. Confirm.
9. **Fares:** should drivers see that their share drops as passengers join (an incentive to carpool) in the UI?
