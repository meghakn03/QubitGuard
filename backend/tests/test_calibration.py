import json
import time
from dataclasses import replace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from qubitguard.api import create_app
from qubitguard.calibration.models import CalibrationConfig
from qubitguard.calibration.physics import DeviceState, Control, probabilities, measure, exact_gate_infidelity, scenario
from qubitguard.calibration.fitting import fit_experiment
from qubitguard.calibration.benchmark import run_calibration
from qubitguard.calibration.controller import DriftPolicy, Observation


@pytest.fixture
def config():
    return CalibrationConfig(seeds=[11],policies=['none','periodic','adaptive','gp'],steps=8,settings_per_experiment=17)


def test_lindblad_limiting_laws_and_echo_refocus(config):
    state=DeviceState(.03,1.1,60,45,.008)
    times=np.array([0.,3.,15.,40.])
    assert np.allclose(probabilities('t1',times,state,Control(),5),np.exp(-times/60),atol=1e-7)
    assert np.allclose(probabilities('echo',times,state,Control(),5),.5+.5*np.exp(-times/45),atol=1e-7)
    echo_other=probabilities('echo',times,replace(state,frequency_mhz=-.08,sigma_mhz=.02),Control(),5)
    assert np.allclose(echo_other,probabilities('echo',times,state,Control(),5),atol=1e-7)
    quiet=DeviceState(0,1,1e12,1e12,0)
    t=np.array([0.,.05,.1,.2])
    assert np.allclose(probabilities('rabi',t,quiet,Control(),5),np.sin(np.pi*5*t)**2,atol=1e-7)
    assert exact_gate_infidelity(quiet,Control(),5)<1e-8
    assert exact_gate_infidelity(replace(quiet,drive_gain=1.2),Control(),5)>.05


@pytest.mark.parametrize('detuning',[-.035,.025])
def test_ramsey_xy_recovers_frequency_sign(config,detuning):
    state=DeviceState(detuning,1.1,60,45,.008)
    records=measure('ramsey',np.linspace(0,32,41),state,Control(),config,123,0,shots=100000)
    fit=fit_experiment('ramsey',records,config,t2_echo_us=45)
    assert fit.valid,fit.warnings
    assert abs(fit.values[0]-detuning)<.0002
    assert abs(fit.values[1]-.008)<.0003
    assert fit.json()['parameters']['t2_star_us']['value']<45


@pytest.mark.parametrize('kind,tau,maximum',[('t1',60,180),('echo',45,112.5)])
def test_decay_parameter_recovery(config,kind,tau,maximum):
    state=DeviceState(.025,1.1,60,45,.008)
    records=measure(kind,np.linspace(0,maximum,41),state,Control(),config,123,0,shots=100000)
    fit=fit_experiment(kind,records,config)
    assert fit.valid,fit.warnings
    assert abs(fit.values[0]-tau)/tau<.025


def test_policy_only_responds_to_measured_estimates(config):
    policy=DriftPolicy('adaptive',config)
    assert not policy.decide(1,Control(),Observation(0,.0001,1,.001))[0]
    trigger,reason,_=policy.decide(2,Control(),Observation(.05,.0001,1.15,.001))
    assert trigger and reason=='Credible parameter drift'


def test_repeatability_budgets_and_independent_evaluation(config):
    a=run_calibration(config);b=run_calibration(config)
    assert a['provenance']['data_sha256']==b['provenance']['data_sha256']
    json.dumps(a,allow_nan=False)
    for replicate in a['replicates']:
        metric=replicate['metrics']
        assert metric['calibration_shots']<=config.shot_budget
        charged=sum(e['shots'] for e in replicate['events'])+sum(sum(o['shots'] for o in row['monitor']) for row in replicate['timeline'])
        assert charged==metric['calibration_shots']
        assert metric['evaluation_shots']==config.steps*4*config.evaluation_shots
        assert metric['evaluation_shots']==sum(row['evaluation']['shots'] for row in replicate['timeline'])
        if replicate['policy']=='none':
            assert metric['calibration_shots']==0
        assert a['summary'][0]['metrics']['mean_gate_infidelity']['confidence_interval'] is None
    by_policy={r['policy']:r for r in a['replicates']}
    assert by_policy['periodic']['metrics']['mean_gate_infidelity']<by_policy['none']['metrics']['mean_gate_infidelity']
    reverse=run_calibration(config.model_copy(update={'policies':list(reversed(config.policies))}))
    assert {r['policy']:r for r in reverse['replicates']}==by_policy


def test_budget_exhaustion_is_visible(config):
    cfg=config.model_copy(update={'policies':['periodic'],'periodic_interval':1,'shot_budget':10000})
    result=run_calibration(cfg)['replicates'][0]
    assert result['metrics']['calibration_shots']<=10000
    assert any(r['action']=='budget_exhausted' for r in result['timeline'])


@pytest.mark.parametrize('kwargs',[{'t1_us':20,'t2_echo_us':60},{'seeds':[1,1]},{'seeds':[-1]},{'readout_error':float('nan')},{'policies':['gp','gp']},{'settings_per_experiment':10},{'shot_budget':10000,'shots_per_setting':512},{'unexpected':1}])
def test_config_validation(kwargs):
    with pytest.raises(ValueError):CalibrationConfig(**kwargs)


def test_api_persistence_exports_and_qec_isolation(tmp_path):
    path=str(tmp_path/'lab.sqlite')
    with TestClient(create_app(path)) as client:
        payload={'seeds':[11],'steps':8,'policies':['none','periodic'],'settings_per_experiment':17,'name':'<script>alert(1)</script>'}
        response=client.post('/api/calibration/runs',json=payload)
        assert response.status_code==202
        key=response.json()['id']
        for _ in range(500):
            item=client.get('/api/calibration/runs/'+key).json()
            if item['status'] in ('completed','failed'):break
            time.sleep(.01)
        assert item['status']=='completed',item
        assert item['progress']==100
        assert client.get('/api/experiments').json()==[]
        assert len(client.get('/api/calibration/runs').json())==1
        exported=client.get(f'/api/calibration/runs/{key}/export').json()
        assert exported['provenance']['data_sha256']==item['result']['provenance']['data_sha256']
        assert 'heldout_validation_error' in client.get(f'/api/calibration/runs/{key}/export?format=csv').text
        report=client.get(f'/api/calibration/runs/{key}/export?format=html')
        assert report.status_code==200
        assert '&lt;script&gt;alert(1)&lt;/script&gt;' in report.text
        assert '<script>alert(1)</script>' not in report.text
        assert 'cdn.plot.ly' not in report.text.split('<script>')[0]
        assert client.get('/api/calibration/runs/missing').status_code==404
        assert client.post('/api/calibration/runs',json={'t1_us':20,'t2_echo_us':60}).status_code==422
    with TestClient(create_app(path)) as client:
        assert client.get('/api/calibration/runs/'+key).json()['status']=='completed'


def test_flagged_fit_never_updates_control(config,monkeypatch):
    import qubitguard.calibration.benchmark as benchmark
    original=benchmark.fit_experiment
    def flagged(*args,**kwargs):
        fitted=original(*args,**kwargs)
        fitted.valid=False;fitted.warnings=['Deliberately unidentifiable test fit']
        return fitted
    monkeypatch.setattr(benchmark,'fit_experiment',flagged)
    result=run_calibration(config.model_copy(update={'policies':['periodic']}))['replicates'][0]
    assert result['metrics']['accepted_updates']==0
    assert all(row['control']=={'frequency_mhz':0.,'amplitude':1.} for row in result['timeline'])
    assert result['metrics']['fit_diagnostics']['flagged_fits']==8
    assert all(row['total']==2 for row in result['metrics']['fit_diagnostics']['coverage'].values())
