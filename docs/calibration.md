# Calibration lab: methods, architecture and interpretation

QubitGuard 0.2 adds a simulated single-qubit calibration lab alongside the original Stim error-correction workspace. It characterizes a qubit using Rabi, Ramsey XY, T1 and Hahn-echo T2 experiments, fits noisy counts, optimizes drive settings, and benchmarks drift recovery across matched scenarios.

## Run

```sh
./start.sh --local
# http://localhost:8766 — API, dashboard, worker and SQLite in one process
```

Native mode requires Python 3.11 and Node.js 22+. It creates `.venv311`, installs the lock if imports are missing, builds the dashboard, and serves it through FastAPI. It runs in the foreground; Ctrl+C stops it. `QUBITGUARD_PORT` changes the port. If port 8766 is occupied by a previous Docker deployment, stop that deployment or choose a different port.

`./start.sh` retains the existing Docker Compose workflow. Docker Desktop/Engine must be running. Calibration dependencies are included in `requirements.lock`; the runtime image includes C++ and OpenMP runtime libraries. Scientific source builds on ARM may take several minutes. Both launch paths use the same engine and API.

```sh
source .venv311/bin/activate
python -m pip install --no-deps -e .
qubitguard-calibrate benchmarks/calibration-mixed.json --output data/calibration-mixed
qubitguard-calibrate benchmarks/calibration-steady.json --output data/calibration-steady
```

Each output directory contains `results.json`, `timeline.csv` and an interactive, self-contained `report.html`. The HTML includes Plotly JavaScript inline and works without an account, API key or CDN. Open the dashboard's saved-run history to retrieve API-created runs; CLI runs produce reports without inserting database records.

## A physical model with explicit units

All pulse/idle times are microseconds; frequencies are MHz (cycles per microsecond). A single qubit evolves in the drive's rotating frame under

`H = -π(f_true - f_control) Z + π f_Rabi gain amplitude (cos(phase) X + sin(phase) Y)`.

QuTiP constructs the Lindblad generator and solves its propagators. The relaxation operator is `sqrt(1/T1) |0><1|`, because the physical ground state is |0>. Pure dephasing uses `sqrt(gamma_phi/2) Z`, where `gamma_phi = 1/T2_echo - 1/(2 T1)`. Configuration validation requires `T2_echo <= 2 T1`; slow lifetime drift is parameterized through the pure-dephasing rate to preserve this constraint.

State preparation, Ramsey analysis and Hahn-echo refocusing pulses are ideal. Drive pulses in validation are finite-duration, miscalibrated, noisy operations. Symmetric readout flips occur independently with configured probability e, which is assumed known to the monitor. The model is a pedagogical rotating-frame model, not a pulse-level representation of a particular processor. It has no leakage, crosstalk, finite-temperature excitation or readout drift.

### Experiments

| Experiment | Preparation / evolution | Fitted result |
|---|---|---|
| Rabi | Ground state, reference-amplitude drive for a variable duration | Oscillation frequency, contrast, offset, phase; inferred device gain |
| Ramsey XY | Ideal +X state, idle, ideal X/Y analysis quadratures | Signed detuning, static Gaussian broadening, contrast, offset, phase; derived T2* |
| T1 | Ideal excited state, variable idle delay | Exponential relaxation lifetime plus contrast/offset |
| Hahn echo | Ideal +X state, two equal idles around an ideal X refocusing pulse | Echo coherence lifetime plus contrast/offset |

Ramsey uses two quadratures, `(I+X)/2` and `(I-Y)/2`, so detuning sign is identifiable. In addition to Markovian decay, its signal is averaged over a static Gaussian frequency distribution. Since the idle Hamiltonian commutes with Z dephasing, this adds the exact factor `exp[-(2π sigma t)^2 / 2]`. The echo cancels this static contribution. T2* is the time at which the combined Ramsey envelope reaches 1/e; it differs from echo T2.

The static broadening ensemble is applied to Ramsey characterization **only**. Gate and held-out validation channels use the instantaneous deterministic detuning and Markovian noise. Reports state this model mismatch; gate scores must not be interpreted as integrating the full quasi-static ensemble.

T1 and T2 are properties being estimated. The optimization changes drive amplitude and frequency; it does not directly increase those lifetimes. Rabi reference amplitude is always 1, allowing a device-gain estimate independently of the current amplitude correction.

## Fitting and measurement design

SciPy bounded nonlinear least squares fits the measured success fractions. Residuals are weighted by approximate binomial standard errors using `(count + 0.5)/(shots + 1)` to avoid zero variance at boundary counts. Ramsey and Rabi frequency searches initialize nonlinear fits and reduce local-alias failures. These are weighted least-squares fits, not exact binomial maximum-likelihood inference.

Covariance comes from the inverse local information matrix, scaled up when reduced chi-square exceeds one. Reported 95% intervals are approximate, conditional on fitted nuisance lifetimes. They can cross parameter bounds and do not include every source of model uncertainty. T2* is a derived point estimate without an interval. Nonconvergence, poor identifiability, fit-bound hits and reduced chi-square above four flag a fit. An update requires all four fits to pass; flagged data remain available for inspection.

Periodic calibration samples uniformly spaced settings. Adaptive policies first acquire 13 pilot settings per experiment, then select unique additional settings with greedy local D-optimal design, using parameter estimates and numerical model derivatives. Ramsey settings cost two quadratures. The total number of settings and shots per full calibration matches the periodic method; potential savings come from avoiding unnecessary full calibrations, not giving adaptive policies free measurements. Invalid pilot fits fall back to deterministic settings. Adaptive design is local to the estimated model and can be suboptimal.

## Controllers do not receive hidden truth

`physics.py` is the instrument and evaluator. `fitting.py` accepts measurement records. `controller.py` receives estimated observations, previous controls, and configuration; it never accepts `DeviceState`. The orchestration provides acquisition callbacks and only the offline scoring branch reads true parameters.

| Strategy | Decision rule |
|---|---|
| No recalibration | Keep amplitude 1 and frequency offset 0 for the whole episode |
| Periodic | Recharacterize at cycle 0 and every configured interval |
| Uncertainty-triggered | Use lightweight Rabi and Ramsey XY probes; trigger when a residual's approximate 95% interval lies beyond the target tolerance |
| Gaussian process | Smooth recent monitor estimates with separate scikit-learn GPs for frequency and gain, then apply the same evidence-of-drift rule |

Each GP uses a fixed Matern-3/2 kernel, a 12-observation rolling window, scaled outputs and heteroscedastic observation variances. It estimates the current drift state; it does not claim to learn an optimal control policy or perform future-drift forecasting. A safety refresh occurs when uncertainty remains large at a bounded scheduled interval. A probe's single Ramsey delay has a finite unambiguous frequency range; configured scenarios keep residuals well inside it. Initial full calibration is attempted at cycle zero.

SciPy minimizes estimated coherent X-pi infidelity over bounded drive amplitude and frequency. The objective uses the fitted gain and detuning, not true parameters. Fresh before/after verification sequences test the candidate. The update is rejected for fit-quality failures, optimizer failures, or a statistically clear validation regression using a conservative approximate standard-error rule. This rejects clear regressions, not every possible degradation. The candidate is never selected by its exact simulator fidelity.

## Fairness, budgets and independent evaluation

All policies receive identical per-seed physical drift paths. Common seeded uniforms at shared measurement settings support matched comparisons; different controls or adaptive delays yield different observations. The device state is held fixed during a cycle, including calibration acquisition. Recalibration duration does not advance the drift clock, so this is a shot-efficiency benchmark rather than a wall-clock control simulation.

Each strategy has the same calibration shot ceiling **per seed**. Fitting, monitoring, and before/after verification all count toward it. A full update is attempted only when enough shots remain for the entire bundle; otherwise the timeline records `budget_exhausted`. Monitoring can continue while its smaller cost still fits. Equal ceilings do not imply equal consumption.

Four held-out sequences score every policy on every cycle: X repeated 1, 2, and 5 times, plus a Ramsey-return sequence with a two-microsecond idle. Qiskit defines the circuits and ideal targets; QuTiP supplies physical channels, applied via Qiskit density matrices. Scoring shots have a disjoint random stream and are not fed back into the controller. Their fixed cost is reported separately, because counting them as calibration would obscure the cost of the actual policy.

The exact simulated average X-pi gate infidelity uses Qiskit `average_gate_fidelity` on the QuTiP channel converted to `SuperOp`. This is an offline evaluator metric, not randomized benchmarking, a hardware measurement, or a single-shot error probability inferred from the same fit.

## Metrics and reports

- Calibration shots and independent evaluation shots.
- Mean exact gate infidelity and mean held-out validation error.
- Frequency RMSE and relative amplitude RMSE.
- Fraction of cycles satisfying both configured parameter tolerances.
- Shots spent when first reaching those tolerances, or null when never reached.
- Recovery cycles after an abrupt jump: first of two consecutive in-target cycles. Unrecovered events are explicitly censored, not assigned zero or omitted.
- Accepted/rejected updates, flagged fits and empirical interval-coverage counts.

Coverage compares fit intervals with hidden evaluator truth at actual calibration events, including flagged fits. Policy-selected and repeated events are correlated. These descriptive counts are useful diagnostics, not a certification of 95% coverage; the UI states that limitation. Exact gate scores and tracking tolerance can disagree because a short X pulse is less sensitive to frequency error than a longer idle sequence.

Aggregate metrics use seed-level means and 95% Student-t intervals across seeds. Paired comparisons first subtract the periodic result within each seed. With only one seed, intervals are unavailable; with three seeds, intervals can be wide and can extend outside physical ranges. No metric is silently clipped or used to claim a guaranteed policy winner. Summary plots show means, not per-shot uncertainty bands.

## Reproducibility and storage

Seeds key drift, fitting measurements, monitoring, verification and independent evaluation separately. The SHA-256 fingerprint covers the complete scientific payload (configuration, records, decisions and aggregates), excluding elapsed time and runtime metadata. Same-environment reruns are checked bit for bit. Floating-point solver and fitting differences across architectures or library versions can change decisions; record versions, platform and engine version rather than assuming a seed guarantees cross-platform identity.

The existing SQLite file gains a separate `calibration_runs` table. QEC history is untouched. Both job types share the existing bounded four-job queue and one worker, preventing unbounded concurrent numerical work. Startup marks interrupted runs failed. Keep one Uvicorn worker; this is a local, single-user application without a distributed queue or remote hardware connection.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/calibration/runs` | Validate and enqueue a benchmark (202) |
| GET | `/api/calibration/runs?limit=50&offset=0` | Saved benchmark history |
| GET | `/api/calibration/runs/{id}` | Status, progress, config and results |
| GET | `/api/calibration/runs/{id}/export?format=json` | Complete scientific payload |
| GET | `/api/calibration/runs/{id}/export?format=csv` | Seed/policy/cycle table |
| GET | `/api/calibration/runs/{id}/export?format=html` | Offline interactive report |

Request validation returns 422, missing records 404, queue exhaustion 429, and incomplete exports 409. Backend completion logs include the run ID, elapsed time and fingerprint. Unexpected failures persist a sanitized message and log the exception. Schemas are available at `/docs`.

## Validation

The automated suite retains QEC tests and adds physical limiting-law checks, signed Ramsey recovery, T1/T2 parameter recovery, ideal/noisy gate fidelity checks, deterministic repeated runs, policy-order invariance, full budget accounting, visible exhaustion, rejected-fit safety, input validation, persistence and JSON/CSV/offline HTML exports. The shared application smoke script exercises both QEC and calibration through the public URL. CI also generates a small calibration report artifact.

## Primary references

- [QuTiP dynamics solvers](https://qutip.readthedocs.io/en/stable/apidoc/solver.html)
- [Qiskit quantum-information measures](https://quantum.cloud.ibm.com/docs/en/api/qiskit/quantum_info)
- [scikit-learn GaussianProcessRegressor](https://scikit-learn.org/stable/modules/generated/sklearn.gaussian_process.GaussianProcessRegressor.html)
- [SciPy least_squares](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.least_squares.html)
