"""Shot-noise weighted fits. No simulator state is accepted by this module."""
from dataclasses import dataclass
import numpy as np
from scipy.optimize import least_squares


@dataclass
class Fit:
    kind: str
    names: list[str]
    values: np.ndarray
    covariance: np.ndarray
    reduced_chi_square: float
    valid: bool
    warnings: list[str]
    context: dict

    def predict(self, times, channels=None):
        return model(self.kind, np.asarray(times), channels, self.values, self.context)

    def json(self):
        params = {}
        for i, name in enumerate(self.names):
            std = float(np.sqrt(max(0,self.covariance[i,i])))
            params[name] = {'value': float(self.values[i]), 'std': std,
                'confidence_interval': [float(self.values[i]-1.96*std),float(self.values[i]+1.96*std)]}
        if self.kind == 'ramsey':
            sigma = float(self.values[1]); t2 = self.context['t2_echo_us']
            a = .5*(2*np.pi*sigma)**2; b = 1/t2
            params['t2_star_us'] = {'value': float(2/(b+np.sqrt(b*b+4*a))), 'std': None, 'confidence_interval': None}
        return {'kind':self.kind,'parameters':params,'valid':self.valid,
            'reduced_chi_square':self.reduced_chi_square,'warnings':self.warnings,
            'uncertainty_method':'Approximate 95% local covariance intervals, conditional on fitted nuisance context',
            'context':self.context}


def model(kind,times,channels,values,context):
    if kind in ('t1','echo'):
        tau, amplitude, offset = values
        return offset+amplitude*np.exp(-times/tau)
    if kind == 'rabi':
        f, amplitude, offset, phase = values
        gamma=.5*(1/context['t1_us']+1/context['t2_echo_us'])
        return offset-amplitude*np.exp(-gamma*times)*np.cos(2*np.pi*f*times+phase)
    f,sigma,contrast,phase,offset=values
    angle=2*np.pi*f*times+phase
    oscillation=np.where(np.asarray(channels)=='y',np.sin(angle),np.cos(angle))
    envelope=np.exp(-times/context['t2_echo_us']-.5*(2*np.pi*sigma*times)**2)
    return offset+contrast*envelope*oscillation


def fit_experiment(kind, records, config, t1_us=None, t2_echo_us=None):
    t=np.array([r['time_us'] for r in records])
    channels=np.array([r['channel'] for r in records])
    k=np.array([r['count'] for r in records]); n=np.array([r['shots'] for r in records])
    y=k/n
    posterior=(k+.5)/(n+1)
    error=np.sqrt(posterior*(1-posterior)/n)
    e=config.readout_error
    context={'t1_us':float(t1_us or config.t1_us),'t2_echo_us':float(t2_echo_us or config.t2_echo_us)}
    if kind == 't1':
        names=['t1_us','contrast','offset'];x0=[config.t1_us,1-2*e,e]
        bounds=([2,.3,0],[500,1.2,.2])
    elif kind == 'echo':
        names=['t2_echo_us','contrast','offset'];x0=[config.t2_echo_us,.5*(1-2*e),.5]
        bounds=([2,.15,.25],[500,.7,.75])
    elif kind == 'rabi':
        names=['rabi_mhz','contrast','offset','phase_rad']
        grid=np.linspace(.6*config.nominal_rabi_mhz,1.5*config.nominal_rabi_mhz,361)
        losses=[]
        for f in grid:
            design=np.column_stack((np.cos(2*np.pi*f*t),np.ones(len(t))))/error[:,None]
            beta=np.linalg.lstsq(design,y/error,rcond=None)[0]
            losses.append(np.sum((design@beta-y/error)**2))
        f=grid[np.argmin(losses)]
        x0=[f,.5*(1-2*e),.5,0]
        bounds=([.6*config.nominal_rabi_mhz,.15,.2,-.4],[1.5*config.nominal_rabi_mhz,.7,.8,.4])
    else:
        names=['detuning_mhz','sigma_mhz','contrast','phase_rad','offset']
        # Both quadratures identify the sign. A scalar cosine cannot do this.
        unique=sorted(set(t))
        complex_y=np.array([(y[(t==v)&(channels=='x')][0]-.5)+1j*(y[(t==v)&(channels=='y')][0]-.5) for v in unique])
        grid=np.linspace(-.16,.16,321)
        scores=np.abs(np.exp(-2j*np.pi*grid[:,None]*np.array(unique))@complex_y)
        f=grid[np.argmax(scores)]
        x0=[f,.008,.5*(1-2*e),0,.5]
        bounds=([-.2,0,.15,-np.pi,.25],[.2,.04,.7,np.pi,.75])
    def residual(values):
        return (model(kind,t,channels,values,context)-y)/error
    opt=least_squares(residual,x0,bounds=bounds,x_scale='jac',max_nfev=1200,ftol=1e-9,xtol=1e-9,gtol=1e-9)
    dof=max(1,len(y)-len(x0));chi=float(np.sum(opt.fun**2)/dof)
    fisher=opt.jac.T@opt.jac
    covariance=np.linalg.pinv(fisher,rcond=1e-12)*max(1.,chi)
    warnings=[]
    if not opt.success: warnings.append('Optimizer did not converge')
    if chi>4: warnings.append('Poor fit: reduced chi-square exceeds 4')
    if np.linalg.matrix_rank(opt.jac)<len(x0) or np.linalg.cond(fisher)>1e14:
        warnings.append('Parameters are poorly identified')
    lo,hi=np.asarray(bounds[0]),np.asarray(bounds[1])
    if np.any(np.minimum(opt.x-lo,hi-opt.x)<1e-5*(hi-lo)):
        warnings.append('A parameter reached its fit bound')
    return Fit(kind,names,opt.x,covariance,chi,bool(opt.success and not warnings),warnings,context)


def information_design(fit, candidates, remaining, count, shots=64):
    """Greedy local D-optimal additions, conditional on the pilot fit.

    Derivatives use only estimated parameters. Each selected delay is unique;
    all Ramsey candidates represent an X/Y pair with twice the shot cost.
    """
    values=fit.values
    information=np.linalg.pinv(fit.covariance,rcond=1e-10)
    chosen=[]
    channels=['x','y'] if fit.kind=='ramsey' else ['x']
    for _ in range(count):
        best=None
        for index in remaining:
            if index in chosen: continue
            t=np.repeat(candidates[index],len(channels))
            p=np.clip(fit.predict(t,channels),.01,.99)
            columns=[]
            for i,v in enumerate(values):
                step=max(abs(v)*1e-4,1e-6)
                delta=np.zeros(len(values));delta[i]=step
                derivative=(model(fit.kind,t,channels,values+delta,fit.context)-model(fit.kind,t,channels,values-delta,fit.context))/(2*step)
                columns.append(derivative)
            J=np.array(columns).T/np.sqrt(p*(1-p))[:,None]
            addition=shots*(J.T@J)
            # Add a scale-aware ridge only for numerical scoring.
            sign,score=np.linalg.slogdet(information+addition+np.eye(len(values))*1e-8)
            if sign>0 and (best is None or score>best[0]): best=(score,index,addition)
        if best is None: break
        chosen.append(best[1]);information+=best[2]
    return chosen
