"""Firth penalised logistic regression (Firth, 1993), plain numpy.

Maximises  l(b) + 0.5 * ln det I(b),  where l is the usual log-likelihood and
I(b) = X' W X is the Fisher information (W = diag(p(1-p))).
The penalty shrinks estimates towards zero just enough to remove the
small-sample bias and keeps them finite when events are rare or separated.

Newton step with the modified score (Heinze & Schemper, 2002):
    U*(b) = X' (y - p + h (0.5 - p)),   h = diagonal of the hat matrix
    W^1/2 X (X'WX)^-1 X' W^1/2
"""
import numpy as np


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-z))


def firth_logit(X, y, max_iter=100, tol=1e-8):
    """X: (n, k) with a column of ones for the intercept. Returns coefficient vector."""
    X = np.asarray(X, float)
    y = np.asarray(y, float)
    b = np.zeros(X.shape[1])

    def pen_loglik(b):
        p = _sigmoid(X @ b)
        p = np.clip(p, 1e-12, 1 - 1e-12)
        info = X.T @ (X * (p * (1 - p))[:, None])
        return np.sum(y * np.log(p) + (1 - y) * np.log(1 - p)) + 0.5 * np.linalg.slogdet(info)[1]

    for _ in range(max_iter):
        p = _sigmoid(X @ b)
        w = p * (1 - p)
        info = X.T @ (X * w[:, None])
        inv = np.linalg.inv(info)
        h = np.einsum("ij,jk,ik->i", X, inv, X) * w
        score = X.T @ (y - p + h * (0.5 - p))
        step = inv @ score
        # step halving keeps the penalised likelihood increasing
        old = pen_loglik(b)
        t = 1.0
        while pen_loglik(b + t * step) < old - 1e-12 and t > 1e-6:
            t /= 2
        b = b + t * step
        if np.max(np.abs(t * step)) < tol:
            break
    return b


def predict(b, X):
    return _sigmoid(np.asarray(X, float) @ b)


if __name__ == "__main__":
    # Self-checks.
    # 1) Intercept only: Firth's estimate is the logit of (events + 0.5) / (n + 1).
    y = np.array([1, 0, 0, 0, 0, 0, 0, 0, 0, 0])
    b = firth_logit(np.ones((10, 1)), y)
    assert abs(_sigmoid(b[0]) - 1.5 / 11) < 1e-6, _sigmoid(b[0])
    # 2) Perfect separation: plain ML diverges, Firth stays finite.
    x = np.array([0, 1, 2, 3, 4, 5, 6, 7.0])
    y = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    b = firth_logit(np.column_stack([np.ones(8), x]), y)
    assert np.all(np.isfinite(b)) and b[1] > 0, b
    # 3) Large sample: Firth is close to the true coefficients.
    rng = np.random.default_rng(0)
    x = rng.normal(size=20000)
    y = (rng.random(20000) < _sigmoid(-1 + 0.8 * x)).astype(float)
    b = firth_logit(np.column_stack([np.ones_like(x), x]), y)
    assert abs(b[0] + 1) < 0.05 and abs(b[1] - 0.8) < 0.05, b
    print("firth.py self-checks passed")
