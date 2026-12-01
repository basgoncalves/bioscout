"""plot/session_summary_v2.py must give exactly what plot/session_summary.py gives.

The numpy helpers are compared with the plain-Python originals on random input (ties, NaN, None,
repeated and unsorted time stamps); the whole session dict is compared on the example sessions
(skipped without them: example_data/ is not in the repository)."""
import json
import math
import os
import random

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SESSIONS = [os.path.join(ROOT, "example_data", "orthoload", "simulations", "H1_orthoload", "11_05_06"),
            os.path.join(ROOT, "example_data", "charite", "simulations", "H2R", "11_08_15")]


def _same(a, b):
    if a is None or b is None or isinstance(a, type) or isinstance(b, type):
        return a is b
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x is None or y is None:
            if x is not y:
                return False
        elif x != x:
            if y == y:
                return False
        elif x != y or math.copysign(1, x) != math.copysign(1, y):
            return False
    return True


def _call(f, *a):
    try:
        return f(*a)
    except Exception as e:                                       # noqa: BLE001
        return type(e)


def test_numpy_helpers_match_the_originals():
    from bioscout.plot import session_reduce as o
    from bioscout.plot import session_summary_v2 as v2
    m = v2._fast_reduce().module
    assert m is not o and o.interp is not m.interp               # the shared module is left alone
    rnd = random.Random(1)

    def val(scale):
        r = rnd.random()
        if r < 0.02:
            return float("nan")
        if r < 0.03:
            return float("inf") * rnd.choice([-1, 1])
        if r < 0.10:
            return round(rnd.uniform(-scale, scale), 3) + rnd.choice([0.0005, -0.0005, 0.00049999999, 0.0])
        if r < 0.13:
            return rnd.choice([0.0, -0.0, 1e-320, -1e-12, 2.5e-4, -5e-4, 1e15, -3e9, 0.0015, 2.675, 1.0005])
        return rnd.uniform(-scale, scale)

    for _ in range(1500):
        n = rnd.choice([2, 3, 5, 40, 150, 151])
        scale = rnd.choice([1e-3, 1, 50, 3000, 1e7])
        kind = rnd.random()
        tx = sorted(rnd.uniform(0, 3) for _ in range(n))
        if kind < 0.1:
            tx = [round(x, 2) for x in tx]
        if kind > 0.95:
            rnd.shuffle(tx)
        if 0.90 < kind < 0.92:
            tx[rnd.randrange(n)] = float("nan")
        ty = [val(scale) for _ in range(n)]
        lo, hi = rnd.uniform(-0.5, 1.5), rnd.uniform(1.5, 3.5)
        t = sorted(rnd.uniform(lo, hi) for _ in range(rnd.choice([3, 60, 150])))
        if rnd.random() < 0.3:
            t = [x for x in tx if lo <= x <= hi] or tx
        a = _call(o.interp, tx, ty, t)
        assert _same(a, _call(m.interp, tx, ty, t)) and _same(a, _call(m.interp, tx, ty, t))   # 2nd: from the memo
        y3 = [None if rnd.random() < 0.03 else v for v in ty]
        assert _same(o.r3(y3), m.r3(y3))
        T = o.r3(tx)
        for d in (3, 4, 1):
            for a0, a1 in ((None, None), (lo, hi)):
                assert _same(_call(o.norm, T, y3, a0, a1, d), _call(m.norm, T, y3, a0, a1, d))


@pytest.mark.parametrize("ses", [s for s in SESSIONS if os.path.isfile(os.path.join(s, "session.yaml"))] or [None])
def test_session_dict_is_identical(ses, monkeypatch):
    if ses is None:
        pytest.skip("no example session")
    from bioscout.plot import session_summary as v1
    from bioscout.plot import session_summary_v2 as v2
    its = v1._iterations
    monkeypatch.setattr(v1, "_iterations", lambda s, c: its(s, c)[:3])       # three iterations are enough
    a = v1.collect_session(ses, use_cache=False)
    b = v2.collect_session(ses, use_cache=False)
    assert a["trials"], "nothing to compare"
    assert json.dumps(a) == json.dumps(b)


def test_cache_does_not_hang_on_session_yaml(tmp_path):
    from bioscout.plot import session_summary_v2 as v2
    cfg = {"body_mass": 77, "emg_map": {"ch1": ["recfem_r"]}, "iterations": {"a": {}}}
    k = v2._inputs(cfg, "r")
    assert k == v2._inputs(dict(cfg, iterations={"a": {}, "b": {}}, summary_notes="x"), "r")
    assert k != v2._inputs(dict(cfg, body_mass=78), "r")
    assert k != v2._inputs(cfg, "l")
    assert k != v2._inputs(dict(cfg, emg_map={"ch1": ["vaslat_r"]}), "r")
