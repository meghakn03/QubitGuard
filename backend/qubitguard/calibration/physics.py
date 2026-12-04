"""Physical instrument and independent evaluator. Frequencies MHz; times µs.

Controllers never receive DeviceState or exact probabilities. |0> is the
physical ground state; use |0><1| (not QuTiP sigmam) for relaxation.
"""
from dataclasses import dataclass, asdict
from functools import lru_cache
import hashlib

import numpy as np
import qutip as qt
from qiskit import QuantumCircuit
from qiskit.quantum_info import DensityMatrix, Operator, SuperOp, average_gate_fidelity

I, X, Y, Z = qt.qeye(2), qt.sigmax(), qt.sigmay(), qt.sigmaz()
P1 = qt.basis(2, 1).proj()
GROUND = qt.basis(2, 0).proj()
PLUS = (qt.basis(2, 0) + qt.basis(2, 1)).unit().proj()
LOWER = qt.basis(2, 0) * qt.basis(2, 1).dag()


@dataclass(frozen=True)
class DeviceState:
    frequency_mhz: float
    drive_gain: float
    t1_us: float
    t2_echo_us: float
    sigma_mhz: float

    def as_dict(self):
        return asdict(self)

    @property
    def t2_star_us(self):
        a = .5*(2*np.pi*self.sigma_mhz)**2
        b = 1/self.t2_echo_us
        return float(2 / (b + np.sqrt(b*b+4*a)))


@dataclass(frozen=True)
class Control:
    frequency_mhz: float = 0.0
    amplitude: float = 1.0

    def as_dict(self):
        return asdict(self)


def seed_for(seed, *parts):
    digest = hashlib.sha256(':'.join(map(str, (seed, *parts))).encode()).digest()
    return int.from_bytes(digest[:8], 'little')


def sample_count(p, shots, seed):
    # Common uniforms allow matched observation streams at shared settings.
    return int(np.count_nonzero(np.random.default_rng(seed).random(shots) < p))


def scenario(config, seed):
    rng = np.random.default_rng(seed_for(seed, 'drift-v1'))
    walk = np.cumsum(rng.normal(0, .0008, config.steps))
    states = []
    for step in range(config.steps):
        smooth = config.scenario in ('smooth', 'mixed')
        jump = config.scenario in ('jump', 'mixed') and step >= config.steps//2
        f = .025 + (0.012*np.sin(step/3) + walk[step] if smooth else 0) + (.035 if jump else 0)
        gain = 1.10 + (.035*np.sin(step/4) if smooth else 0) - (.07 if jump else 0)
        t1 = config.t1_us*(1 + (.04*np.sin(step/5) if smooth else 0))
        # Parameterise T2 via pure dephasing so complete positivity is preserved.
        pure_rate = max(0, 1/config.t2_echo_us - 1/(2*config.t1_us))
        t2 = 1/(1/(2*t1)+pure_rate)
        states.append(DeviceState(float(f), float(gain), float(t1), float(t2), config.inhomogeneous_sigma_mhz))
    events = [config.steps//2] if config.scenario in ('jump', 'mixed') else []
    return states, events


def collapse_operators(state):
    pure_rate = max(0, 1/state.t2_echo_us - 1/(2*state.t1_us))
    return [np.sqrt(1/state.t1_us)*LOWER, np.sqrt(pure_rate/2)*Z]


def hamiltonian(state, control, nominal, amplitude=None, angle_phase=0.0):
    drive = 0 if amplitude is None else nominal*state.drive_gain*amplitude
    return -np.pi*(state.frequency_mhz-control.frequency_mhz)*Z + np.pi*drive*(np.cos(angle_phase)*X + np.sin(angle_phase)*Y)


@lru_cache(maxsize=4096)
def _propagators(state, control, nominal, amplitude, phase, times):
    grid = np.unique([0., *times])
    L = qt.liouvillian(hamiltonian(state, control, nominal, amplitude, phase), collapse_operators(state))
    if len(grid) == 1:
        ops = [qt.spre(I)]
    else:
        ops = qt.propagator(L, grid, options={'atol': 1e-10, 'rtol': 1e-8, 'nsteps': 10000})
    return {float(t): op for t, op in zip(grid, ops)}


def evolve(op, rho):
    return qt.vector_to_operator(op * qt.operator_to_vector(rho))


def probabilities(kind, times, state, control, nominal, readout_error=0):
    times = tuple(float(t) for t in times)
    if kind == 'rabi':
        # Reference-amplitude sweep estimates device gain; calibration amplitude
        # is applied only in validation and subsequent control pulses.
        ops = _propagators(state, control, nominal, 1., 0., times)
        p = [qt.expect(P1, evolve(ops[t], GROUND)) for t in times]
    elif kind == 't1':
        ops = _propagators(state, control, nominal, None, 0., times)
        p = [qt.expect(P1, evolve(ops[t], P1)) for t in times]
    elif kind == 'ramsey':
        ops = _propagators(state, control, nominal, None, 0., times)
        p = []
        for t in times:
            rho = evolve(ops[t], PLUS)
            gaussian = np.exp(-.5*(2*np.pi*state.sigma_mhz*t)**2)
            # Ideal analysis quadratures: (I+X)/2 and (I-Y)/2.
            p.append([.5+.5*qt.expect(X, rho)*gaussian, .5-.5*qt.expect(Y, rho)*gaussian])
    elif kind == 'echo':
        halves = tuple(t/2 for t in times)
        ops = _propagators(state, control, nominal, None, 0., halves)
        p = []
        for t in halves:
            rho = evolve(ops[t], PLUS)
            rho = X*rho*X  # Ideal refocusing pulse; static detuning cancels.
            rho = evolve(ops[t], rho)
            p.append(.5+.5*qt.expect(X, rho))
    else:
        raise ValueError(f'Unknown experiment {kind}')
    return np.clip(readout_error+(1-2*readout_error)*np.asarray(p, dtype=float), 0, 1)


def measure(kind, times, state, control, config, seed, step, stream='fit', shots=None):
    shots = shots or config.shots_per_setting
    p = probabilities(kind, times, state, control, config.nominal_rabi_mhz, config.readout_error)
    records = []
    for i, t in enumerate(times):
        values = p[i] if kind == 'ramsey' else [p[i]]
        for channel, probability in enumerate(values):
            records.append({'time_us': float(t), 'channel': 'y' if channel else 'x',
                'count': sample_count(probability, shots, seed_for(seed, stream, step, kind, round(float(t), 9), channel)),
                'shots': shots})
    return records


@lru_cache(maxsize=4096)
def pulse_channel(state, control, nominal, angle):
    phase = 0 if angle >= 0 else np.pi
    t = abs(angle)/(2*np.pi*nominal)
    return _propagators(state, control, nominal, control.amplitude, float(phase), (float(t),))[float(t)]


def validation_circuits():
    circuits = []
    for n in (1, 2, 5):
        qc = QuantumCircuit(1, name=f'X repeated {n}')
        for _ in range(n):
            qc.rx(np.pi, 0)
        circuits.append(qc)
    qc = QuantumCircuit(1, name='Ramsey return, 2 us')
    qc.rx(np.pi/2, 0); qc.delay(2, 0, unit='us'); qc.rx(-np.pi/2, 0)
    circuits.append(qc)
    return circuits


def validation_probabilities(state, control, config):
    records = []
    for qc in validation_circuits():
        actual = DensityMatrix.from_label('0')
        ideal = QuantumCircuit(1)
        for instruction in qc.data:
            op = instruction.operation
            if op.name == 'rx':
                angle = float(op.params[0])
                actual = actual.evolve(SuperOp(pulse_channel(state, control, config.nominal_rabi_mhz, angle).full()))
                ideal.rx(angle, 0)
            else:
                duration = 2.
                channel = _propagators(state, control, config.nominal_rabi_mhz, None, 0., (duration,))[duration]
                actual = actual.evolve(SuperOp(channel.full()))
        target = int(round(float(DensityMatrix.from_label('0').evolve(ideal).probabilities()[1])))
        p1 = float(actual.probabilities()[1])
        p1 = config.readout_error+(1-2*config.readout_error)*p1
        records.append((qc.name, target, float(np.clip(p1,0,1))))
    return records


def validate_control(state, control, config, seed, step, stream, shots):
    records = []
    for name, target, p1 in validation_probabilities(state, control, config):
        p_error = p1 if target == 0 else 1-p1
        failures = sample_count(p_error, shots, seed_for(seed, stream, step, name))
        records.append({'circuit': name, 'target': target, 'failures': failures, 'shots': shots})
    failures = sum(r['failures'] for r in records)
    total = shots*len(records)
    return {'failures': failures, 'shots': total, 'error_rate': failures/total, 'circuits': records}


def exact_gate_infidelity(state, control, nominal):
    target = QuantumCircuit(1); target.x(0)
    channel = SuperOp(pulse_channel(state, control, nominal, np.pi).full())
    return float(np.clip(1-average_gate_fidelity(channel, Operator(target)),0,1))
