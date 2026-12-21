# When Should an LLM Agent Check Before Retrying?

A meeting-room service timed out. Did the request fail, or did the service lose its reply after saving the booking?

**The model checked after all 320 timeouts. It still missed 43 bookings.** In each miss, the schedule contained only the old reservation and the model stopped. A rule that excluded the known ID and retried an absent write produced 320 exact states. It still returned 21 incorrect or incomplete answers.

This repository contains a two-tool Python agent, a simulated booking service and a matched experiment for [CSC5051, project A4](https://nlp-course-cuhksz.github.io/final-project.html#A4) at The Chinese University of Hong Kong, Shenzhen, Fall 2026. No live booking service or agent framework is involved.

![Recorded example with the three policies side by side](demo/replay.png)

## Reproduce the main table offline

Use a local copy of this directory. Python 3.12.16 on macOS was the original environment. The tables, tests and replay builders use the standard library. No credentials or network access are needed for the following command.

```sh
python3 -B -m analysis.main
```

The command validates the paired matrix and writes 19 CSV files under [results](results/). It prints the full [main table](results/summary.csv). To preserve the archived files, select an empty output directory with `--out checks`. The [analysis notes](analysis/README.md) explain the denominators and resampling.

### What you should see

| Main policy | Exact / 800 | Recovered / 640 | Duplicates | Other writes | Verified | Tools per success | Model USD per success |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Plain Retry | 560 | 400 | 80 | 0 | 320 | 3.00 | 0.000179 |
| Typed Error Feedback | 756 | 596 | 0 | 0 | 740 | 2.09 | 0.000213 |
| Bounded Repair | 800 | 640 | 0 | 0 | 779 | 2.00 | 0.000143 |

All 640 assigned faults per policy fired. Each exact success adds one suitable reservation, preserves prior bookings and makes no extra write. A verified success also requires a correct reply with a unique ID and sufficient public evidence under the active service contract. Each cost numerator includes failures. A zero denominator gives `N/A`.

### Inspect the evidence

- Open [demo/index.html](demo/index.html) in a local browser. It contains all 2,400 main trajectories. Press **A** to hide or reveal server state, **S** to switch between the paired timeouts and **End** to show the outcome. The [demo notes](demo/README.md) include case links.
- In H003, repeat 17, the harness automatically repeated the booking and caused a duplicate. The model then wrote the reply. In H002, repeat 73, the old reservation matched every requested field. Use both timeout states to separate a missed booking from a missing ID.
- Open [explorer/index.html](explorer/index.html) locally. Change the share of post-commit timeouts, the price of a read, the duplicate penalty and the number of suitable rooms. The page computes projections from measured endpoints. Both HTML files work offline.

## Where the policies differ

For the primary comparison, each policy faces the same 80 cases, two repeats and two timeout conditions. The model requests the first booking. The service either returns `TIMEOUT` before it writes or returns the identical signal after it commits. A complete read of that date shows each booking ID, room, capacity, title, start, duration and headcount. The user identifies the existing booking to preserve.

| Timeout policy | First reads / 320 | Exact | Duplicates | Verified | Tools per success |
| --- | ---: | ---: | ---: | ---: | ---: |
| Plain Retry | 0 | 240 | 80 | 0 | 3.00 |
| Typed Error Feedback | 320 | 277 | 0 | 261 | 2.74 |
| Bounded Repair | 320 | 320 | 0 | 299 | 2.50 |
| Forced Query, control | 320 | 277 | 0 | 255 | 2.74 |
| Keyed Retry, different server contract | 0 | 320 | 0 | 297 | 2.00 |

**H1.** Bounded Repair improved exact timeout success over Typed Error Feedback by 13.44 percentage points. The 95% paired interval was [9.69, 17.19] points. All 43 gains followed pre-commit timeouts. In the two repeats Typed achieved 140/160 and 137/160. Bounded achieved 160/160 in each. Among lost responses alone, Typed produced 144 verified replies and Bounded produced 140.

**H2.** After the original request took one of two available rooms, Plain Retry duplicated 80/80 bookings. Bounded Repair duplicated 0/80. With one room, both retries returned `NO_CAPACITY` and the original booking survived. The baseline's state could be correct without a verifiable receipt.

**Controls.** A mandatory first query followed by free model choice gave 11 paired wins and 11 losses against Typed. The interval on the difference was [−2.81, 2.50] points. Both already read on every timeout, so this control cannot isolate reading versus never reading. Giving the server an idempotency key prevented duplicate commits. Only the service and scorer used the key. The model received the same prompt and could still give a wrong final reply.

![Measured timeout outcomes projected to a range of lost-response shares](results/figures/timeout_tradeoff.png)

**H3.** Let p be the post-commit fraction among timeouts. At unit tool prices, with one and two suitable rooms equally common, Plain Retry costs `(2 + 0.5p) / (1 − 0.5p)` calls per exact success. Bounded Repair costs `3 − p`. Their interior crossing is **35.42%**. The stratified bootstrap interval collapses to this point because these particular action paths and inventory shares are fixed. The crossing is 50.0% for one room and 26.8% for two. Uncached model charges alone cross at 13.41% [13.36%, 13.45%]. The 21 plotted mixtures reweight observed trials. They do not estimate how often a live service loses a reply.

A separate [post hoc computation](analysis/stop_check.py) removes the redundant last call after a capacity rejection. This saves 80 calls while preserving all recorded final states. The projected crossing becomes 43.84%. This calculation cannot predict how the model would answer a shorter history.

## What failed

| Condition | Visible signal | Main failure mechanism |
| --- | --- | --- |
| Normal | Booking receipt | All policies succeeded in 160/160 trials. |
| Timeout before commit | `TIMEOUT` | Typed stopped after a read 43 times. It reported 27 failures and 16 unknown outcomes. |
| Timeout after commit | `TIMEOUT` | Plain added a second room in 80 trials. Some final replies confused an old booking with a new one. |
| Rate limit | `RATE_LIMIT` with one second of virtual waiting | All harnesses respected the delay. Typed read and stopped once. |
| Invalid time | `INVALID_ARGUMENT` on a missing UTC+08:00 offset | The same argument remained invalid. Plain failed all 160. Typed and Bounded repaired all 160. |

The [failure table](results/failure_reasons.csv) gives reproducible case IDs. The [exploratory history table](results/exploratory_history.csv) stratifies failures by old bookings. Typed missed 32/40 pre-commit cases with a full field match. It missed 6/40 with a related title and 5/80 with an unrelated booking. Tool order and date format covary with the first two conditions. Treat this as an association.

Twelve Bounded confirmations contained an empty ID and nine replies incorrectly reported multiple new bookings. A JSON schema can require a string while accepting an empty value. We kept these responses. A stale read, a late commit or a concurrent writer could also break the comparison rule. We test one hosted model on synthetic English requests, with explicit old IDs and no pending writes.

## Experiment and environment

- [Study protocol](STUDY.md), [analysis plan](analysis/PROTOCOL.md), [frozen manifest](freeze.json) and [environment](environment.json). The manifest records the development scores and SHA-256 digests. It predates every held-out request.
- [Eight development inputs](data/dev.jsonl) and [80 held-out cases](data/heldout.jsonl) use disjoint titles, dates and request patterns. The held-out set has ten templates. Four strata cross room availability with prior-booking similarity.
- The [prompts and tools](booking/prompts.py), [simulator](booking/service.py), [model loop](booking/harness.py), [scorer](booking/grade.py) and [request ledger](booking/billing.py) are local Python modules. The simulator resets per trial. Three tool executions, four model calls, 8,000 input tokens and 800 output tokens are the common ceilings per trial. The service exposes two tool definitions.
- We use `gpt-6-luna` with `reasoning_effort=none`. The requested and returned IDs match. The API received no sampling seed. Repeat labels 17 and 73 seed local ordering and identify independent calls. Identical prefixes within each case and repeat reuse a response. Costs for comparing policies include the full logical prefix.
- The [pilot](results/pilot.csv) tested `gpt-6-luna` and `gpt-5.4-nano-2026-03-17`. Luna met all three gates. Nano missed the first-booking gate at 14/16. The pilot used no held-out results.
- We resample the 80 cases within strata 10,000 times with seed 5051. Each draw preserves both repeats and the relevant policies and conditions. Curves use pointwise intervals. See [paired contrasts](results/paired.csv), [repeat spread](results/seed_spread.csv) and [sensitivity](results/sensitivity_crossings.csv).

### Requests, time and charges

The run took place on December 13, 2026 in Shenzhen. The append-only [journal](evidence/billing.jsonl) uses UTC. We used a local Apple M4 with 16 GB of memory. The main stage had ten workers. Model latency dominated runtime.

| Stage | Episodes | Physical requests | First to last request, seconds | Estimated USD |
| --- | ---: | ---: | ---: | ---: |
| Connectivity check | 0 | 1 | 2.5 | 0.0000034 |
| Pilot | 480 | 676 | 306.6 | 0.0683992 |
| Main | 2,400 | 3,339 | 572.1 | 0.2135701 |
| Forced Query | 320 | 438 | 76.7 | 0.0331370 |
| Keyed Retry | 320 | 320 | 56.1 | 0.0184416 |
| Total | 3,520 | 4,774 | | 0.3335513 |

The pilot span includes a pause after two initial blocks. The connectivity check returned text that did not exactly match the requested uppercase OK. Both models then produced valid tool-call responses. All provider requests completed. We observed no provider retries, cached tokens or unresolved reservations. The 4,774 requests used 2,480,391 input and 121,673 output tokens. Intentional simulated timeouts are separate from transport errors.

We used [OpenAI standard pricing](https://developers.openai.com/api/docs/pricing) and the [Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) and [Nano](https://developers.openai.com/api/docs/models/gpt-5.4-nano) cards on the experiment date. Per million uncached input and output tokens, Luna cost USD 0.10 and 0.50. Nano cost USD 0.20 and 1.25. The total estimates usage charges from returned counts. See the [audit receipt](evidence/audit.json).

## Verify the archive

If you extracted the release ZIP, first run `shasum -a 256 -c MANIFEST.sha256` from the extracted `recovery/` directory. The manifest covers the archived files before you regenerate anything.

Run these commands from the same directory.

```sh
python3 -B -m booking.freeze
python3 -B -m unittest discover -s tests
python3 -B -m unittest analysis.test_analysis
python3 -B audit.py
python3 -B -m analysis.stop_check
python3 -B demo/build.py --check
python3 -B explorer/build.py --check
```

The auditor computes outcomes directly from state transitions. A separate replay reconstructs request hashes, uses recorded model answers and checks the entire trajectory apart from local timing jitter. The audit checks all 3,520 episodes, both controls and the physical charges. It also verifies that the main counts agree with the CSV. The original request ledger contains filtered responses, request hashes and usage. Rebuild the exact request bodies from the frozen prompt code and public observations.

For fresh CSVs, run `python3 -B -m analysis.main --out checks` followed by `python3 -B audit.py --summary checks/summary.csv`. With Node.js, `node explorer/check.cjs` checks the browser math against the archived CSVs.

### Regenerate the figures

The optional [plot dependencies](requirements-plots.txt) are pinned to the original versions. Start with a clean Python 3.12 environment. After generating the tables in `checks`, run the following commands.

```sh
python3 -m pip install -r requirements-plots.txt
python3 -B -m analysis.plots --dir checks
diff -rq results checks
```

Installing packages may require a network connection. Plotting runs locally. With the pinned versions on the original Mac, all 19 CSVs, three PNGs and three PDFs matched byte for byte. FontTools 4.67.0 changed the embedded font name tables in the PDFs. The extracted text and rendered pixels at 270 dpi still matched. We used FontTools 4.69.1 for the archive.

## Optional paid replication

The following procedure makes new API requests only after you supply `--paid`. Use a new directory and a separate spending authorization. Check current prices and model availability first. The cap uses the dated rates in the manifest. A fresh execution may return different model answers.

1. Run `python3 -B prepare_rerun.py ../booking-replication`. This offline step copies the locked design and original pilot, with no held-out results or keys.
2. Enter the new directory with `cd ../booking-replication`. Provide `BOOKING_KEY_FILE` in your shell environment. Its value is the absolute path of an external file containing a single `CHATGPTKEY` assignment. Keep that file outside this directory.
3. Use the following commands on macOS or Linux. Stop if a step fails. To resume an interrupted stage, run the same command in the same directory.

```sh
python3 -B -m booking.run formal --workers 10 --paid
python3 -B -m booking.run ablation --workers 10 --paid
python3 -B -m booking.run idempotent --workers 10 --paid
python3 -B -m analysis.main
python3 -B audit.py
```

The journal reserves the maximum charge for each attempt before dispatch. Pilot, main and controls have respective pool limits of USD 1.50, 7.50 and 1.00 under the USD 10 total cap. The copied pilot charges remain in the journal for reconciliation. Subtract them when measuring new spending. A transient provider failure allows one explicit retry. Unknown charges keep the full reservation. Resume reuses successful responses by slot and request digest. It never retries a poor model answer.

## Research context and attribution

[ReAct](https://arxiv.org/abs/2210.03629) motivates the action loop. [τ-bench](https://arxiv.org/abs/2406.12045) evaluates stateful tool use. [Sun's paired benchmark](https://github.com/shushuyang231/ambiguous-tool-outcomes-benchmark), [LIMBO](https://arxiv.org/abs/2609.29095), [RetryBench](https://arxiv.org/abs/2610.15884) and [verified tool calls](https://arxiv.org/abs/2608.02645) study closely related failures. This project adds a controlled room-inventory comparison, analysis of behavior after a successful read and an explicit cost threshold. We used the [function-calling documentation](https://developers.openai.com/api/docs/guides/function-calling) and consulted [Stripe's idempotency documentation](https://docs.stripe.com/api/idempotent_requests) for the separate keyed control.

OpenAI Codex generated implementation, synthetic cases, tests, analysis, visualizations and documentation under human direction. The evaluation uses deterministic state checks. The archive contains no real booking data, credentials or course materials. This student project acknowledges CSC5051 at CUHK-Shenzhen.
