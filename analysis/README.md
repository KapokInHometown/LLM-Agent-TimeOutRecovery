# Offline analysis

Run these commands from the directory that contains `analysis/`, `data/` and `evidence/`. They use the archived traces to reproduce the tables and figures offline.

```sh
python -B -m unittest -v analysis.test_analysis
python -B -m analysis.main
python -B -m analysis.plots
```

The tests and tables use the Python standard library. The figure renderer used Python 3.12.16, Matplotlib 3.11.2 and NumPy 1.26.4. To compare new output with the archived files, pass `--out checks` to the table command and `--dir checks` to the plot command. Use a fresh directory for each set of inputs.

The table command reads the frozen case list and the completed episode files. It checks every expected case, repeat, condition and policy before it computes the held-out tables. It includes each available control file in full. The option `--pilot` summarizes only the observed development rows. Pilot rows never enter the held-out estimates.

## Find a result

| File in `results/` | What one row describes |
| --- | --- |
| `summary.csv` | One main policy across the five equally weighted assigned conditions |
| `timeouts.csv` | A main policy or a control over the two equally weighted timeout conditions |
| `by_fault.csv`, `by_seed.csv`, `by_stratum.csv` | The same counts for a condition, repeat or case stratum |
| `by_seed_fault.csv`, `by_stratum_fault.csv` | A repeat or stratum within one condition |
| `seed_spread.csv` | Two observed repeat estimates, their mean and sample standard deviation |
| `paired.csv` | A matched left-minus-right difference and its 95% case bootstrap interval |
| `failure_reasons.csv` | A state or verification failure by scorer reason, stop cause and reply status, plus an example case and repeat |
| `exploratory_history.csv` | A post hoc breakdown of timeout outcomes by the old reservation's similarity to the request |
| `mixture.csv`, `crossings.csv` | A projected policy at one timeout mix, or a change in the ordering of two policy costs |
| `mixture_by_inventory.csv`, `crossings_by_inventory.csv` | A projection restricted to one or two suitable free rooms |
| `sensitivity.csv`, `sensitivity_crossings.csv` | A hypothetical loss at given prices, or its bounded-versus-plain switching point |
| `pilot.csv`, `pilot_by_fault.csv` | Development observations grouped by model, policy and optionally condition |

Rates and differences use proportions. Multiply a difference by 100 to get percentage points. `N/A` marks an undefined ratio, an unavailable interval or an inapplicable bound. The seed labels identify two hosted runs on the same cases. Their sample standard deviation is descriptive. The paired intervals resample whole cases within strata. See [the analysis plan](PROTOCOL.md) for the hypotheses and resampling design.

The following distinctions matter when interpreting the tables.

- `n` counts episodes. `cases` counts distinct booking scenarios. The `triggered` count can be smaller than `assigned_faults`. Recovery divides `recovered` by `triggered`. A correct initial request with an explicit offset can bypass the invalid-time rule.
- `success_rate` scores the actual state. `truthful_rate` counts correct conclusive replies, including correct failure reports. An unknown reply is an abstention. `verified_rate` requires success, the correct confirmation and supporting public evidence. `verified_share_of_recoveries` uses recovered episodes as its denominator. `false_success_rate` uses all episodes and `false_share_of_confirmations` uses confirmed replies.
- `query_first_rate` counts immediate reads after observed timeouts. The denominator includes stops. Only typed feedback leaves the first recovery decision to the model. A forced query changes the policy.
- `usd` sums the normalized model cost for full logical trajectories. It charges each shared prefix at the standard uncached rate. The separate spending ledger counts each physical request once. `mean_seconds`, `median_seconds` and `p95_seconds` measure trace latency. `wait_seconds` sums the virtual waits.
- In `paired.csv`, positive `delta` means a larger left-hand rate. A smaller duplicate rate counts as a win. `wins`, `losses` and `ties` count episode pairs. `discordant_cases` counts cases with any unequal pair. A zero-width empirical interval can result from a constant observed difference.

## Inspect the exploratory breakdown

We added `exploratory_history.csv` after inspecting failures. Each row groups timeout episodes by policy, assigned condition and the user's one existing reservation. In `same_request`, the old title, start, duration and attendee count all match the request. In `related_title`, the last three fields match and the old title adds “Prep”. In `different_slot`, the older meeting takes place at a different time.

`book_tool_first` counts prompts that list the booking tool before the query tool. The case generator always pairs an exact historical match with an ISO date and the booking tool first. It pairs the related title with an English month name and the query tool first. These differences prevent a causal estimate of title similarity. The table helps locate failures for replay.

`missing_after_read` counts missing reservations where the last tool action was a query. The next two columns count failed and unknown replies in that subset. `false_successes_empty_id` counts incorrect confirmations with no booking ID. Such a reply can accompany a correct final booking.

## Read a projected cost

For a chosen post-commit share *p*, mix the pre- and post-commit means for the cost and for exact success separately. Divide the mixed cost by the mixed success. This includes the cost of failures. `*_reps` counts the draws with a defined ratio. If any matched timeout pair lacks a trigger and other pairs remain, the additional `*_triggered.csv` tables use only case-repeat pairs with both exposures under every policy.

The crossing direction `left_lower_above` means the left policy costs less above the reported share. `left_lower_below` reverses the order. A direction of `left_lower` or `right_lower` indicates no interior reversal. Ties can occur at an endpoint. `bootstrap_crossings` counts draws with exactly one interior switch. The interval uses those draws. `same_direction_crossings` counts the subset with the observed ordering. A projected share is an assumption about the environment.

### Analytical check

Suppose every initial booking is correct and every assigned timeout fires. Let *m* be the fraction of cases with two suitable free rooms. Each attempted booking costs one unit, each read costs *q*, and each duplicate episode adds *d* units.

Plain Retry makes two calls unless the response was lost and only one room was available. In that case the service rejects both retries and the original booking survives. If a second room is available, the first retry creates a duplicate. Bounded Repair makes one read and retries only after a pre-commit timeout. Under these assumptions the expected losses per exact success are

```text
Plain     [2 + (1 − m)p + dmp] / (1 − mp)
Bounded   2 − p + q
```

An interior switch solves `m p² − [2 + (1 + q + d)m]p + q = 0`. For unit read cost and zero penalty, the analytical thresholds are 50% with one room, 26.79% with two rooms, and 35.42% with balanced inventory. These values follow from the simulator and decision rules. The empirical crossing code uses the observed endpoints, so errors and missed exposures can shift a measured threshold.

### Post hoc stopping rule

Run `python -B -m analysis.stop_check` to truncate the recorded Plain Retry paths at the first capacity rejection. The script checks that each omitted retry also received a capacity rejection and that the final state stayed the same. The 160 post-commit cases would use 320 tool calls instead of 400. The pre-commit total remains 320 calls. For a balanced inventory, a unit query price and no duplicate penalty, solve `2 / (1 − 0.5p) = 3 − p`. The crossing is 43.84%. This diagnostic changes only the projected tool count. It does not estimate new replies, token costs or model latencies. The original three policies and all measured results remain unchanged.
