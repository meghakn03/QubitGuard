from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Policy = Literal['none', 'periodic', 'adaptive', 'gp']


class CalibrationConfig(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    name: str = Field(default='Drift recovery benchmark', min_length=1, max_length=100)
    seeds: list[int] = Field(default_factory=lambda: [11, 23, 37], min_length=1, max_length=5)
    policies: list[Policy] = Field(default_factory=lambda: ['none', 'periodic', 'adaptive', 'gp'], min_length=1, max_length=4)
    scenario: Literal['steady', 'smooth', 'jump', 'mixed'] = 'mixed'
    steps: int = Field(default=16, ge=8, le=40)
    periodic_interval: int = Field(default=4, ge=1, le=12)
    settings_per_experiment: int = Field(default=25, ge=17, le=41)
    shots_per_setting: int = Field(default=64, ge=32, le=512)
    monitor_shots: int = Field(default=64, ge=32, le=512)
    validation_shots: int = Field(default=128, ge=64, le=1024)
    evaluation_shots: int = Field(default=256, ge=64, le=2048)
    shot_budget: int = Field(default=40000, ge=10000, le=500000)
    nominal_rabi_mhz: float = Field(default=5.0, ge=3, le=8)
    t1_us: float = Field(default=60, ge=20, le=120)
    t2_echo_us: float = Field(default=45, ge=10, le=120)
    inhomogeneous_sigma_mhz: float = Field(default=0.008, ge=0.002, le=0.02)
    readout_error: float = Field(default=0.01, ge=0, le=0.08)
    frequency_tolerance_mhz: float = Field(default=0.008, ge=0.003, le=0.03)
    amplitude_tolerance: float = Field(default=0.025, ge=0.01, le=0.08)

    @model_validator(mode='after')
    def constraints(self):
        if len(set(self.seeds)) != len(self.seeds) or any(not 0 <= s < 2**32 for s in self.seeds):
            raise ValueError('Seeds must be unique 32-bit unsigned integers')
        if len(set(self.policies)) != len(self.policies):
            raise ValueError('Policies must be unique')
        if self.t2_echo_us > 2*self.t1_us:
            raise ValueError('T2 echo cannot exceed 2*T1 for this Lindblad model')
        cost = 5*self.settings_per_experiment*self.shots_per_setting + 8*self.validation_shots
        if cost > self.shot_budget and any(p != 'none' for p in self.policies):
            raise ValueError(f'Shot budget must cover one full calibration ({cost} shots)')
        if len(self.seeds)*len(self.policies)*self.steps*self.settings_per_experiment > 16000:
            raise ValueError('Local work limit exceeded; reduce seeds, cycles, policies or settings')
        return self
