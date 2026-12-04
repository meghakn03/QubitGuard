"""Reproducible calibration orchestration with matched drift and shot budgets."""
import hashlib
import importlib.metadata
import json
import platform
import time
from dataclasses import asdict

import numpy as np
from scipy.stats import t as student_t
from .models import CalibrationConfig
from .physics import Control, scenario, measure, validate_control, exact_gate_infidelity
from .fitting import fit_experiment, information_design
from .controller import DriftPolicy, monitor_observation, optimise_control

ENGINE_VERSION='calibration-1'
POLICY_NAMES={'none':'No recalibration','periodic':'Periodic','adaptive':'Uncertainty-triggered','gp':'Gaussian process'}


def mean_interval(values):
    a=np.asarray(values,dtype=float)
    mean=float(np.mean(a))
    if len(a)<2: return {'mean':mean,'confidence_interval':None,'n':len(a)}
    half=float(student_t.ppf(.975,len(a)-1)*np.std(a,ddof=1)/np.sqrt(len(a)))
    return {'mean':mean,'confidence_interval':[mean-half,mean+half],'n':len(a)}


def _characterize(config, control, acquire, adaptive):
    fits={};experiments={}
    for kind in ('t1','echo','ramsey','rabi'):
        maximum={'t1':3*config.t1_us,'echo':2.5*config.t2_echo_us,'ramsey':32.,'rabi':3/config.nominal_rabi_mhz}[kind]
        candidates=np.linspace(0,maximum,41)
        count=config.settings_per_experiment
        initial_count=13 if adaptive else count
        indices=np.linspace(0,40,initial_count).round().astype(int).tolist()
        records=acquire(kind,candidates[indices])
        kwargs={'t1_us':float(fits['t1'].values[0]) if 't1' in fits else None,
            't2_echo_us':float(fits['echo'].values[0]) if 'echo' in fits else None}
        fit=fit_experiment(kind,records,config,**kwargs)
        if adaptive:
            remaining=[i for i in range(41) if i not in indices]
            if fit.valid:
                added=information_design(fit,candidates,remaining,count-len(indices),config.shots_per_setting)
            else:
                added=[i for i in np.linspace(0,40,count).round().astype(int) if i not in indices][:count-len(indices)]
            if len(added)<count-len(indices):
                added += [i for i in remaining if i not in added][:count-len(indices)-len(added)]
            records += acquire(kind,candidates[added])
            indices += added
            fit=fit_experiment(kind,records,config,**kwargs)
        records.sort(key=lambda r:(r['time_us'],r['channel']))
        curve_t=np.linspace(0,maximum,151)
        curve=[]
        for channel in (['x','y'] if kind=='ramsey' else ['x']):
            curve.append({'channel':channel,'times_us':curve_t.tolist(),
                'probabilities':fit.predict(curve_t,np.repeat(channel,len(curve_t))).tolist()})
        fits[kind]=fit
        experiments[kind]={'observations':records,'fit':fit.json(),'fitted_curves':curve,
            'design':'Pilot + local D-optimal settings' if adaptive else 'Uniform settings',
            'pilot_settings':initial_count,'selected_settings':sorted(float(candidates[i]) for i in indices)}
    return fits,experiments


def interval_coverage(fits, state, previous, config):
    """Offline scoring only: descriptive coverage at policy-selected events."""
    detuning=state.frequency_mhz-previous.frequency_mhz
    targets={'t1':('t1_us',state.t1_us),'echo':('t2_echo_us',state.t2_echo_us),
        'ramsey':('detuning_mhz',detuning),
        'rabi':('rabi_mhz',float(np.hypot(config.nominal_rabi_mhz*state.drive_gain,detuning)))}
    rows=[]
    for kind,(parameter,truth) in targets.items():
        fitted=fits[kind].json()['parameters'][parameter]
        lo,hi=fitted['confidence_interval']
        rows.append({'parameter':f'{kind}.{parameter}','truth':float(truth),
            'covered':bool(lo<=truth<=hi),'fit_valid':fits[kind].valid})
    fitted=fits['ramsey'].json()['parameters']['sigma_mhz']
    lo,hi=fitted['confidence_interval']
    rows.append({'parameter':'ramsey.sigma_mhz','truth':state.sigma_mhz,
        'covered':bool(lo<=state.sigma_mhz<=hi),'fit_valid':fits['ramsey'].valid})
    return rows


def fit_diagnostics(events):
    coverage={}
    for event in events:
        for row in event['fit_coverage']:
            key=row['parameter']
            if key not in coverage: coverage[key]={'covered':0,'total':0,'valid_fits':0}
            coverage[key]['covered']+=int(row['covered'])
            coverage[key]['total']+=1
            coverage[key]['valid_fits']+=int(row['fit_valid'])
    return {'total_fits':4*len(events),
        'flagged_fits':sum(not data['fit']['valid'] for e in events for data in e['experiments'].values()),
        'coverage':coverage,
        'interpretation':'Descriptive coverage at adaptively selected calibration events, including flagged fits; repeated fits are correlated. This is not a certification of nominal 95% coverage.'}


def run_calibration(config: CalibrationConfig, progress=None):
    started=time.perf_counter();replicates=[]
    work=len(config.seeds)*len(config.policies)*config.steps;done=0
    calibration_cost=5*config.settings_per_experiment*config.shots_per_setting+8*config.validation_shots
    for seed in config.seeds:
        states,drift_events=scenario(config,seed)
        for name in config.policies:
            control=Control();policy=DriftPolicy(name,config)
            used=0;timeline=[];events=[];last_estimate=None
            for step,state in enumerate(states):
                action='idle';reason='No recalibration baseline';monitor=[];observation=None
                if name in ('adaptive','gp') and used+3*config.monitor_shots<=config.shot_budget:
                    for kind,times in [('rabi',[1/(4*config.nominal_rabi_mhz)]),('ramsey',[2.])]:
                        rows=measure(kind,times,state,control,config,seed,step,'monitor',config.monitor_shots)
                        monitor += [{**row,'kind':kind} for row in rows]
                    used+=3*config.monitor_shots
                    observation=monitor_observation(monitor,control,config)
                trigger,reason,estimate=policy.decide(step,control,observation)
                if estimate is not None: last_estimate=estimate
                event=None
                if trigger:
                    if used+calibration_cost>config.shot_budget:
                        action='budget_exhausted';reason='Insufficient remaining shots for a complete calibration and verification'
                    else:
                        previous=control
                        def acquire(kind,times):
                            return measure(kind,times,state,previous,config,seed,step)
                        fits,experiments=_characterize(config,previous,acquire,name in ('adaptive','gp'))
                        used+=5*config.settings_per_experiment*config.shots_per_setting
                        candidate,optimisation=optimise_control(fits,previous,config)
                        before=validate_control(state,previous,config,seed,step,'verify-before',config.validation_shots)
                        after=validate_control(state,candidate,config,seed,step,'verify-after',config.validation_shots)
                        used+=before['shots']+after['shots']
                        se=np.sqrt(before['error_rate']*(1-before['error_rate'])/before['shots'] + after['error_rate']*(1-after['error_rate'])/after['shots'])
                        healthy=all(fit.valid for fit in fits.values()) and optimisation['success']
                        accepted=bool(healthy and after['error_rate']<=before['error_rate']+1.96*se)
                        if accepted: control=candidate
                        action='accepted' if accepted else 'rejected'
                        event={'step':step,'trigger':reason,'accepted':accepted,'control_before':previous.as_dict(),
                            'candidate_control':candidate.as_dict(),'control_after':control.as_dict(),
                            'rejection_reason':None if accepted else 'Fit quality failed' if not healthy else 'Fresh validation significantly worsened',
                            'optimisation':optimisation,'verification_before':before,'verification_after':after,
                            'shots':calibration_cost,'experiments':experiments}
                        event['fit_coverage']=interval_coverage(fits,state,previous,config)
                        events.append(event)
                        # A rejected fit cannot replace the controller's parameter estimate.
                        if accepted:
                            ramsey=fits['ramsey'];rabi=fits['rabi']
                            last_estimate={'frequency_mhz':float(previous.frequency_mhz+ramsey.values[0]),
                                'frequency_std':float(np.sqrt(ramsey.covariance[0,0])),
                                'drive_gain':optimisation['estimated_drive_gain'],
                                'gain_std':float(np.sqrt(rabi.covariance[0,0])/config.nominal_rabi_mhz)}
                # Independent scoring. This branch alone reads hidden truth for metrics.
                evaluation=validate_control(state,control,config,seed,step,'evaluation',config.evaluation_shots)
                f_error=control.frequency_mhz-state.frequency_mhz
                a_error=control.amplitude*state.drive_gain-1
                timeline.append({'step':step,'control':control.as_dict(),'estimate':last_estimate,
                    'action':action,'reason':reason,'calibration_shots_used':used,
                    'monitor':monitor,'evaluation':evaluation,
                    'truth':{**state.as_dict(),'t2_star_us':state.t2_star_us},
                    'frequency_error_mhz':float(f_error),'amplitude_error':float(a_error),
                    'within_target':bool(abs(f_error)<=config.frequency_tolerance_mhz and abs(a_error)<=config.amplitude_tolerance),
                    'gate_infidelity':exact_gate_infidelity(state,control,config.nominal_rabi_mhz)})
                done+=1
                if progress: progress(done,work)
            targets=[r for r in timeline if r['within_target']]
            recovery=[]
            for event_step in drift_events:
                hit=next((i for i in range(event_step,len(timeline)-1) if timeline[i]['within_target'] and timeline[i+1]['within_target']),None)
                recovery.append({'event_step':event_step,'recovery_cycles':None if hit is None else hit-event_step,
                    'censored':hit is None,'observation_window_cycles':len(timeline)-event_step})
            metrics={'calibration_shots':used,'evaluation_shots':config.steps*4*config.evaluation_shots,
                'frequency_rmse_mhz':float(np.sqrt(np.mean([r['frequency_error_mhz']**2 for r in timeline]))),
                'amplitude_rmse':float(np.sqrt(np.mean([r['amplitude_error']**2 for r in timeline]))),
                'mean_gate_infidelity':float(np.mean([r['gate_infidelity'] for r in timeline])),
                'mean_validation_error':float(np.mean([r['evaluation']['error_rate'] for r in timeline])),
                'target_fraction':len(targets)/config.steps,
                'shots_to_first_target':targets[0]['calibration_shots_used'] if targets else None,
                'accepted_updates':sum(e['accepted'] for e in events),'rejected_updates':sum(not e['accepted'] for e in events),
                'recovery':recovery,'fit_diagnostics':fit_diagnostics(events)}
            replicates.append({'seed':seed,'policy':name,'drift_events':drift_events,'metrics':metrics,'timeline':timeline,'events':events})
    metric_names=['calibration_shots','mean_gate_infidelity','mean_validation_error','frequency_rmse_mhz','amplitude_rmse','target_fraction']
    summary=[{'policy':p,'label':POLICY_NAMES[p],'metrics':{key:mean_interval([r['metrics'][key] for r in replicates if r['policy']==p]) for key in metric_names}} for p in config.policies]
    for row in summary:
        row['fit_diagnostics']=fit_diagnostics([e for r in replicates if r['policy']==row['policy'] for e in r['events']])
    paired=[]
    if 'periodic' in config.policies:
        reference={r['seed']:r for r in replicates if r['policy']=='periodic'}
        for p in config.policies:
            if p=='periodic': continue
            comparisons=[r for r in replicates if r['policy']==p]
            paired.append({'policy':p,'reference':'periodic','differences':{key:mean_interval([r['metrics'][key]-reference[r['seed']]['metrics'][key] for r in comparisons]) for key in metric_names},
                'direction':'Negative differences mean fewer shots/errors; positive target_fraction differences mean better tracking'})
    payload={'config':config.model_dump(),'replicates':replicates,'summary':summary,'paired_comparisons':paired}
    signature=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    return {**payload,'provenance':{'engine_version':ENGINE_VERSION,'data_sha256':signature,
        'elapsed_seconds':time.perf_counter()-started,'python':platform.python_version(),'platform':platform.platform(),
        'versions':{p:importlib.metadata.version(p) for p in ['numpy','scipy','qutip','qiskit','scikit-learn']},
        'physics':'Rotating-frame single-qubit Lindblad dynamics; ideal preparation/analysis/echo pulses; symmetric readout flips; exact Gaussian ensemble envelope for Ramsey only',
        'budget':'Per policy per seed: fitting + monitoring + before/after update verification; independent evaluation shots reported separately',
        'intervals':'Summary and paired differences: 95% Student-t across seeds, unclipped; single-seed intervals unavailable. Fits: approximate conditional local covariance.',
        'truth_access':'Controller consumes shot counts and estimates only. Hidden truth is available only to the physical instrument and offline evaluator.',
        'gate_metric':'Exact simulated average X-pi gate infidelity via QuTiP channel and Qiskit SuperOp; not randomized benchmarking or hardware latency',
        'limitations':['Quasi-static inhomogeneous broadening is applied to Ramsey characterization, not pulse-channel validation.',
            'Adaptive methods may spend more shots or perform worse; no strategy is guaranteed to win.',
            'Verification rejects a statistically clear regression, not every possible degradation.',
            'Fit intervals condition on nuisance estimates and do not establish joint or empirical coverage.']}}
