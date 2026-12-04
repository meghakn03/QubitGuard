**Tech stack:** Python, QuTiP, Qiskit, Stim, PyMatching, SciPy, NumPy, scikit-learn, FastAPI, React, TypeScript, Tailwind CSS, Plotly, SQLite, pytest, GitHub Actions and Docker Compose

# QubitGuard

**Quantum Calibration, Error Correction & Reproducible Benchmarking Platform**

QubitGuard combines simulated quantum calibration with error-correction benchmarking. The calibration lab fits Rabi, Ramsey XY, T1 and T2 echo measurements, optimizes drive settings, and compares drift-recovery policies. The QEC workspace uses Stim, PyMatching and baseline decoders to compare logical recovery and CPU decoding throughput. Both workflows run locally through a React dashboard and FastAPI, with persistent SQLite histories.

## New: adaptive quantum calibration lab

Run Rabi, signed Ramsey XY, T1 and Hahn-echo T2 experiments against a drifting QuTiP qubit. Fit shot-noisy measurements with SciPy, optimize drive amplitude/frequency, and compare no recalibration, periodic, uncertainty-triggered and Gaussian-process strategies. Qiskit independently evaluates held-out sequences and gate channels.

Start the complete app without containers:

```sh
./start.sh --local
```

Open **[http://localhost:8766](http://localhost:8766)**. The launcher builds React and serves the dashboard, FastAPI, the simulation worker and SQLite together. Python 3.11 and Node.js 22+ are required; the launcher bootstraps missing dependencies. Ctrl+C stops native mode. Docker remains available with `./start.sh` below.

The calibration dashboard provides strategy comparisons, fit curves and intervals, selected measurement delays, shot accounting, empirical interval coverage, recovery metrics, saved history, and JSON/CSV/offline interactive HTML exports. Controllers see measured counts and estimated uncertainty; only the instrument and evaluator see true parameters. All four strategies share drift paths and a calibration shot ceiling; scoring shots are independent and counted separately.

```sh
source .venv311/bin/activate
python -m pip install --no-deps -e .
qubitguard-calibrate benchmarks/calibration-mixed.json --output data/calibration-mixed
qubitguard-calibrate benchmarks/calibration-steady.json --output data/calibration-steady
```

Read [the calibration methods and API](docs/calibration.md), [recorded multi-seed results](docs/calibration-results.md), and [validation record](docs/calibration-validation.md). The original QEC workspace remains available in the sidebar. Adaptive policies are benchmarked honestly: fewer shots and lower error are measured outcomes, not guarantees.

## Run with Docker Compose

Install Docker Desktop (or Docker Engine with Compose), then run from this repository:

```sh
./start.sh
```

The launcher builds both images, starts all services in the background, and waits for startup.

Open **[http://localhost:8766](http://localhost:8766)**. Set `QUBITGUARD_PORT` to use a different local port. The first ARM Linux build may take several minutes because Stim and PyMatching can compile from source. Compilers remain in a separate build stage. No paid APIs, accounts, API keys, GPU or quantum hardware are needed.

```sh
docker compose logs -f backend    # experiment IDs, access logs, failures
docker compose down               # stop; preserve saved experiments
```

SQLite is stored in the named `experiments` volume. Removing that volume removes history. The frontend is bound to loopback and the backend is accessible only within the Compose network.

## Local development

Use **Python 3.11+** and **Node 22+**. The Python lock records the validated environment, while npm uses its package lock.

```sh
python3.11 -m venv .venv311
source .venv311/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
npm --prefix frontend ci
```

Start the backend in one terminal:

```sh
source .venv311/bin/activate
uvicorn qubitguard.api:app --host 127.0.0.1 --port 8765
```

Start the dashboard in another:

```sh
npm --prefix frontend run dev -- --port 5173
```

Open **[http://localhost:5173](http://localhost:5173)**. Vite proxies `/api` to port 8765. Interactive API documentation is at **[http://localhost:8765/docs](http://localhost:8765/docs)**. Local database: `data/qubitguard.sqlite`; override with `QUBITGUARD_DB`. Keep one backend worker. Do not use Uvicorn auto-reload during experiments; server restarts mark interrupted jobs failed.

## Try the main experiment

1. Select repetition code, distances 3 / 5 / 7, physical probabilities 1% / 3% / 5%, five rounds, and 10,000 shots per point.
2. Compare MWPM with majority vote. Run the experiment to sample real data; the dashboard never substitutes illustrative values.
3. Inspect logical error rates and 95% Wilson intervals. Toggle logarithmic scale to see small probabilities. Zero-failure points show an upper confidence bound on the log chart.
4. Select a results row to inspect that cell's decoding time, explore its first 16 syndrome samples, and export JSON or CSV.
5. Increase to 100,000 shots for narrower intervals. Saved experiments can be reopened from history.

Surface-code X and Z memories support MWPM and the no-correction baseline. Their circuit-level noise model differs from repetition's bit-flip model. The interface supports configuring seeds, shots, measurement rounds, distances, noise levels and decoder selection. The API supports odd distances through 15 and p through 0.2, with workload limits; the dashboard offers a practical subset.

## Recorded result

In the checked-in 100,000-shot repetition sweep at **p = 1%**, five rounds and seed 42, MWPM's observed logical failure probability fell from **0.437% (d=3)** to **0.028% (d=5)** to **0.001% (d=7)**. The last estimate is one failure; its 95% Wilson interval is approximately **0.0002%–0.0057%**. This is evidence of distance suppression under the specified model, not a threshold claim.

See [the full result tables](docs/results.md), [repetition raw results](benchmarks/repetition-results.json), and [surface raw results](benchmarks/surface-results.json). Each file includes environment provenance and sampled detection events.

## Reproduce benchmarks and run checks

```sh
qubitguard-benchmark benchmarks/repetition-scaling.json --output data/repetition.json
qubitguard-benchmark benchmarks/surface-scaling.json --output data/surface.json
pytest -q
npm --prefix frontend run build
docker compose config --quiet
```

The same simulation path powers the CLI and API. Decoders receive identical shots within each parameter cell. Root seed, per-cell sampler seed, package versions, platform, batch size and noise model are exported. For exact samples, use the same Stim environment and batching; seeds do not guarantee cross-platform identical samples. CPU timings vary with load.

All 38 scientific and API tests passed in the calibration-extension validation. Coverage includes noiseless QEC memories, exhaustive majority decoding, analytic cross-checks, signed Ramsey detuning, Lindblad decay limits, T1/T2 recovery, gate fidelity, shot budgets, flagged-fit rejection, reproducibility, persistent jobs and report exports. The frontend build and public-URL smoke checks passed. GitHub Actions is configured to run the tests, QEC and calibration benchmarks, the TypeScript build, container builds and the shared application smoke check; remote CI was not run in this session. See [the calibration validation record](docs/calibration-validation.md) for environment details and limits.

## Learn and inspect

- [Executed QEC fundamentals notebook](notebooks/01_qec_fundamentals.ipynb): circuits, detector samples, decoder comparisons and an analytic check. Open with Jupyter using the project environment; Jupyter is optional. `python scripts/create_notebook.py` executes and regenerates it.
- [Scientific model and limitations](docs/science.md): Pauli errors, stabilizers, decoder definitions, rates, uncertainty and timing methodology.
- [Architecture and API](docs/architecture.md): local queue, SQLite persistence, failure recovery, observability and endpoint reference.
- [Deltakit extension investigation](docs/deltakit.md): optional local tooling exploration and acceptance criteria. Deltakit is not integrated into the core benchmark or validated dependency lock.

```text
backend/qubitguard/    QEC engine, models, API, storage, CLI
  calibration/        QuTiP physics, fits, policies, reports and benchmark CLI
backend/tests/         scientific and API correctness tests
frontend/src/          calibration lab, QEC dashboard, Plotly charts and syndrome explorer
benchmarks/            reproducible configurations and actual results
notebooks/             executed learning notebook
scripts/               notebook generation
.github/workflows/     CI
```

## Scope and limitations

This is a single-user simulation and benchmarking project. It is not a real-time quantum control system, a production decoder service, or a hardware benchmark. Repetition protects bit flips only. Surface decoding uses graphlike decomposition without correlation-aware matching. The reported rate is per whole memory experiment, not per round. Timing percentiles describe **batch averages**, not single-shot tails. The API queue is bounded and in-memory; interrupted jobs are marked failed rather than resumed. There is no authentication or distributed worker coordination, so keep deployment local.

Primary tools: Python, [QuTiP](https://qutip.org/), [Qiskit](https://quantum.cloud.ibm.com/docs/en/api/qiskit), [Stim](https://github.com/quantumlib/Stim), [PyMatching](https://pymatching.readthedocs.io/en/stable/), SciPy, NumPy, scikit-learn, FastAPI, React, TypeScript, Tailwind CSS, Plotly, SQLite, pytest, GitHub Actions and Docker Compose. Deltakit remains a documented optional extension. MIT license; dependencies retain their own licenses.
