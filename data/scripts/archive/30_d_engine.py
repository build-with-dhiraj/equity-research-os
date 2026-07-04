#!/usr/bin/env python3
"""
30_d_engine.py -- Family-D decision-theoretic ranking engine.

Ranks 20 names by the value of the optimal one-year policy (buy-now vs
limit-order-at-E) under a GBM model with Bayesian-shrunk drift, using EXACT
first-passage probabilities from the reflection principle and the closed-form
truncated Laplace transform of the first-passage time. NO Monte Carlo anywhere:
every quantity is either analytic or deterministic Gauss-Legendre quadrature.

v1.1 (Spec S7.0): all EVs are STRICT NPVs against cash held at rf -- the unit
stake is deducted at its t=0 present value (1), not at exit-time PV, and the
wait leg's continuation value reuses the same NPV function as the buy-now leg
(absorbed-density terminal value included after a fill). A cash-equivalent
asset (mu_total = rf) scores exactly 0 on both legs (selftests 12-14).

Math spec / derivations: <repo>/dashboards/d-engine-spec.md
Spec section references in comments below ("Spec S<n>") point at that document.

Determinism contract: output is a pure function of the three input JSONs.
No network, no clock, no randomness. Two runs are byte-identical (selftest 7).

CLI:
  .venv/bin/python data/scripts/30_d_engine.py \
      --data   extracted/dengine/price_histories.json \
      --stocks extracted/dengine/stock_params.json \
      --params extracted/dengine/market_params.json \
      --out    extracted/dengine/d_engine_results.json
  ... --selftest      # run the 7 closed-form checks (+ extras); exit !=0 on failure
  ... --tau 0.10      # prior-sd override for sensitivity analysis (Spec S2.3)
"""

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import argparse
import hashlib
import json
import math
import os
import sys

import numpy as np
from scipy.special import ndtr, log_ndtr  # Phi(x) and ln Phi(x), vectorized, precise

# ----------------------------------------------------------------------------
# Constants of the numerics (documented in Spec S8)
# ----------------------------------------------------------------------------
N_QUAD = 512          # Gauss-Legendre nodes for time/space quadratures
LOG_CLIP = 0.0        # each reflection term is a probability mass <= 1, so its
                      # log is clipped at 0.0 before exp() -- this is the
                      # documented overflow guard for exp(2*nu*b/sigma^2)*Phi(.)
                      # (Spec S3.4): we always evaluate the PRODUCT in log-space
                      # as exp(min(2*nu*b/sigma^2 + logPhi(z), 0)) so the large
                      # positive exponent can never overflow; underflow -> 0.0
                      # is exact to double precision.
EXP_CLIP = 700.0      # generic guard for non-probability exponentials (S3.4);
                      # exp(700) < DBL_MAX, never binding for sane parameters.
TINY_P = 1e-300       # below this, a hit probability is treated as 0 (S6.3)

_LEG_NODES, _LEG_WEIGHTS = np.polynomial.legendre.leggauss(N_QUAD)


def _gauss_legendre(f, lo, hi):
    """Deterministic Gauss-Legendre quadrature of f on [lo, hi]. (Spec S8.2)"""
    if hi <= lo:
        return 0.0
    mid = 0.5 * (hi + lo)
    half = 0.5 * (hi - lo)
    x = mid + half * _LEG_NODES
    return float(half * np.sum(_LEG_WEIGHTS * f(x)))


# ----------------------------------------------------------------------------
# S2 -- Estimation: log-returns, annualization, Bayesian shrinkage
# ----------------------------------------------------------------------------
def estimate_gbm(closes, trading_days):
    """Per-stock GBM parameter estimates from daily adjusted closes. (Spec S2.1)

    r_i = ln(P_i / P_{i-1});  n = count of returns.
    sigma_hat = sd(r, ddof=1) * sqrt(252)        [annualized log-vol]
    nu_hat    = mean(r) * 252                    [annualized log-drift]
    mu_hat    = nu_hat + sigma_hat^2 / 2         [arithmetic GBM drift]
    SE(nu_hat) = sigma_hat * sqrt(252 / n)       [= sigma / sqrt(years of data)]
    """
    p = np.asarray(closes, dtype=np.float64)
    r = np.diff(np.log(p))
    n = r.size
    sigma_hat = float(np.std(r, ddof=1) * math.sqrt(trading_days))
    nu_hat = float(np.mean(r) * trading_days)
    se_nu = sigma_hat * math.sqrt(trading_days / n)
    return nu_hat, sigma_hat, se_nu, n


def shrink_nu(nu_hat, se_nu, nu0, tau):
    """Normal-normal conjugate posterior mean of the true drift nu. (Spec S2.2)

    Prior nu ~ N(nu0, tau^2) with nu0 = ln(1+rf): no excess log-return without
    evidence. Likelihood nu_hat | nu ~ N(nu, SE^2). Posterior mean:
        nu_tilde = w * nu_hat + (1-w) * nu0,   w = tau^2 / (tau^2 + SE^2).
    With ~1y of small-cap data SE ~ sigma ~ 0.3-0.6 >> tau = 0.15, so w is
    SMALL and shrinkage is heavy -- that is the design, not a bug (Spec S2.2).
    """
    w = tau * tau / (tau * tau + se_nu * se_nu)
    return w * nu_hat + (1.0 - w) * nu0, w


# ----------------------------------------------------------------------------
# S3 -- First-passage probabilities (reflection principle, EXACT)
#       X_t = ln(G_t/G_0) = nu*t + sigma*W_t
# ----------------------------------------------------------------------------
def _refl_term(c, z):
    """exp(c) * Phi(z) computed in log-space with the documented clip (S3.4).

    Mathematically this term is a sub-probability mass (<= 1), so
    c + ln Phi(z) <= 0; we clip at LOG_CLIP = 0 to enforce the bound against
    floating-point noise and to make overflow impossible by construction.
    """
    return math.exp(min(c + float(log_ndtr(z)), LOG_CLIP))


def p_hit_down(b, nu, sigma, T):
    """P( min_{[0,T]} X_t <= b ),  b = ln(E/G) <= 0.   (Spec S3.2, eq. D)

    P = Phi((b - nu*T)/(sigma*sqrt(T)))
        + exp(2*nu*b/sigma^2) * Phi((b + nu*T)/(sigma*sqrt(T)))
    Edge case G <= E (b >= 0): the barrier is already touched -> P = 1 exactly.
    """
    if b >= 0.0:
        return 1.0
    s = sigma * math.sqrt(T)
    t1 = float(ndtr((b - nu * T) / s))
    t2 = _refl_term(2.0 * nu * b / (sigma * sigma), (b + nu * T) / s)
    return min(max(t1 + t2, 0.0), 1.0)


def p_hit_up(a, nu, sigma, T):
    """P( max_{[0,T]} X_t >= a ),  a = ln(H/G) >= 0.   (Spec S3.3, eq. U)

    P = Phi((-a + nu*T)/(sigma*sqrt(T)))
        + exp(2*nu*a/sigma^2) * Phi((-a - nu*T)/(sigma*sqrt(T)))
    Edge case G >= H (a <= 0): already at/above the barrier -> P = 1 exactly.
    """
    if a <= 0.0:
        return 1.0
    s = sigma * math.sqrt(T)
    t1 = float(ndtr((-a + nu * T) / s))
    t2 = _refl_term(2.0 * nu * a / (sigma * sigma), (-a - nu * T) / s)
    return min(max(t1 + t2, 0.0), 1.0)


# ----------------------------------------------------------------------------
# S4 -- Truncated Laplace transform of the first-passage time (closed form)
#       L(r,T) = E[ exp(-r*tau) * 1{tau <= T} ]
# ----------------------------------------------------------------------------
def laplace_trunc_up(a, nu, sigma, T, r):
    """L for the UP barrier a = ln(H/G) > 0. (Spec S4, eq. L-U)

    With gamma = sqrt(nu^2 + 2*r*sigma^2):
      L = exp(a*(nu-gamma)/sigma^2) * Phi((gamma*T - a)/(sigma*sqrt(T)))
        + exp(a*(nu+gamma)/sigma^2) * Phi((-gamma*T - a)/(sigma*sqrt(T)))
    Derivation: complete the square in exp(-r*t)*f_tau(t), which maps the
    integrand onto the FPT density with drift gamma (Spec S4.1). At r=0 it
    collapses to p_hit_up; as T->inf it collapses to the classic transform
    exp(a*(nu-gamma)/sigma^2). Edge: a <= 0 -> tau = 0 -> L = 1.
    Each term is again a (discounted) sub-probability mass, so the same
    log-space clip applies (S3.4).
    """
    if a <= 0.0:
        return 1.0
    g = math.sqrt(nu * nu + 2.0 * r * sigma * sigma)
    s = sigma * math.sqrt(T)
    t1 = _refl_term(a * (nu - g) / (sigma * sigma), (g * T - a) / s)
    t2 = _refl_term(a * (nu + g) / (sigma * sigma), (-g * T - a) / s)
    return min(max(t1 + t2, 0.0), 1.0)


def laplace_trunc_down(b, nu, sigma, T, r):
    """L for the DOWN barrier b = ln(E/G) < 0; by the symmetry X -> -X this is
    laplace_trunc_up with (a, nu) -> (-b, -nu). (Spec S4.2, eq. L-D)
    """
    if b >= 0.0:
        return 1.0
    return laplace_trunc_up(-b, -nu, sigma, T, r)


# ----------------------------------------------------------------------------
# S5 -- First-passage density and conditional mean hitting time (quadrature)
# ----------------------------------------------------------------------------
def fpt_density_down(t, b, nu, sigma):
    """First-passage density of tau_b for the DOWN barrier b < 0 (Spec S5.1):
       f(t) = |b| / (sigma * sqrt(2*pi) * t^{3/2}) * exp(-(b - nu*t)^2/(2*sigma^2*t))
    Vectorized in t (t > 0). The t->0+ limit is 0 (the exponential dominates).
    """
    t = np.asarray(t, dtype=np.float64)
    with np.errstate(divide="ignore", over="ignore", under="ignore"):
        out = (abs(b) / (sigma * math.sqrt(2.0 * math.pi) * t ** 1.5)
               * np.exp(-((b - nu * t) ** 2) / (2.0 * sigma * sigma * t)))
    return np.where(t > 0.0, out, 0.0)


def cond_mean_tau_down(b, nu, sigma, T):
    """E[tau_E | tau_E <= T] by deterministic Gauss-Legendre quadrature of the
    ratio  (int_0^T t f(t) dt) / (int_0^T f(t) dt). (Spec S5.2)
    Using the SAME quadrature for numerator and denominator makes the ratio
    robust to any (tiny) common mass error; the denominator is cross-checked
    against the closed-form p_hit_down in the extra selftests (S9, check 8).
    Returns a value clipped into [0, T]. Degenerate (mass < TINY_P): returns T.
    """
    mass = _gauss_legendre(lambda t: fpt_density_down(t, b, nu, sigma), 0.0, T)
    if mass < TINY_P:
        return T
    num = _gauss_legendre(lambda t: t * fpt_density_down(t, b, nu, sigma), 0.0, T)
    return min(max(num / mass, 0.0), T)


# ----------------------------------------------------------------------------
# S6 -- No-hit conditional terminal expectation (closed form, absorbed density)
# ----------------------------------------------------------------------------
def expect_ratio_no_hit_up(a, nu, sigma, T):
    """E[ exp(X_T) * 1{max X < a} ]  -- UNnormalized. (Spec S6.1, eq. NH)

    Absorbed (no-hit) density for x < a, m = nu*T, s = sigma*sqrt(T):
      p(x) = phi((x-m)/s)/s - exp(2*nu*a/sigma^2) * phi((x-2a-m)/s)/s
    Partial lognormal moment  int_{-inf}^{c} e^x phi((x-m)/s)/s dx
      = exp(m + s^2/2) * Phi((c - m - s^2)/s)   gives:
      I1 = exp(m + s^2/2)                       * Phi(( a - m - s^2)/s)
      I2 = exp(2*nu*a/sigma^2 + 2a + m + s^2/2) * Phi((-a - m - s^2)/s)
      E[e^X 1{no hit}] = I1 - I2.
    Caller divides by (1 - P_H) for the conditional expectation. Exponents are
    evaluated with the generic EXP_CLIP guard (S3.4); for our parameter ranges
    they are O(1) and the clip is never binding.
    """
    m = nu * T
    s = sigma * math.sqrt(T)
    i1 = math.exp(min(m + 0.5 * s * s + float(log_ndtr((a - m - s * s) / s)), EXP_CLIP))
    c2 = 2.0 * nu * a / (sigma * sigma) + 2.0 * a + m + 0.5 * s * s
    i2 = math.exp(min(c2 + float(log_ndtr((-a - m - s * s) / s)), EXP_CLIP))
    return max(i1 - i2, 0.0)


# ----------------------------------------------------------------------------
# S7 -- Decision values: EV_now, EV_wait, urgency, D_SCORE, Kelly
# ----------------------------------------------------------------------------
def npv_buy_hold(p0, H, nu, sigma, horizon, rf, carry):
    """Strict NPV (vs cash at rf) per unit stake of the policy: buy at p0 at
    local time 0, take profit at H, else hold to `horizon`. (Spec S7.1)

        NPV = E[ R * e^{-rf * tau_exit} ] - 1
            = (H/p0) * L_up(rf, horizon)
              + E[ e^{X_horizon} 1{no hit} ] * e^{-rf * horizon}  -  1,

    where exit is at tau_H (R = H/p0) on the hit branch and at the horizon
    (R = G_horizon/p0, absorbed-density expectation, S6.1) otherwise. The
    unit stake is paid at local time 0 and deducted at PV = 1; a riskless
    asset (mu_total = rf, i.e. nu = rf - sigma^2/2) scores EXACTLY 0 by
    optional stopping of the martingale e^{-rf t} G_t / G_0 (selftest 12).
    This is the single valuation function for BOTH legs: EV_now calls it at
    (p0=G, horizon=T); the wait leg's continuation value C_E calls it at
    (p0=E, horizon=T_rem) -- now/wait symmetry by construction (Spec S7.2,
    selftest 14).

    Hit-branch discounting uses the EXACT truncated Laplace transform L_up
    (S4): (H/p0)*L_up = E[(H/p0) e^{-rf tau} 1{tau<=horizon}], avoiding the
    Jensen bias of exp(-rf*E[tau|hit]) (choice documented S7.1). The no-hit
    branch uses the UNnormalized absorbed expectation E[e^X 1{no hit}]
    directly -- no division by 1-P_H, so no degeneracy guard is needed.

    carry (ALTIUS, S7.4): + delta * horizon * e^{-rf * horizon}, the income
    over the hold with PV taken at the end of the window (conservative).

    Returns (npv, p_h) with p_h = P(hit H within horizon) from p0.
    Edge p0 >= H: tau_exit = 0, NPV = H/p0 - 1 exactly, p_h = 1.
    """
    a = math.log(H / p0)                     # up barrier in log-space from p0
    if a <= 0.0:
        npv, p_h = (H / p0 - 1.0), 1.0       # already at/above H: tau=0, DF=1
    else:
        p_h = p_hit_up(a, nu, sigma, horizon)
        l_h = laplace_trunc_up(a, nu, sigma, horizon, rf)
        ratio_no_hit = expect_ratio_no_hit_up(a, nu, sigma, horizon)
        npv = ((H / p0) * l_h
               + ratio_no_hit * math.exp(-rf * horizon)
               - 1.0)
    if carry:
        npv += carry * horizon * math.exp(-rf * horizon)
    return npv, p_h


def decision_values(G, E, H, nu, sigma, T, rf, carry):
    """Compute (P_E, P_H, EV_now, EV_wait, urgency, D_score). (Spec S7)

    Barrier probabilities use the PRICE process (nu_tilde, sigma_hat);
    carry (ALTIUS income-only distribution yield, return-of-capital excluded)
    enters ONLY the EV payoffs, as delta * holding-horizon (Spec S7.4).
    BASELINE (S7.0): every EV is a strict NPV against cash held at rf --
    stake paid at t=0 (PV = 1), inflows discounted from when they occur,
    uninvested capital worth exactly 0. Both legs share this baseline, so
    EV_now, EV_wait, urgency and D_score are mutually comparable and a
    cash-equivalent asset scores 0 on every leg.
    """
    b = math.log(E / G)                      # down barrier in log-space
    p_e = p_hit_down(b, nu, sigma, T)

    if H is None:
        # FOREVER convention (Spec S7.5): never sell, no upper barrier.
        # D_SCORE = P(accumulation price E arrives within T); EV columns null.
        return p_e, None, None, None, None, p_e

    # --- EV_now: strict NPV of buy-at-G now (Spec S7.1) ---
    ev_now, p_h = npv_buy_hold(G, H, nu, sigma, T, rf, carry)

    # --- EV_wait: resting limit order at E (Spec S7.2) ---
    # V_wait = L_E(rf,T) * C_E with L_E the truncated Laplace transform of
    # tau_E (exact discounted fill indicator, S4.2) and C_E the strict NPV at
    # the fill of a unit stake bought at E with horizon T_rem -- the SAME
    # function as EV_now, evaluated at (p0=E, horizon=T_rem). Not filled ->
    # capital stays in cash at rf, NPV exactly 0 under the S7.0 baseline
    # (no longer a conservative approximation; the no-chase POLICY
    # restriction itself remains, S7.2(i)).
    if b >= 0.0:
        # Theoretical edge (no such name in this batch): order fills at once.
        l_e, t_rem = 1.0, T
    else:
        l_e = laplace_trunc_down(b, nu, sigma, T, rf)
        if p_e < TINY_P:
            l_e = 0.0
        t_rem = max(T - cond_mean_tau_down(b, nu, sigma, T), 0.0) if l_e > 0.0 else 0.0
    if l_e <= 0.0 or t_rem <= 0.0:
        ev_wait = 0.0                        # never filled / filled at T: cash
    else:
        c_e, _ = npv_buy_hold(E, H, nu, sigma, t_rem, rf, carry)
        ev_wait = l_e * c_e                  # can be NEGATIVE (S7.2): a fill
        #                                      into a position whose NPV from E
        #                                      is below cash is a cost, not 0.

    urgency = ev_now - ev_wait
    d_score = max(ev_now, ev_wait)           # value of the optimal policy V*
    #                                          over {buy now, limit at E};
    #                                          < 0 => cash dominates both.
    return p_e, p_h, ev_now, ev_wait, urgency, d_score


def kelly_half(nu, sigma, rf, carry):
    """Merton fraction f* = (mu_total - rf)/sigma^2 with
    mu_total = nu_tilde + sigma^2/2 (+ carry for ALTIUS); report HALF-Kelly,
    floored at 0 and capped at 25%. (Spec S7.6)
    """
    mu_total = nu + 0.5 * sigma * sigma + (carry or 0.0)
    f_star = (mu_total - rf) / (sigma * sigma)
    return min(max(0.5 * f_star, 0.0), 0.25)


# ----------------------------------------------------------------------------
# Engine: pure function of the three input JSONs
# ----------------------------------------------------------------------------
TIER = {"FOREVER": 0, "COMPOUND": 1, "WATCH": 2, "AVOID": 3}


def _round(x, nd=10):
    return None if x is None else round(float(x), nd)


def compute(histories, stocks, params, tau_override=None):
    rf = float(params["rf_annual"])
    T = float(params["T_years"])
    td = int(params["trading_days"])
    tau = float(tau_override) if tau_override is not None else float(params["tau_prior_sd"])
    nu0 = math.log(1.0 + rf)                 # prior mean: no excess return (S2.2)

    rows = []
    for s in stocks:
        tk = s["ticker"]
        h = histories[tk]
        G = float(h["last_close"])           # current price = last adjusted close
        E, H = float(s["E"]), (None if s["H"] is None else float(s["H"]))

        nu_hat, sigma_hat, se_nu, n_ret = estimate_gbm(h["closes"], td)
        nu_tilde, w = shrink_nu(nu_hat, se_nu, nu0, tau)

        carry = float(params.get("altius_income_carry", 0.0)) if any(
            f.startswith("invit_income_carry_") for f in s.get("flags", [])) else 0.0

        p_e, p_h, ev_now, ev_wait, urgency, d_score = decision_values(
            G, E, H, nu_tilde, sigma_hat, T, rf, carry)

        kh = kelly_half(nu_tilde, sigma_hat, rf, carry)
        flags = list(s.get("flags", []))
        if s["verdict"] == "AVOID":
            flags.append("kelly_not_actionable")  # reported but not actionable (S7.6)

        rows.append({
            "ticker": tk, "verdict": s["verdict"], "conv": int(s["conv"]),
            "G": _round(G, 4), "E": _round(E, 4), "H": _round(H, 4),
            "n_returns": n_ret, "years_data": _round(n_ret / td, 4),
            "sigma": _round(sigma_hat), "nu_raw": _round(nu_hat),
            "se_nu": _round(se_nu), "shrink_w": _round(w),
            "nu_shrunk": _round(nu_tilde), "carry": _round(carry, 4),
            "P_E": _round(p_e), "P_H": _round(p_h),
            "EV_now": _round(ev_now), "EV_wait": _round(ev_wait),
            "urgency": _round(urgency), "D_score": _round(d_score),
            "kelly_half": _round(kh), "flags": ",".join(flags),
        })

    # FINAL RANK: lexicographic (verdict tier, -conv, -D_score), ticker as a
    # deterministic last-resort tiebreaker (documented; never binds here).
    rows.sort(key=lambda r: (TIER[r["verdict"]], -r["conv"], -r["D_score"], r["ticker"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i

    meta = {
        "engine": "30_d_engine.py family-D v1.1",
        "rf_annual": rf, "T_years": T, "trading_days": td,
        "tau_prior_sd": tau, "nu0": _round(nu0),
        "nu0_policy": params.get("nu0_policy"),
        "as_of": params.get("as_of"), "n_quad": N_QUAD,
        "spec": "dashboards/d-engine-spec.md",
    }
    return {"meta": meta, "results": rows}


def canonical_bytes(obj):
    """Canonical serialization: sorted keys, fixed separators, ASCII-safe.
    Same float doubles -> same repr -> byte-identical output (determinism)."""
    return (json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=True)
            + "\n").encode("utf-8")


def run(data_path, stocks_path, params_path, out_path, tau_override=None):
    with open(data_path) as fh:
        histories = json.load(fh)
    with open(stocks_path) as fh:
        stocks = json.load(fh)
    with open(params_path) as fh:
        params = json.load(fh)
    result = compute(histories, stocks, params, tau_override)
    blob = canonical_bytes(result)
    with open(out_path, "wb") as fh:
        fh.write(blob)
    return hashlib.sha256(blob).hexdigest()


# ----------------------------------------------------------------------------
# S9 -- Selftests: 7 required closed-form checks + extra consistency checks
# ----------------------------------------------------------------------------
def selftest(args):
    checks = []

    def chk(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    T = 1.0

    # (1) nu = 0, symmetric barriers: P_down(b) == P_up(-b).
    for b in (-0.05, -0.2, -0.7):
        for sg in (0.1, 0.3, 0.8):
            pd_ = p_hit_down(b, 0.0, sg, T)
            pu_ = p_hit_up(-b, 0.0, sg, T)
            chk(f"1 symmetry b={b} sigma={sg}", abs(pd_ - pu_) < 1e-14,
                f"{pd_:.16f} vs {pu_:.16f}")

    # (2) E = G  ->  P_E = 1.0 exactly (guard) and continuously (b -> 0-).
    chk("2 E=G exact", p_hit_down(0.0, 0.07, 0.3, T) == 1.0)
    chk("2 E=G limit", abs(p_hit_down(-1e-12, 0.07, 0.3, T) - 1.0) < 1e-9)

    # (3) sigma -> 0+, nu < 0: P_E -> 1 iff |nu|*T >= |b| else -> 0.
    #     Tested strictly off the boundary |nu|T = |b| (where the true limit
    #     is 1/2 -- a measure-zero case, see Spec S9 note).
    chk("3 sigma->0 hit", p_hit_down(-0.05, -0.10, 1e-8, T) > 1.0 - 1e-9)
    chk("3 sigma->0 miss", p_hit_down(-0.05, -0.02, 1e-8, T) < 1e-9)

    # (4) T -> inf, nu > 0, down barrier: P_E -> exp(2*nu*b/sigma^2).
    nu, sg, b = 0.08, 0.3, -0.4
    lim = math.exp(2.0 * nu * b / (sg * sg))
    chk("4 T->inf limit", abs(p_hit_down(b, nu, sg, 1e7) - lim) < 1e-6,
        f"{p_hit_down(b, nu, sg, 1e7):.10f} vs {lim:.10f}")

    # (5) Monotonicity: P_E increasing in sigma (G > E, nu >= 0); decreasing in nu.
    sigmas = np.linspace(0.05, 1.0, 25)
    ps = [p_hit_down(-0.2, 0.05, float(s_), T) for s_ in sigmas]
    chk("5 monotone in sigma", all(ps[i] < ps[i + 1] for i in range(len(ps) - 1)))
    nus = np.linspace(-0.3, 0.5, 25)
    pn = [p_hit_down(-0.2, float(v), 0.3, T) for v in nus]
    chk("5 monotone in nu", all(pn[i] > pn[i + 1] for i in range(len(pn) - 1)))

    # (6) P_H(G -> H-) -> 1 (and exact at the boundary).
    chk("6 G->H- limit", abs(p_hit_up(1e-12, 0.05, 0.3, T) - 1.0) < 1e-9)
    chk("6 G>=H exact", p_hit_up(0.0, 0.05, 0.3, T) == 1.0)

    # (7) Determinism: full pipeline twice from disk -> identical sha256.
    try:
        h1 = run(args.data, args.stocks, args.params, args.out + ".st1")
        h2 = run(args.data, args.stocks, args.params, args.out + ".st2")
        chk("7 determinism", h1 == h2, f"{h1[:16]} vs {h2[:16]}")
        for suffix in (".st1", ".st2"):                 # scratch cleanup
            os.remove(args.out + suffix)
    except FileNotFoundError as exc:
        chk("7 determinism", False, f"input missing: {exc}")

    # --- Extra consistency checks (not numbered in the spec, all must pass) ---
    # (8) Quadrature of the FPT density reproduces the closed-form P_E
    #     (validates BOTH the density S5.1 and the reflection formula S3.2).
    for (b_, nu_, sg_) in ((-0.2, 0.05, 0.3), (-0.5, -0.1, 0.4), (-0.05, 0.15, 0.25)):
        q_quad = _gauss_legendre(lambda t: fpt_density_down(t, b_, nu_, sg_), 0.0, T)
        q_cf = p_hit_down(b_, nu_, sg_, T)
        chk(f"8 quad==closed-form P_E ({b_},{nu_},{sg_})",
            abs(q_quad - q_cf) < 1e-9, f"{q_quad:.12f} vs {q_cf:.12f}")

    # (9) Quadrature of exp(-r t) f(t) reproduces the closed-form truncated
    #     Laplace transform (validates S4).
    r_ = 0.0695
    for (b_, nu_, sg_) in ((-0.2, 0.05, 0.3), (-0.5, -0.1, 0.4)):
        l_quad = _gauss_legendre(
            lambda t: np.exp(-r_ * t) * fpt_density_down(t, b_, nu_, sg_), 0.0, T)
        l_cf = laplace_trunc_down(b_, nu_, sg_, T, r_)
        chk(f"9 quad==closed-form L ({b_},{nu_},{sg_})",
            abs(l_quad - l_cf) < 1e-9, f"{l_quad:.12f} vs {l_cf:.12f}")
        chk(f"9 L bounds ({b_},{nu_},{sg_})",
            math.exp(-r_ * T) * p_hit_down(b_, nu_, sg_, T) - 1e-12 <= l_cf
            <= p_hit_down(b_, nu_, sg_, T) + 1e-12)

    # (10) No-hit terminal expectation: closed form vs Gauss-Legendre on
    #      log-price over (-inf, a] (truncated at m - 14s; validates S6.1).
    for (a_, nu_, sg_) in ((0.3, 0.05, 0.3), (0.15, -0.05, 0.4)):
        m, s_ = nu_ * T, sg_ * math.sqrt(T)
        c2 = 2.0 * nu_ * a_ / (sg_ * sg_)

        def absorbed_integrand(x, m=m, s=s_, a=a_, c2=c2):
            phi1 = np.exp(-0.5 * ((x - m) / s) ** 2) / (s * math.sqrt(2 * math.pi))
            phi2 = np.exp(-0.5 * ((x - 2 * a - m) / s) ** 2) / (s * math.sqrt(2 * math.pi))
            return np.exp(x) * (phi1 - math.exp(c2) * phi2)

        i_quad = _gauss_legendre(absorbed_integrand, m - 14.0 * s_, a_)
        i_cf = expect_ratio_no_hit_up(a_, nu_, sg_, T)
        chk(f"10 no-hit E[e^X] quad ({a_},{nu_},{sg_})",
            abs(i_quad - i_cf) < 1e-9, f"{i_quad:.12f} vs {i_cf:.12f}")

        # (11) ... and the absorbed density integrates to 1 - P_H.
        def absorbed_mass(x, m=m, s=s_, a=a_, c2=c2):
            phi1 = np.exp(-0.5 * ((x - m) / s) ** 2) / (s * math.sqrt(2 * math.pi))
            phi2 = np.exp(-0.5 * ((x - 2 * a - m) / s) ** 2) / (s * math.sqrt(2 * math.pi))
            return phi1 - math.exp(c2) * phi2

        mass = _gauss_legendre(absorbed_mass, m - 14.0 * s_, a_)
        chk(f"11 absorbed mass==1-P_H ({a_},{nu_},{sg_})",
            abs(mass - (1.0 - p_hit_up(a_, nu_, sg_, T))) < 1e-9)

    # (12) NPV coherence / martingale anchor (validates the S7.0 baseline):
    #      with nu = rf - sigma^2/2 (mu_total = rf), e^{-rf t} G_t/G_0 is a
    #      martingale, so optional stopping at tau_H ^ T gives EXACTLY
    #      (H/G)*L_up + E[e^X 1{no hit}]*e^{-rf T} = 1, i.e. the strict NPV
    #      of buy-take-profit-hold on a cash-equivalent asset is 0.
    r_ = 0.0695
    for (a_, sg_) in ((0.3, 0.3), (0.1, 0.5), (0.8, 0.25)):
        nu_ = r_ - 0.5 * sg_ * sg_
        val = (math.exp(a_) * laplace_trunc_up(a_, nu_, sg_, T, r_)
               + expect_ratio_no_hit_up(a_, nu_, sg_, T) * math.exp(-r_ * T)
               - 1.0)
        chk(f"12 martingale NPV==0 (a={a_},sigma={sg_})",
            abs(val) < 1e-10, f"{val:.3e}")

    # (13) End-to-end cash-equivalence through decision_values: a synthetic
    #      cash-like name (mu_total = rf) must have EV_now = 0, EV_wait = 0
    #      (C_E = 0 by the same martingale at horizon T_rem, any T_rem) and
    #      hence urgency = 0 -- the corrected baselines agree across legs.
    sg_ = 0.35
    nu_ = r_ - 0.5 * sg_ * sg_
    _, _, evn_, evw_, urg_, _ = decision_values(
        100.0, 80.0, 130.0, nu_, sg_, T, r_, 0.0)
    chk("13 cash-equiv EV_now==0", abs(evn_) < 1e-10, f"{evn_:.3e}")
    chk("13 cash-equiv EV_wait==0", abs(evw_) < 1e-10, f"{evw_:.3e}")
    chk("13 cash-equiv urgency==0", abs(urg_) < 1e-10, f"{urg_:.3e}")

    # (14) Now/wait symmetry (validates the S7.2 fix): the wait leg's filled
    #      continuation value is the SAME function as EV_now evaluated at
    #      (p0=E, horizon=T_rem) -- recompute it independently and compare
    #      against decision_values' EV_wait / L_E at a generic drift.
    G_, E_, H_, nu_, sg_ = 100.0, 82.0, 140.0, 0.10, 0.40
    _, _, _, evw_, _, _ = decision_values(G_, E_, H_, nu_, sg_, T, r_, 0.0)
    b_ = math.log(E_ / G_)
    l_e_ = laplace_trunc_down(b_, nu_, sg_, T, r_)
    t_rem_ = max(T - cond_mean_tau_down(b_, nu_, sg_, T), 0.0)
    c_direct, _ = npv_buy_hold(E_, H_, nu_, sg_, t_rem_, r_, 0.0)
    chk("14 wait-leg == now-leg NPV at fill",
        abs(evw_ - l_e_ * c_direct) < 1e-14,
        f"{evw_:.16f} vs {l_e_ * c_direct:.16f}")

    n_fail = sum(1 for _, ok, _ in checks if not ok)
    for name, ok, detail in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not ok else ""))
    print(f"selftest: {len(checks) - n_fail}/{len(checks)} passed")
    return n_fail == 0


# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="Family-D decision engine")
    ap.add_argument("--data", default="extracted/dengine/price_histories.json")
    ap.add_argument("--stocks", default="extracted/dengine/stock_params.json")
    ap.add_argument("--params", default="extracted/dengine/market_params.json")
    ap.add_argument("--out", default="extracted/dengine/d_engine_results.json")
    ap.add_argument("--tau", type=float, default=None,
                    help="override tau_prior_sd (sensitivity runs; Spec S2.3)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        sys.exit(0 if selftest(args) else 1)

    # Spec: selftests must all pass before emitting results -- run them in
    # normal mode too (cheap, deterministic), abort on any failure.
    if not selftest(args):
        print("selftest failure -- refusing to emit results", file=sys.stderr)
        sys.exit(1)

    digest = run(args.data, args.stocks, args.params, args.out, args.tau)
    print(f"wrote {args.out}  sha256={digest}")


if __name__ == "__main__":
    main()
