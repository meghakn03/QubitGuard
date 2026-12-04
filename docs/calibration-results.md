# Recorded calibration benchmarks

Actual simulations, run on 4 December 2026 with three matched seeds (11, 23, 37), 16 cycles and a 40,000-shot calibration ceiling per policy per seed. Each full update uses 25 settings per experiment, 64 shots per setting, and fresh verification shots. Independent evaluator shots are additional and reported separately.

These are finite-sample observations under the [documented model](calibration.md), not proof of statistical superiority. Seed-level Student-t intervals and paired differences are in the recorded JSON; three seeds often give wide intervals.

## Gradual drift plus a sudden jump

| Policy | Calibration shots | Mean X-pi infidelity | Held-out error | Frequency RMSE (MHz) | Cycles in target |
|---|---|---|---|---|---|
| No recalibration | 0 | 1.4792% | 15.407% | 0.04397 | 0.00% |
| Periodic | 36,096 | 0.3575% | 4.362% | 0.01616 | 45.83% |
| Uncertainty-triggered | 36,160 | 0.2719% | 3.672% | 0.01417 | 35.42% |
| Gaussian process | 36,160 | 0.2598% | 3.495% | 0.01359 | 43.75% |

Scientific payload SHA-256: `deeec395e86b777c6aeb610a3c0937fef365e7f8673b6003550f15e40b6572b4`.

The Gaussian-process strategy reduces the observed average gate infidelity versus periodic calibration, but spends slightly more shots and has a lower fraction of cycles inside the strict parameter tolerances. Short gate fidelity, idle-sequence validation and parameter tracking measure different things. Report the tradeoff rather than calling one strategy universally better.

### Fit diagnostics and descriptive interval coverage

| Policy | Flagged fits / total | Detuning intervals covering truth | T1 intervals covering truth |
|---|---|---|---|
| No recalibration | 0 / 0 | No fits | No fits |
| Periodic | 5 / 48 | 11 / 12 | 11 / 12 |
| Uncertainty-triggered | 5 / 44 | 11 / 11 | 11 / 11 |
| Gaussian process | 4 / 44 | 11 / 11 | 11 / 11 |

These counts include flagged fits at the policy-selected calibration events. Repeated observations are correlated; conditional local intervals are not guaranteed to have nominal 95% coverage. Full coverage counts for every fitted physical parameter are in JSON.

## Stationary, initially miscalibrated device

| Policy | Calibration shots | Mean X-pi infidelity | Held-out error | Frequency RMSE (MHz) | Cycles in target |
|---|---|---|---|---|---|
| No recalibration | 0 | 1.7317% | 17.533% | 0.02500 | 0.00% |
| Periodic | 36,096 | 0.2423% | 3.074% | 0.00474 | 91.67% |
| Uncertainty-triggered | 27,136 | 0.1737% | 2.441% | 0.00372 | 95.83% |
| Gaussian process | 24,128 | 0.1737% | 2.441% | 0.00372 | 95.83% |

Scientific payload SHA-256: `e34058d02abdd594b4a822953be58f4d3750eb11717b6be0c322e125afd96636`.

The Gaussian-process strategy uses 33.16% fewer calibration shots than periodic recalibration in this run. This stationary case tests avoiding unnecessary full recalibrations after an initial correction; it does not establish the same saving under sudden drift.

### Fit diagnostics and descriptive interval coverage

| Policy | Flagged fits / total | Detuning intervals covering truth | T1 intervals covering truth |
|---|---|---|---|
| No recalibration | 0 / 0 | No fits | No fits |
| Periodic | 7 / 48 | 9 / 12 | 11 / 12 |
| Uncertainty-triggered | 5 / 32 | 6 / 8 | 8 / 8 |
| Gaussian process | 4 / 28 | 5 / 7 | 7 / 7 |

These counts include flagged fits at the policy-selected calibration events. Repeated observations are correlated; conditional local intervals are not guaranteed to have nominal 95% coverage. Full coverage counts for every fitted physical parameter are in JSON.

## Reproduce

```sh
source .venv311/bin/activate
qubitguard-calibrate benchmarks/calibration-mixed.json --output data/calibration-mixed
qubitguard-calibrate benchmarks/calibration-steady.json --output data/calibration-steady
```

Open `report.html` in either output directory for the self-contained interactive report. Raw measurements, fitted curves, decisions and exact per-cycle evaluator metrics are in `results.json`. Version and platform provenance are saved with each report; numerical differences across environments can change threshold decisions.
