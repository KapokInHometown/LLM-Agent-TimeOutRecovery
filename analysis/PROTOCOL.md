# Analysis plan

The unit of generalization is an independently specified booking case in the frozen simulator. Each main case produces two repeats, five assigned conditions and three policies. One case contributes 30 traces to the balanced comparison. The two timeout histories share a visible prefix. Neither these paired histories nor any shared model response provides another independent case.

## Outcomes and denominators

Use every completed assigned episode for exact success, duplicate writes, other unintended writes, reply accuracy, verified success and false success. Preserve unsuccessful runs. Count a duplicate episode once even if it contains several duplicate effects. Retain raw numerators and denominators for every group.

Recovery is exact success among episodes where the designated fault actually fired. Report exposure and non-exposure counts. Also report the fraction of recovered episodes with a verified answer. The query-first rate uses the action immediately after an observed timeout. Forced queries count as policy actions. Only the unrestricted feedback policy measures spontaneous choices. A stop counts in the denominator.

Use all model and tool calls, including those spent on failures. Divide aggregate calls and aggregate normalized API cost separately by the number of exact successes. Mark zero denominators as `N/A`. Charge every logical path for its full shared prefix at standard, uncached prices. Track paid requests once in the separate physical billing ledger. Trace latency covers model and local execution. Report virtual waiting separately. Real provider outages belong to the infrastructure audit.

## Matched contrasts

1. H1 is the primary comparison. Estimate the bounded minus typed difference in exact success across both timeout conditions, equally weighted.
2. H2 compares bounded minus plain duplicate rates after a lost response where multiple rooms are available. A negative difference favors bounded repair.
3. H3 examines the change in tool calls per exact success as the share of post-commit timeouts rises. Compare bounded repair with plain retry on the full balanced design. Show the two inventory groups separately.

Report failure-specific, per-seed, verified-success and mechanism-control contrasts as descriptive analyses. Compare the forced-query control to typed feedback and bounded repair on matched timeout episodes. Compare the keyed control to plain retry on the same cases when the corresponding controls are available.

## Uncertainty

Draw 10,000 paired bootstrap samples with a local random generator seeded at 5051. Sample cases with replacement within each inventory-by-similarity stratum at its observed size. Keep both repeats, all conditions and all policies of each selected case together. Use linearly interpolated 2.5th and 97.5th percentiles of the paired differences. Intervals for curves are pointwise. They describe sampling variation across these simulated cases under the observed model runs.

A constant observed contrast gives a degenerate empirical interval. For zero discordant cases, also report a one-sided 95% upper bound on the probability that a new independent case has any discordant pair. For zero cases with a specified adverse event, apply the same bound, `1 − 0.05^(1/n)`, where n counts cases. The bound refers to the event in at least one evaluated repeat of a case. It cannot identify the frequency of a fault in production.

## Mixture and crossing analysis

Use pre- and post-commit means from the assigned timeout scenarios. If some paired exposures do not trigger, show the separate estimate on pairs where both timeouts fired for every included policy. For p from 0 to 1 in increments of 0.05, weight the two means by 1 − p and p. Form each cost ratio *after* mixing the cost and success means. These curves project different fault prevalences from the fixed observations.

For each pair of policies, solve the equality of their two ratios by cross multiplication. The cost and success means are affine in p, so the resulting polynomial is at most quadratic. Accept only strict interior sign changes with two positive success denominators. Report ties, missing crossings and multiple crossings explicitly. For one observed crossing, give a conditional bootstrap interval across draws with one crossing and report their count. If fewer than 95% of draws have one crossing, label the estimate unstable. Do not infer a threshold when the observed curves never switch order.

For the cost sensitivity analysis, let each attempted booking cost one unit. Vary the query price q over 0, 0.25, 1 and 2, and the penalty d per duplicate episode over 0, 1 and 9. Report the expected loss per attempt and per exact success from the same mixture. The penalties are scenario assumptions. Report actual dollar costs separately.
