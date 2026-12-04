"""Policies and control optimisation. Simulator truth is deliberately absent."""
from dataclasses import dataclass
import numpy as np
from scipy.linalg import expm
from scipy.optimize import minimize
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern
from .physics import Control


@dataclass(frozen=True)
class Observation:
    frequency_mhz: float
    frequency_std: float
    drive_gain: float
    gain_std: float


def monitor_observation(records, control, config):
    e=config.readout_error;scale=1-2*e
    values={(r['kind'],r['channel']):r for r in records}
    def estimate(row):
        p=(row['count']+.5)/(row['shots']+1)
        return (p-e)/scale,np.sqrt(p*(1-p)/row['shots'])/scale
    px,sx=estimate(values['ramsey','x']);py,sy=estimate(values['ramsey','y'])
    x,y=2*px-1,2*py-1
    t=values['ramsey','x']['time_us']
    f=control.frequency_mhz+np.arctan2(y,x)/(2*np.pi*t)
    radius=max(x*x+y*y,.01)
    fs=np.sqrt((y*2*sx)**2+(x*2*sy)**2)/radius/(2*np.pi*t)
    p,ps=estimate(values['rabi','x']);p=float(np.clip(p,.02,.98))
    tr=values['rabi','x']['time_us']
    gain=np.arccos(1-2*p)/(2*np.pi*config.nominal_rabi_mhz*tr)
    gs=ps/(np.sqrt(p*(1-p))*2*np.pi*config.nominal_rabi_mhz*tr)
    return Observation(float(f),float(fs),float(gain),float(gs))


class DriftPolicy:
    def __init__(self, name, config):
        self.name=name;self.config=config;self.history=[]

    def decide(self, step, control, observation=None):
        if self.name=='none': return False,'No recalibration baseline',None
        if self.name=='periodic': return step%self.config.periodic_interval==0,'Fixed periodic schedule',None
        if observation is None: return step==0,'Initial characterization',None
        self.history.append((step,observation))
        estimates=np.array([observation.frequency_mhz,observation.drive_gain])
        std=np.array([observation.frequency_std,observation.gain_std])
        if self.name=='gp' and len(self.history)>=3:
            window=self.history[-12:]
            train=np.array([[s] for s,_ in window])
            scales=[.04,.15]
            for j in range(2):
                y=np.array([o.frequency_mhz if j==0 else o.drive_gain for _,o in window])
                errors=np.array([o.frequency_std if j==0 else o.gain_std for _,o in window])
                centre=0 if j==0 else 1
                gp=GaussianProcessRegressor(kernel=ConstantKernel(1.,constant_value_bounds='fixed')*Matern(3.,length_scale_bounds='fixed',nu=1.5),
                    alpha=(errors/scales[j])**2+1e-8,optimizer=None,normalize_y=False)
                gp.fit(train,(y-centre)/scales[j])
                mean,sigma=gp.predict([[step]],return_std=True)
                estimates[j]=mean[0]*scales[j]+centre;std[j]=sigma[0]*scales[j]
        residual=np.array([estimates[0]-control.frequency_mhz, estimates[1]*control.amplitude-1])
        uncertainty=std*np.array([1,control.amplitude])
        tolerance=np.array([self.config.frequency_tolerance_mhz,self.config.amplitude_tolerance])
        # Trigger on credible evidence of drift, with forced diagnostic refresh
        # when the estimate remains too uncertain for twice the periodic interval.
        trigger=bool(np.any(np.abs(residual)-1.96*uncertainty>tolerance))
        uncertain=bool(np.any(1.96*uncertainty>2*tolerance))
        safety=uncertain and step%min(2*self.config.periodic_interval,12)==0
        estimate={'frequency_mhz':float(estimates[0]),'frequency_std':float(std[0]),
            'drive_gain':float(estimates[1]),'gain_std':float(std[1])}
        reason='Credible parameter drift' if trigger else 'Uncertainty safety refresh' if safety else 'Monitoring within uncertainty limits'
        return step==0 or trigger or safety,reason,estimate


def optimise_control(fits, control, config):
    ramsey=fits['ramsey'];rabi=fits['rabi']
    delta=float(ramsey.values[0]);freq=control.frequency_mhz+delta
    effective=float(rabi.values[0])
    gain=np.sqrt(max(1e-12,effective**2-delta**2))/config.nominal_rabi_mhz
    X=np.array([[0,1],[1,0]],complex);Z=np.diag([1.,-1.])
    duration=1/(2*config.nominal_rabi_mhz)
    def loss(x):
        amplitude,frequency=x
        H=-np.pi*(freq-frequency)*Z+np.pi*config.nominal_rabi_mhz*gain*amplitude*X
        U=expm(-1j*H*duration)
        return float(1-(abs(np.trace(X@U))**2+2)/6)
    result=minimize(loss,[float(np.clip(1/gain,.5,1.8)),float(np.clip(freq,-.2,.2))],method='L-BFGS-B',bounds=[(.5,1.8),(-.2,.2)])
    candidate=Control(frequency_mhz=float(result.x[1]),amplitude=float(result.x[0]))
    return candidate,{'success':bool(result.success),'estimated_drive_gain':float(gain),
        'predicted_coherent_infidelity':float(result.fun),'objective':'Estimated coherent X-pi gate infidelity; no simulator truth used'}
