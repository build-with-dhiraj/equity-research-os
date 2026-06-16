# Family-D Decision Engine — Mathematical Specification

*Working note. Implementation: `data/scripts/30_d_engine.py`. Inputs:
`extracted/dengine/{price_histories,stock_params,market_params}.json`.
Output: `extracted/dengine/d_engine_results.json`. Everything below is
analytic or deterministic quadrature — no Monte Carlo, no randomness, no
clock; the engine is a pure function of the three input files (byte-identical
across runs, asserted by selftest 7).*

*Engine version: **v1.1** (2026-06-11). v1.1 fixes two valuation defects
found in independent verification — the stake-discount incoherence between
the two EV legs and the mark-at-cost treatment of the filled-but-no-hit wait
branch. Both legs are now strict NPVs against cash at $r_f$ on one shared
valuation function; see S7.0–S7.2 for the normative baseline and the
documented corrections. v1.0 EV/urgency/D-score numbers are superseded.*

---

## S1. Model

Price follows geometric Brownian motion under the physical measure:

$$\frac{dG_t}{G_t} = \mu\,dt + \sigma\,dW_t .$$

Work in log-space: $X_t = \ln(G_t/G_0)$. By Itô,

$$X_t = \nu t + \sigma W_t, \qquad \nu = \mu - \tfrac{\sigma^2}{2}.$$

All barrier and horizon questions below are questions about the running
minimum/maximum of the drifted Brownian motion $X$. Barriers: entry/accumulation
price $E < G$ (down barrier $b = \ln(E/G) < 0$) and target $H > G$ (up barrier
$a = \ln(H/G) > 0$). Horizon $T = 1$ year; discounting at the risk-free rate
$r_f$ (continuous compounding on the log-rate scale below).

## S2. Estimation

### S2.1 Point estimates (per stock, 252-trading-day convention)

With daily adjusted closes $P_0,\dots,P_n$ and log-returns
$r_i = \ln(P_i/P_{i-1})$, $i=1..n$ ($n$ = count of *returns*):

| quantity | estimator |
|---|---|
| annualized log-vol | $\hat\sigma = \mathrm{sd}(r;\ \mathrm{ddof}=1)\cdot\sqrt{252}$ |
| annualized log-drift | $\hat\nu = \bar r \cdot 252$ |
| arithmetic drift | $\hat\mu = \hat\nu + \hat\sigma^2/2$ |
| standard error of $\hat\nu$ | $\mathrm{SE}(\hat\nu) = \hat\sigma\sqrt{252/n} = \hat\sigma/\sqrt{\text{years}}$ |

The SE follows from $\mathrm{Var}(\bar r) = \mathrm{Var}(r)/n$ and the
annualization $\hat\nu = 252\,\bar r$:
$\mathrm{SE} = 252\cdot \sigma_{daily}/\sqrt{n} = \hat\sigma\sqrt{252/n}$.
This is the classic curse of drift estimation: SE depends only on the *time
span*, not the sampling frequency — with one year of data, SE $\approx \sigma
\in [0.20, 0.60]$ for these names, i.e. the sample drift is close to
uninformative on its own.

### S2.2 Bayesian shrinkage (normal–normal conjugate)

Prior on the true drift: $\nu \sim N(\nu_0, \tau^2)$ with
$\nu_0 = \ln(1+r_f)$ — *no excess log-return without evidence* (a stock earns
the risk-free log-rate a priori; conservative and symmetric across names).
Likelihood: $\hat\nu \mid \nu \sim N(\nu, \mathrm{SE}^2)$. The posterior is
normal with mean

$$\tilde\nu = w\,\hat\nu + (1-w)\,\nu_0, \qquad
  w = \frac{\tau^2}{\tau^2 + \mathrm{SE}^2},$$

the precision-weighted average (derivation: multiply the two Gaussian kernels,
complete the square in $\nu$; posterior precision $= \tau^{-2} +
\mathrm{SE}^{-2}$, posterior mean $=$ precision-weighted means).

**Heavy shrinkage is the intended behaviour, not a bug.** With $\tau = 0.15$
and SE $\approx 0.30$–$0.60$ (one year of small-cap data), $w \approx
0.04$–$0.35$ — the data moves the prior by at most a third of the gap. The
realized weights per stock are emitted in the output (`shrink_w`); the batch
ranges from $w = 0.042$ (ATLANTAELE, 0.68y of history, $\sigma=0.59$) to
$w = 0.350$ (ALTIUS, the lowest-vol name at $\sigma=0.20$). A 1-year +84%
runner like QPOWER ($\hat\nu = 0.84$) is shrunk to $\tilde\nu = 0.112$ —
exactly the discipline the engine exists to impose.

### S2.3 Choice of τ = 0.15 and sensitivity

Justification: the cross-sectional dispersion of *long-run* annualized log
returns across Indian small/mid-caps is on the order of 10–20%/yr. τ = 0.15
asserts a priori that ~95% of true drifts lie within ±0.30 of the risk-free
log-rate — wide enough to admit genuine compounders, tight enough that one
year of momentum cannot dominate.

Sensitivity (v1.1 engine re-run with `--tau 0.10` and `--tau 0.20`, full
results retained in the run log):

- Ranks 1–3 (IGI, CAMS, MSTC) and the bottom two (GRAVITA, HINDCOPPER) are
  invariant between τ = 0.10 and τ = 0.15; at τ = 0.20, HSCL (whose large
  positive $\hat\nu$ gains the most from a wider prior) overtakes MSTC for
  rank 3. IGI/CAMS and the AVOID block are invariant across all three τ.
- Maximum rank movement vs the τ = 0.15 base: 3 places (ECOS 13→10 at
  τ = 0.10 and 13→16 at τ = 0.20 — 6 across the full τ range — and
  UJJIVANSFB 16→13 at τ = 0.20); every other name moves ≤ 2.
- No verdict-tier boundary is crossed (the lexicographic sort makes tiers and
  conviction dominate; τ only reorders within (tier, conv) blocks).
- D-scores move by at most ±0.042 (ECOS, then RADIANTCMS ±0.035 — the two
  most deeply negative $\hat\nu$'s, hence the most prior-sensitive).

Conclusion: the ranking is robust to the prior width over the plausible
range; the residual τ-sensitivity is concentrated in the two extreme-$\hat\nu$
names, as it should be.

### S2.4 ALTIUS total-return carry

ALTIUS (Altius Telecom InvIT) distributes income; the *income-only*
distribution yield (return-of-capital excluded, since RoC mechanically lowers
the price and is already in the price series) is $\delta = 0.0605$.
Convention: **barrier probabilities use the PRICE process** $(\tilde\nu,
\hat\sigma)$ — barriers are price events; **EV payoffs add $\delta \times
(\text{holding horizon})$ to returns** (S7.4). The Kelly drift also adds
$\delta$ (S7.6), since carry is part of total expected return.

## S3. First-passage probabilities (reflection principle — exact)

### S3.1 Derivation

**Step 1 — driftless reflection.** For standard BM $W$ and level $\alpha>0$,
let $\tau_\alpha = \inf\{t: W_t = \alpha\}$ and $M_T = \max_{[0,T]} W$. By the
strong Markov property, after $\tau_\alpha$ the path $W_{\tau_\alpha + s} -
\alpha$ is a BM independent of the past, symmetric about 0. Reflecting the
post-hit segment maps paths with $\{M_T \ge \alpha,\ W_T \le w\}$ bijectively
and measure-preservingly onto paths with $\{W_T \ge 2\alpha - w\}$ (for $w \le
\alpha$):

$$P(M_T \ge \alpha,\ W_T \le w) = P(W_T \ge 2\alpha - w).$$

Differentiating in $w$: the joint "crossed and ended at $x$" density is the
Gaussian density reflected about $\alpha$,
$\varphi_{0,\sqrt T}(2\alpha - x)$ for $x \le \alpha$ (and the unreflected
$\varphi_{0,\sqrt T}(x)$ for $x > \alpha$, where crossing is implied).

**Step 2 — drift via Girsanov.** For $X_t = \nu t + \sigma W_t$, set $\theta =
\nu/\sigma$. Under $Q$ with $dQ/dP|_{\mathcal F_T} = \exp(-\theta W_T -
\tfrac{\theta^2}{2}T)$, the process $X$ is driftless. Converting back,
densities pick up the factor

$$\frac{dP}{dQ} = \exp\!\Big(\frac{\nu}{\sigma^2}X_T - \frac{\nu^2 T}{2\sigma^2}\Big),$$

which depends on the path only through $X_T$ — so the driftless joint
densities of step 1 (in $x = X_T$, with $\alpha \to a$, scale $\sigma\sqrt T$)
just get multiplied by it. Integrating over $x$:

$$P\big(\max_{[0,T]} X \ge a\big)
 = \underbrace{\int_a^{\infty}\! e^{\frac{\nu x}{\sigma^2}-\frac{\nu^2T}{2\sigma^2}}
   \tfrac{1}{\sigma\sqrt T}\varphi\big(\tfrac{x}{\sigma\sqrt T}\big)dx}_{\text{ended above }a}
 + \underbrace{\int_{-\infty}^{a}\! e^{\frac{\nu x}{\sigma^2}-\frac{\nu^2T}{2\sigma^2}}
   \tfrac{1}{\sigma\sqrt T}\varphi\big(\tfrac{2a-x}{\sigma\sqrt T}\big)dx}_{\text{crossed, came back}} .$$

First integral: completing the square,
$\frac{\nu x}{\sigma^2} - \frac{x^2}{2\sigma^2 T} - \frac{\nu^2 T}{2\sigma^2}
= -\frac{(x-\nu T)^2}{2\sigma^2 T}$, giving
$\Phi\big(\frac{\nu T - a}{\sigma\sqrt T}\big)$.
Second integral: substitute $y = 2a - x$; the exponent becomes
$\frac{2\nu a}{\sigma^2} - \frac{(y+\nu T)^2}{2\sigma^2 T}$, giving
$e^{2\nu a/\sigma^2}\,\Phi\big(\frac{-\nu T - a}{\sigma\sqrt T}\big)$.

### S3.2 Down barrier (eq. D)

By the symmetry $X \to -X$ ($\nu \to -\nu$, $a \to -b = |b|$), for
$b = \ln(E/G) < 0$:

$$\boxed{\;P\Big(\min_{[0,T]} X \le b\Big)
 = \Phi\!\Big(\frac{b-\nu T}{\sigma\sqrt T}\Big)
 + e^{2\nu b/\sigma^2}\,\Phi\!\Big(\frac{b+\nu T}{\sigma\sqrt T}\Big)\;}$$

### S3.3 Up barrier (eq. U)

For $a = \ln(H/G) > 0$:

$$\boxed{\;P\Big(\max_{[0,T]} X \ge a\Big)
 = \Phi\!\Big(\frac{-a+\nu T}{\sigma\sqrt T}\Big)
 + e^{2\nu a/\sigma^2}\,\Phi\!\Big(\frac{-a-\nu T}{\sigma\sqrt T}\Big)\;}$$

Edge cases: $G \le E \Rightarrow P_E = 1$ exactly; $G \ge H \Rightarrow P_H = 1$
exactly (barrier already touched; $\tau = 0$).

### S3.4 Overflow guard (documented bounds)

The reflection term $e^{c}\,\Phi(z)$ with $c = 2\nu b/\sigma^2$ can have $c
\sim 10^{14}$ as $\sigma \to 0^+$ while $\Phi(z)$ underflows. Each such term
is a *sub-probability mass*, so $c + \ln\Phi(z) \le 0$ mathematically. The
engine always evaluates the product in log-space as

$$\exp\big(\min(c + \mathrm{log\_ndtr}(z),\ 0)\big),$$

so overflow is impossible by construction and the clip at 0 only removes
floating-point noise; underflow returns a clean 0.0. (`scipy.special.log_ndtr`
is accurate for arbitrarily negative arguments.) Non-probability
exponentials (S6) use a generic clip at 700 ($e^{700} < \texttt{DBL\_MAX}$),
never binding for sane parameters. Final probabilities are clipped to $[0,1]$.

## S4. Truncated Laplace transform of the first-passage time

We need $L(r,T) = \mathbb E\big[e^{-r\tau}\,\mathbf 1\{\tau \le T\}\big]$ —
the *truncated* Laplace transform — both for exact discounting of the hit-H
payoff and for the discounted fill indicator of the limit order.

### S4.1 Derivation (complete the square in the FPT density)

The first-passage density to the up level $a>0$ (inverse Gaussian; obtained by
differentiating eq. U in $T$) is

$$f_\nu(t) = \frac{a}{\sigma\sqrt{2\pi}\,t^{3/2}}
  \exp\!\Big(-\frac{(a-\nu t)^2}{2\sigma^2 t}\Big), \qquad t>0 .$$

Multiply by $e^{-rt}$ and complete the square in the exponent:

$$-\frac{(a-\nu t)^2}{2\sigma^2 t} - rt
 = \frac{a\nu}{\sigma^2} - \frac{a^2}{2\sigma^2 t} - \frac{(\nu^2+2r\sigma^2)\,t}{2\sigma^2}
 = \frac{a(\nu-\gamma)}{\sigma^2} - \frac{(a-\gamma t)^2}{2\sigma^2 t},$$

with $\gamma := \sqrt{\nu^2 + 2r\sigma^2}$ (using $\frac{a^2}{2\sigma^2 t} +
\frac{\gamma^2 t}{2\sigma^2} = \frac{(a-\gamma t)^2}{2\sigma^2 t} +
\frac{a\gamma}{\sigma^2}$). Hence

$$e^{-rt} f_\nu(t) = e^{a(\nu-\gamma)/\sigma^2}\, f_\gamma(t),$$

i.e. discounting maps the FPT density onto the FPT density *with drift
$\gamma$*, up to a constant. Integrating over $[0,T]$ and applying eq. U with
drift $\gamma$:

$$\boxed{\;L_{up}(r,T)
 = e^{\frac{a(\nu-\gamma)}{\sigma^2}}\,\Phi\!\Big(\frac{\gamma T - a}{\sigma\sqrt T}\Big)
 + e^{\frac{a(\nu+\gamma)}{\sigma^2}}\,\Phi\!\Big(\frac{-\gamma T - a}{\sigma\sqrt T}\Big)\;}$$

Checks: $r=0 \Rightarrow \gamma = |\nu| \Rightarrow L = P(\tau\le T)$
(collapses to eq. U for either sign of ν); $T\to\infty \Rightarrow L \to
e^{a(\nu-\gamma)/\sigma^2}$, the classical untruncated transform. Bounds
$e^{-rT}P(\tau\le T) \le L \le P(\tau\le T)$ are verified numerically in the
selftests.

### S4.2 Down barrier (eq. L-D)

By the same $X \to -X$ symmetry, for $b<0$: $L_{down}(r,T) = L_{up}(r,T)$
evaluated at $(a,\nu) \to (-b, -\nu)$, equivalently

$$L_{down}(r,T)
 = e^{\frac{b(\nu+\gamma)}{\sigma^2}}\,\Phi\!\Big(\frac{b+\gamma T}{\sigma\sqrt T}\Big)
 + e^{\frac{b(\nu-\gamma)}{\sigma^2}}\,\Phi\!\Big(\frac{b-\gamma T}{\sigma\sqrt T}\Big).$$

Both terms are again discounted sub-probability masses → same log-space guard
(S3.4).

## S5. First-passage density and conditional mean hitting time

### S5.1 Density (down barrier)

$$f(t) = \frac{|b|}{\sigma\sqrt{2\pi}\,t^{3/2}}
 \exp\!\Big(-\frac{(b-\nu t)^2}{2\sigma^2 t}\Big),$$

with $f(0^+) = 0$ (the essential singularity of the exponential dominates
$t^{-3/2}$). Selftest 8 verifies $\int_0^T f = $ eq. D to $10^{-9}$ — a joint
check of the density and the reflection formula.

### S5.2 Conditional mean hitting time (deterministic quadrature)

$$\mathbb E[\tau_E \mid \tau_E \le T]
 = \frac{\int_0^T t\,f(t)\,dt}{\int_0^T f(t)\,dt},$$

computed by 512-node Gauss–Legendre on $[0,T]$ (nodes are interior, so the
removable singularity at 0 is never evaluated). Numerator and denominator use
the *same* rule, making the ratio robust to any common mass error; the result
is clipped into $[0,T]$. A closed form exists via $-\partial L/\partial r$ at
$r=0^+$ but is messier and numerically more delicate; deterministic quadrature
at $10^{-9}$-level accuracy (verified) is preferred. This quantity only sets
the *remaining horizon* after a fill (S7.2), so its precision requirement is
mild.

## S6. Terminal value conditional on not hitting H (closed form)

### S6.1 Absorbed density and partial lognormal moment

From the same reflection computation (S3.1), the sub-density of $X_T$ on the
no-hit event, for $x < a$, $m = \nu T$, $s = \sigma\sqrt T$:

$$p_{abs}(x) = \frac{1}{s}\varphi\Big(\frac{x-m}{s}\Big)
 - e^{2\nu a/\sigma^2}\,\frac{1}{s}\varphi\Big(\frac{x-2a-m}{s}\Big),$$

which integrates to $1 - P_H$ (selftest 11). Using the partial lognormal
moment (complete the square once more:
$x - \frac{(x-m)^2}{2s^2} = m + \frac{s^2}{2} - \frac{(x-m-s^2)^2}{2s^2}$):

$$\int_{-\infty}^{c} e^{x}\,\frac{1}{s}\varphi\Big(\frac{x-m}{s}\Big)dx
 = e^{m+s^2/2}\,\Phi\Big(\frac{c-m-s^2}{s}\Big),$$

we get the unnormalized no-hit expectation (eq. NH):

$$\mathbb E\big[e^{X_T}\mathbf 1\{\text{no hit}\}\big]
 = \underbrace{e^{m+\frac{s^2}{2}}\Phi\Big(\frac{a-m-s^2}{s}\Big)}_{I_1}
 - \underbrace{e^{\frac{2\nu a}{\sigma^2}+2a+m+\frac{s^2}{2}}\Phi\Big(\frac{-a-m-s^2}{s}\Big)}_{I_2},$$

and $\mathbb E[G_T/G \mid \text{no hit}] = (I_1 - I_2)/(1-P_H)$. Implemented in
closed form; cross-checked against 512-node Gauss–Legendre on log-price over
$[m-14s,\ a]$ in selftest 10 (agreement $<10^{-9}$). The engine consumes the
**unnormalized** $I_1 - I_2$ directly in the NPVs (S7.1, S7.2) — no division
by $1-P_H$ ever occurs, so no degeneracy guard is needed; the normalized
conditional form above is exposition only.

## S7. Decision values (T = 1y, discount at r_f)

### S7.0 Valuation baseline (normative)

Every EV in this section is a **strict NPV against cash held at $r_f$**: the
unit stake is paid at $t = 0$ and deducted at its $t=0$ present value ($=1$);
every inflow is discounted at $r_f$ from the moment it occurs; capital not in
the stock sits in cash earning $r_f$, whose NPV is exactly $0$. Both legs
(S7.1, S7.2) are valued on this single baseline, so $EV_{now}$, $EV_{wait}$,
URGENCY and D_SCORE are mutually comparable, and a cash-equivalent asset —
$\mu_{total} = \tilde\nu + \hat\sigma^2/2 = r_f$ — scores **exactly 0 on
every leg** (martingale identity in S7.1; selftests 12–13). This makes the EV
columns sign-coherent with Kelly: $f^* \le 0 \iff \mu_{total} \le r_f
\iff EV_{now} \lesssim 0$.

**v1.0 → v1.1 correction (documented).** v1.0 computed
$EV_{now} = \mathbb E[e^{-r_f\tau_{exit}}(R - 1)]$ — a *profit* with the unit
stake deducted at **exit-time** PV although the stake is paid at $t=0$. That
is not an NPV: it overstated the buy-now leg by
$1 - \big(L_{up} + (1-P_H)e^{-r_f T}\big) \approx 2.5$–$6.7$ pts per name in
this batch, and under it a cash-equivalent asset scored $+6.7\%$ — while the
wait leg's no-fill branch simultaneously valued cash at $0$. Two different
baselines inside one $\max(\cdot,\cdot)$ made urgency structurally biased
toward "buy now". Smoking gun: RADIANTCMS had $\mu_{total} = 0.0639 < r_f =
0.0695$, hence Kelly $= 0$ ("do not own"), yet v1.0 reported $EV_{now} =
+0.060$ and urgency $+0.053$ "buy now". v1.1 removes the incoherence at the
root: both legs are strict NPVs (and RADIANTCMS's $EV_{now}$ is now $-0.005$,
consistent with its Kelly).

### S7.1 EV_now — buy at G, take profit at H, else hold to T

$$EV_{now} \;=\; \mathbb E\big[R\,e^{-r_f\tau_{exit}}\big] - 1
\;=\; \frac{H}{G}\,L_{up}(r_f,T)
 \;+\; \mathbb E\big[e^{X_T}\mathbf 1\{\text{no hit}\}\big]\,e^{-r_f T}
 \;-\; 1,$$

where the exit is at $\tau_H$ with $R = H/G$ on the hit branch and at $T$
with $R = G_T/G$ otherwise. The no-hit branch uses the **unnormalized**
absorbed-density expectation $I_1 - I_2$ (eq. NH, S6.1) directly — no
division by $1 - P_H$, hence no degeneracy guard.

**Hit-branch discounting (documented per spec):** the menu form is
$P_H\,(H/G)\,DF_H$. We take $DF_H = L_{up}(r_f,T)/P_H$, the **exact**
expected discount conditional on hitting:
$(H/G)\,L_{up} = \mathbb E[(H/G)\,e^{-r_f\tau_H}\mathbf 1\{\tau_H\le T\}]$
with no approximation. This dominates both menu alternatives:
$e^{-r_f T}$ is too harsh (hits happen before $T$), and
$e^{-r_f\mathbb E[\tau|hit]}$ overstates the discount factor by Jensen
($e^{-r_f\tau}$ convex ⇒ $\mathbb E[e^{-r_f\tau}|hit] \ge
e^{-r_f\mathbb E[\tau|hit]}$ — i.e. that approximation errs *optimistic*).
Since S4 gives $L$ in closed form anyway, exactness is free.

**Coherence identity (closed-form anchor for S7.0, selftest 12):** for
$\nu = r_f - \sigma^2/2$ (i.e. $\mu_{total} = r_f$), $e^{-r_f t}G_t/G_0$ is a
martingale; optional stopping at $\tau_H \wedge T$ gives
$\frac{H}{G}L_{up} + \mathbb E[e^{X_T}\mathbf 1\{\text{no hit}\}]e^{-r_fT}
= 1$ **exactly**, so $EV_{now} = 0$: buying a cash-equivalent asset has zero
NPV, for any barrier and horizon.

Edge case $G \ge H$: $\tau_{exit} = 0$, $EV_{now} = H/G - 1 \le 0$ —
numerically identical to v1.0 (holds for ATLANTAELE and HINDCOPPER in this
batch).

### S7.2 EV_wait — resting limit order at E

$$EV_{wait} = L_{down}(r_f,T)\cdot C_E,$$

where $L_{down}$ is the truncated Laplace transform of $\tau_E$ (S4.2) — the
exact discounted fill indicator $\mathbb E[e^{-r_f\tau_E}\mathbf 1\{\tau_E\le
T\}]$, *not* the approximation $q_E\,e^{-r_f\mathbb E[\tau_E|hit]}$ (which
would again be biased optimistic by Jensen) — and $C_E$ is the strict NPV,
**at the fill**, of a unit stake bought at $E$: *the same valuation function
as $EV_{now}$* (S7.1), evaluated at entry price $E$ and horizon $T_{rem}$,

$$C_E = \frac{H}{E}\,L'_{up}(r_f,T_{rem})
 + \mathbb E\big[e^{X'_{T_{rem}}}\mathbf 1\{\text{no hit from }E\}\big]
   \,e^{-r_f T_{rem}} - 1
 \;\;(+\;\delta\,T_{rem}\,e^{-r_f T_{rem}}\ \text{carry, S7.4}),$$

with up barrier $a' = \ln(H/E)$, the same $(\tilde\nu,\hat\sigma)$, and

$$T_{rem} = \max\big(T - \mathbb E[\tau_E \mid \tau_E \le T],\ 0\big)$$

from S5.2. The implementation shares one function (`npv_buy_hold`) between
the two legs, so the now/wait symmetry holds **by construction** (selftest
14). The no-fill branch is worth $0$ — under the S7.0 baseline this is now
*exact*, not conservative: unfilled capital sits in cash at $r_f$ and cash
has zero NPV. $C_E$ (hence $EV_{wait}$) **can be negative**: a fill into a
position whose NPV from $E$ is below cash is a cost, not a zero
(near-barrier names with weak conditional drift; RADIANTCMS in this batch).

**Approximations, with direction:**
(i) *static policy / no-chase*: the order is never canceled, never converted
to a market buy, and not re-decided at $T$. This restricts the policy *set*,
not the valuation — given the policy, the unfilled branch (cash) is valued
exactly (S7.0).
(ii) *deterministic remaining clock*: the exact continuation would integrate
the post-fill NPV over the fill-time density; we evaluate it at the
conditional mean fill time. The post-fill NPV is nonlinear in remaining
time, so the Jensen direction is regime-dependent; the error is second-order
because the NPV is smooth in $T_{rem}$ and the fill-time distribution is
concentrated for the barriers in this batch.

**v1.0 → v1.1 correction (documented).** v1.0 used
$C_E = q\,(H/E - 1)$, which contained **two further deviations absent from
the v1.0 approximation list**: (a) the hit payoff was undiscounted over the
post-fill interval ("all time value carried by $L_{down}$" — mildly
optimistic), and (b) the filled-but-no-hit branch was **marked at cost** —
the position was implicitly worth exactly $E$ at the horizon instead of the
absorbed-density conditional value the now leg uses (S6.1). Deviation (b)
has *name-dependent sign*: it understated $EV_{wait}$ where the drift is
positive and $H$ distant (MSTC $-0.040$, NORTHARC $-0.048$) and overstated
it for near-barrier names whose no-hit conditional mean from $E$ is $< 1$
(SHARDA $+0.056$, PTC $+0.038$) — so the implied "the wait leg is
conservative" framing was wrong. v1.1 removes both deviations by valuing the
post-fill position with the full S7.1 NPV; neither is approximated any more.

If $P_E < 10^{-300}$ the wait leg is exactly 0.

### S7.3 Urgency, D-score

$$\text{URGENCY} = EV_{now} - EV_{wait}, \qquad
 \text{D\_SCORE} = V^* = \max(EV_{now},\ EV_{wait})$$

(the value of the optimal policy in the two-action decision set
{buy now, rest a limit at E}). Both EVs are NPVs on the common S7.0
baseline, so URGENCY is a like-for-like difference, and D_SCORE **can be
negative** — meaning cash dominates *both* actions (RADIANTCMS, and the
$H < G$ names on the now leg). The implicit third action "do nothing"
(NPV $= 0$) is deliberately *not* folded into the max: a negative $V^*$ is
information ("touch nothing here"), and within-block ordering still ranks a
negative $V^*$ below any positive one. Urgency within $\pm 0.01$ of zero
reads "indifferent" (S11.4).

### S7.4 ALTIUS carry in payoffs

$EV_{now} \mathrel{+}= \delta\,T\,e^{-r_f T}$ (income over the hold, PV taken
at the horizon — conservative since distributions arrive quarterly, earlier);
$C_E \mathrel{+}= \delta\,T_{rem}\,e^{-r_f T_{rem}}$ (income from fill to
horizon, PV at the end of the post-fill window — v1.1 discounts this term,
symmetric with the now leg; v1.0 left it undiscounted). We credit the
full-horizon carry irrespective of branch: on the hit branch the position
ends at $\tau_H < T$ (carry overstated by $\delta(T-\tau_H)$), while
discounting all carry at the end of the window understates its PV; both
corrections are second-order ($\lesssim 1\%$ of the position) with opposite
signs. Documented judgement call.

### S7.5 FOREVER convention

$H = \text{null}$ (IGI, CAMS): never sell, so there is no upper barrier and
no EV comparison — the only decision-relevant event is *whether the
accumulation price arrives*. Convention: $\text{D\_SCORE} = P_E =
P(\min_{[0,T]} X \le b)$; `P_H`, `EV_now`, `EV_wait`, `urgency` are null.
D-scores of FOREVER names (probabilities) and of barrier names (expected
returns) are *not* commensurable — the lexicographic rank (S7.7) never
compares them across tiers, by construction.

### S7.6 Kelly / Merton fraction

Maximizing expected log-growth with fraction $f$ in the GBM asset and $1-f$
at $r_f$: $g(f) = r_f + f(\mu - r_f) - \tfrac12 f^2\sigma^2$, so
$f^* = (\mu_{total} - r_f)/\hat\sigma^2$ with
$\mu_{total} = \tilde\nu + \hat\sigma^2/2$ ($+\ \delta$ for ALTIUS).
Reported: **half-Kelly** $f^*/2$, floored at 0, capped at 25%. For AVOID
names the number is reported but flagged `kelly_not_actionable`.

### S7.7 Final rank

Lexicographic sort key:
$(\text{tier}[\text{FOREVER}=0,\ \text{COMPOUND}=1,\ \text{WATCH}=2,\ \text{AVOID}=3],\ -\text{conv},\ -\text{D\_SCORE})$,
with ticker as a deterministic last-resort tiebreaker (never binds in this
batch). Ranks 1..20.

## S8. Numerics & determinism

1. **Log-space products** for every $e^c\,\Phi(z)$ term: S3.4. Clip bounds:
   probability-mass terms at $\le 0$ in the log; generic exponentials at
   $\le 700$.
2. **Quadrature**: single fixed 512-node Gauss–Legendre rule
   (`numpy.polynomial.legendre.leggauss`), affinely mapped — deterministic,
   no adaptivity, no randomness.
3. **Determinism**: pure function of the three JSONs; floats rounded to 10
   decimals before canonical serialization (`sort_keys`, fixed separators);
   two runs are byte-identical (sha256-asserted, selftest 7, and re-asserted
   at the shell level on the production run).
4. $G$ := `last_close` from the price file (matches the planner's `G_expect`
   within 1.2% on all 20 names; verified at build time). CAMS's
   `split_1to5_dec2025` flag was checked: max $|r_i| = 0.087$, no
   $\ln 5 \approx 1.61$ jump ⇒ closes are split-adjusted.

## S9. Selftests (all must pass before results are emitted)

| # | check | closed-form anchor |
|---|---|---|
| 1 | $\nu=0$: $P_{down}(b) = P_{up}(-b)$ | symmetry of driftless BM (9 parameter pairs, tol $10^{-14}$) |
| 2 | $E=G \Rightarrow P_E = 1.0$ exactly | guard + continuity as $b\to 0^-$ |
| 3 | $\sigma\to 0^+$, $\nu<0$: $P_E\to 1$ iff $|\nu|T \ge |b|$, else $\to 0$ | deterministic path $X_t = \nu t$ |
| 4 | $T\to\infty$, $\nu>0$: $P_E \to e^{2\nu b/\sigma^2}$ | classical ruin probability |
| 5 | $P_E$ ↑ in σ ($G>E$, ν≥0), ↓ in ν | 25-point grids, strict monotonicity |
| 6 | $P_H \to 1$ as $G \to H^-$ | $a\to 0^+$ limit + exact guard |
| 7 | determinism | full pipeline twice from disk, sha256 equality |
| 8–11 | extras | quadrature of $f$, of $e^{-rt}f$, of the absorbed density, and of $e^x p_{abs}(x)$ reproduce eqs. D, L-D, $1-P_H$, NH to $10^{-9}$; $e^{-rT}P \le L \le P$ |
| 12 | $\mu_{total}=r_f \Rightarrow \frac HG L_{up} + \mathbb E[e^X\mathbf 1\{\text{no hit}\}]e^{-r_fT} = 1$ | optional stopping of the martingale $e^{-r_ft}G_t/G_0$ — strict-NPV baseline anchor, S7.0/S7.1 (3 $(a,\sigma)$ pairs, tol $10^{-10}$) |
| 13 | cash-equivalent name through `decision_values`: $EV_{now} = EV_{wait} = \text{urgency} = 0$ | S7.0 baseline coherence end-to-end across both legs (tol $10^{-10}$) |
| 14 | $EV_{wait} = L_E \cdot$ (S7.1 NPV at $(E,\ T_{rem})$), recomputed independently | now/wait symmetry of S7.2 (tol $10^{-14}$) |

**Boundary note on check 3:** at the exact knife-edge $|\nu|T = |b|$ the
$\sigma\to 0^+$ limit is $\tfrac12$, not 1 (the deterministic path touches the
barrier precisely at $T$, and $P(W_T \le 0) = \tfrac12$ survives the limit).
The selftest therefore probes strictly off the measure-zero boundary
($|\nu|T = 2|b|$ and $|\nu|T = 0.4|b|$), as any correct test of this limit
must.

Run: `.venv/bin/python data/scripts/30_d_engine.py --selftest` → 37/37 PASS
(exit 0); normal runs re-execute the full battery and refuse to emit on any
failure.

## S10. Parameter table

| parameter | value | source / rationale |
|---|---|---|
| $r_f$ | 0.0695 | India 10y G-sec close, 5 Jun 2026 (market_params.json) |
| $T$ | 1.0 y | spec |
| trading days | 252 | convention |
| $\tau$ (prior sd of ν) | 0.15 (sens. 0.10 / 0.20) | S2.3 |
| $\nu_0$ | $\ln(1.0695) = 0.067191$ | no excess return prior |
| $\delta$ (ALTIUS) | 0.0605 | income-only InvIT distribution yield, RoC excluded |
| quadrature | Gauss–Legendre, 512 nodes | S8.2 |
| exp clip (prob. terms / generic) | 0 / 700 (log-space) | S3.4 |
| $G$ | last adjusted close per name | S8.4 |
| Kelly report | $f^*/2$, clipped to $[0, 0.25]$ | S7.6 |

## S11. Assumptions & limitations

1. **GBM with constant (ν, σ).** Daily small-cap returns are fat-tailed and
   vol clusters; jump risk makes true barrier-hit probabilities higher than
   GBM implies, especially for the down barrier on thin names (ECOS is
   T2T-flagged). Treat $P_E$, $P_H$ as smooth approximations, not gospel.
2. **Continuous monitoring.** Barriers are checked continuously in the model;
   real fills happen on discrete prints. Continuous monitoring *overstates*
   both $P_E$ and $P_H$ slightly (Broadie–Glasserman–Kou correction
   $\approx e^{\pm 0.5826\sigma\sqrt{\Delta t}}$ on the barrier, ~2–3% of
   barrier level at daily monitoring) — direction is symmetric across the
   buy/wait comparison, so the *ranking* is barely affected.
3. **One year of data.** The drift is dominated by the prior (w ∈ [0.04,
   0.35]) — by design. The sample σ̂ is treated as known; its rel. SE is
   $\approx 1/\sqrt{2n} \approx 4.5\%$, second-order for the outputs.
4. **EV_wait approximations** as itemized in S7.2: the static no-chase
   policy (a restriction of the action set — the *valuation* of the unfilled
   branch is exact under S7.0) and the deterministic remaining clock
   (second-order, regime-dependent sign). The two v1.0-era deviations —
   undiscounted hit payoff and the filled-but-no-hit branch marked at cost —
   were removed in v1.1 (S7.2); the wait leg no longer carries any known
   bias of name-dependent sign. Urgency values within ±0.01 of zero should
   still be read as "indifferent".
5. **Verdict/conviction are exogenous** (from the qualitative process); the
   engine only orders within (tier, conv) blocks. D-scores are not comparable
   across the FOREVER/barrier divide (S7.5).
6. **No position sizing interaction**: Kelly is per-name, ignoring
   cross-correlations; half-Kelly + 25% cap is the crude guard.
7. ATLANTAELE has 0.68y of history (`SHORT_HISTORY` flag) — its σ̂ = 0.59 and
   w = 0.04 mean its row is nearly pure prior; both it and HINDCOPPER carry
   $H < G$, so their $EV_{now}$ is mechanically negative (already above
   target; the engine correctly scores "do not buy now").

## S12. Results snapshot (v1.1, τ = 0.15, as-of 2026-06-10 inputs)

Output: `extracted/dengine/d_engine_results.json`,
sha256 `d8d743f7b36a0428a565bd5b3854ea64ff0bfda967c04dc6120a777d1d749cc6`
(byte-identical across repeated runs; selftest 37/37). Top of book: IGI
(FOREVER, conv 4, $P_E = 0.613$), CAMS (FOREVER, conv 3, $P_E = 0.553$) —
unchanged, the FOREVER convention has no EV legs. WATCH conv-3 block: MSTC
($V^* = 0.081$, buy-now), HSCL ($V^* = 0.065$, buy-now), AJAX, PTC, IKS.
Under the corrected baselines **no conv-3 limit order strictly dominates
buying now any more**: v1.0's headline "PTC is the only conv-3 name where
the limit order dominates" was partly an artifact of the mark-at-cost
omission (S7.2) — PTC's wait leg drops from $0.112$ to $0.029$ vs
$EV_{now} = 0.034$, urgency $+0.005$, i.e. *indifferent* within the ±0.01
band. SHARDA still leads the conv-2 block, but via $EV_{now} = 0.113$
rather than v1.0's inflated wait leg ($0.197$, of which $\approx 0.056$ was
the mark-at-cost overstatement). RADIANTCMS now scores $EV_{now} = -0.005$,
$V^* = -0.003 < 0$ — cash dominates both actions, coherent with its
Kelly $= 0$ (the v1.0 incoherence that motivated the S7.0 baseline).
Bottom: GRAVITA and HINDCOPPER (AVOID tier regardless of D-score, Kelly
flagged not-actionable). v1.0 → v1.1 EV level shift: $EV_{now}$ falls by
$1-(L_{up}+(1-P_H)e^{-r_fT}) \in [0.025, 0.067]$ per name (S7.0); within
(tier, conv) blocks the only rank moves are HSCL↑AJAX↑ / PTC↓ (conv-3),
QPOWER/ALTIUS↑ NORTHARC/TINNA↓ (conv-2 mid-table), and the
ATLANTAELE/RADIANTCMS swap at 17/18.
