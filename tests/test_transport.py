import numpy as np
from affine import Affine
from research_helpers import transport as tp


def test_run_time_and_fleet():
    assert abs(tp.run_time(10_000, 50, 0.5) - (200 + 100)) < 1e-9
    assert abs(tp.run_time(100, 50, 0.5) - 2 * (100 / 0.5) ** 0.5) < 1e-9
    assert tp.fleet(2.5, 1, reserve=0) == 6


def test_gravity_conserves_production():
    d = np.array([[0, 50, 100], [50, 0, 60], [100, 60, 0.]])
    T = tp.gravity([10, 20, 30], [1, 2, 3], d)
    assert np.allclose(T.sum(1), [10, 20, 30]) and np.all(np.diag(T) == 0)


def test_path_prefers_reuse():
    lc = np.full((20, 20), 40); rail = np.zeros((20, 20), bool); rail[15, :] = True
    c = tp.cost_surface(lc, tp.WORLDCOVER_COST, reuse=[(rail, 0.1)])
    path = tp.least_cost_path(c, Affine(1, 0, 0, 0, -1, 20), (0.5, 4.5), (19.5, 4.5))
    assert sum(r == 15 for r, _ in path) > 10


def test_logit():
    assert abs(tp.logit_share(60, 60) - 0.5) < 1e-12


def test_alignment_tools():
    import numpy as np
    from research_helpers import transport as tp
    # circle of radius 3000 m sampled every 50 m
    th = np.arange(0, 1.0, 50 / 3000); x, y = 3000 * np.cos(th), 3000 * np.sin(th)
    r = tp.curvature_radius(x, y, 50, 800)
    assert abs(np.median(r[20:-20]) - 3000) < 150
    assert abs(tp.curve_speed(tp.radius_for_speed(70.0)) - 70.0) < 1e-6
    s = np.arange(0, 20001, 50.0); v, t = tp.speed_profile(s, np.full(len(s), 70.0))
    assert v[0] == 0 and v[-1] == 0 and abs(t - (20000 / 70 + 70 / 0.6)) < 5
    lv = tp.vertical_alignment(s, np.where(s > 10000, 200.0, 0.0), 0.02)
    assert np.max(np.abs(np.diff(lv) / 50)) <= 0.02 + 1e-9
    assert tp.transfer_wait(10, 12, 60) == 62 and tp.transfer_wait(10, 20, 60) == 10
