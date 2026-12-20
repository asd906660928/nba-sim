import pytest

from nba_sim.config import stamp
from nba_sim.engine.noise import fit, neutral


@pytest.fixture(scope="session")
def average():
    league = dict(
        pace=100.0,
        turnover=0.143,
        pf=0.21,
        orb=0.262,
        home=0.055,
        travel=[0.0, 0.0, 0.0],
        pace_sd=4.5,
        shared=0.012,
        independent=0.01,
        corr=0.18,
        margin_sd=13.5,
        zone=[0.665, 0.45, 0.41, 0.37, 0.35],
        freq=[0.26, 0.21, 0.10, 0.14, 0.29],
    )
    fit(league, stamp())
    return neutral(league, stamp())
