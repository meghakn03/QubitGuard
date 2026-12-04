# Calibration extension validation record

Validated on 4 December 2026, using the versions recorded in `requirements.lock`.

## Completed

- **38 pytest tests passed**, including all original QEC tests and the calibration scientific/API tests.
- Known Lindblad T1 and echo-T2 limits agree with analytic exponentials; ideal echo refocuses static detuning.
- Signed Ramsey XY detuning and decay constants recover known physical parameters on high-shot fixtures.
- Ideal and deliberately miscalibrated X-pi channels produce the expected Qiskit fidelity behavior.
- Same-environment repeated calibration runs have matching scientific SHA-256 fingerprints, and changing policy order preserves each policy's results.
- All monitoring, fitting and verification shots are charged to the per-seed ceiling. Independent evaluation shots are counted separately. Budget exhaustion is visible.
- Deliberately flagged fits never change control settings. Input constraints, persisted job results, history isolation and JSON/CSV/offline HTML exports are checked.
- TypeScript compilation and Vite production build passed. Plotly emits a nonfatal bundle-size advisory.
- `pip check` reports no broken requirements; launcher shell syntax and Docker Compose configuration checks pass.
- `./start.sh --local` successfully builds and starts the full app at `http://localhost:8766`.
- The public-URL smoke check passed for both the QEC experiment path and all four calibration strategies, with completed jobs and JSON/CSV/self-contained HTML exports.
- A full three-seed, four-strategy browser benchmark completed. Visual/browser checks covered strategy plots, Ramsey fits, confidence intervals, saved history, the decision log, and reproducibility metadata.
- Mixed-drift and stationary CLI benchmarks generated real measurements and offline reports. Summaries and provenance are checked in; the full outputs are under ignored `data/calibration-mixed/` and `data/calibration-steady/`.

## Verification limits

Docker's daemon did not respond to the availability check on this machine, so the updated images were **not built or run during this extension**. The Compose file validates, the Python lock is installed/tested natively, and the Docker runtime includes the numerical libraries' C++/OpenMP runtime dependencies. Use `./start.sh --local` for the validated running path. A fresh container build is configured in CI but has not been run remotely in this session.

The host had very little free disk space. Clearing pip's disposable download cache allowed native dependency installation; no user documents or container images were removed. A full image build will need enough free disk space and a responsive Docker daemon.

Starlette emits a deprecation warning for its HTTPX test-client adapter; tests pass. Fit uncertainty is conditional and approximate, and three-seed t intervals are wide. These numerical/reporting limits are documented in the scientific methodology and visible in the app.
