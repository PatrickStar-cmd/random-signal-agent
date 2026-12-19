"""Sequential search on a finite set of executable parameter combinations."""
import math

import numpy as np
from scipy.special import ndtr


def _bayes(x, y, candidates):
    """Unit-variance Gaussian process, squared exponential kernel, expected improvement."""
    def kernel(a,b):
        return np.exp(-.5 * np.sum((a[:,None]-b[None,:])**2, axis=-1) / .35**2)

    scores = (y-y.mean())/max(y.std(), 1e-8)
    factor = np.linalg.cholesky(kernel(x,x) + 1e-6*np.eye(len(x)))
    cross = np.linalg.solve(factor, kernel(x,candidates))
    mean = cross.T @ np.linalg.solve(factor, scores)
    sigma = np.sqrt(np.maximum(1-np.sum(cross**2,axis=0),1e-12))
    improvement = mean - scores.max() - .01
    z = improvement/sigma
    expected = improvement*ndtr(z) + sigma*np.exp(-.5*z*z)/math.sqrt(2*math.pi)
    return int(np.argmax(expected))


def _breed(x, y, rng, front):
    # Retain the best parents. For Pareto search, preserve the full measured front.
    candidates = np.array(front) if len(front)>=2 else np.argsort(-y)[:max(2,(len(y)+1)//2)]
    a,b = x[rng.choice(candidates,size=2,replace=False)]
    child = np.where(rng.random(len(a)) < .5, a, b)
    j = rng.integers(len(child))
    child[j] += rng.normal(0,.32)
    return np.clip(child,0,1)


def search(grid, origin, method, seed, budget, rows):
    """Yield unique grid indices. The caller appends one measured row before resuming."""
    rng = np.random.default_rng(seed)
    points = np.asarray(grid,dtype=float)
    scale = np.maximum(points.max(axis=0),1)
    points /= scale
    center = np.asarray(origin)/scale
    chosen = []
    available = np.ones(len(points),dtype=bool)
    swarm_size = min(4,max(2,budget//3))
    velocity = rng.uniform(-.25,.25,(swarm_size,points.shape[1]))
    for n in range(budget):
        ids = np.flatnonzero(available)
        pool = points[ids]
        measured = points[chosen]
        scores = np.array([r['score'] for r in rows])
        if not n:
            target = center
        elif n < (swarm_size if method=='pso' else 3):
            # Spread the initial designs apart before fitting or evolving them.
            distances = np.sum((pool[:,None]-measured[None,:])**2,axis=-1)
            target = pool[np.argmax(distances.min(axis=1))]
        elif method=='bayes':
            target = pool[_bayes(measured,scores,pool)]
        elif method=='pso':
            j = n%swarm_size
            history = np.arange(j,n,swarm_size)
            position = measured[history[-1]]
            local = measured[history[np.argmax(scores[history])]]
            global_best = measured[np.argmax(scores)]
            r1,r2 = rng.random((2,len(position)))
            velocity[j] = .65*velocity[j]+1.45*r1*(local-position)+1.45*r2*(global_best-position)
            target = np.clip(position+velocity[j],0,1)
        else:
            front = [i for i,r in enumerate(rows) if r['pareto']] if method=='pareto' else []
            target = _breed(measured,scores,rng,front)
        selected = int(ids[np.argmin(np.sum((pool-target)**2,axis=1))])
        chosen.append(selected)
        available[selected] = False
        yield selected
