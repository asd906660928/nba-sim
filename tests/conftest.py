import pytest
from nba_sim.engine.noise import neutral,fit
from nba_sim.config import stamp
@pytest.fixture(scope="session")
def average():
    league=dict(pace=100.,turnover=.143,pf=.21,orb=.262,home=.055,travel=[0.,0.,0.],pace_sd=4.5,shared=.012,
        independent=.01,corr=.18,margin_sd=13.5,zone=[.665,.45,.41,.37,.35],freq=[.26,.21,.10,.14,.29])
    fit(league,stamp())
    return neutral(league,stamp())
