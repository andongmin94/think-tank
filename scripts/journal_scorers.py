"""Re-evaluate the same threshold decisions with fitted linear and ensemble predictors."""
import warnings

import journal_frontier as ranks
import journal_regret as regret
import journal_thresholds as alg
import journal_transfer
from journal_values import require


def validate(cfg, extra, data):
    require(set(extra) == {"scorers","alpha","trees","leaf","seed","limit","material"}
            and extra["scorers"] == ["Logistic","Forest"] and cfg["ranges"]
            and all(type(extra[k]) is int and extra[k] > 0 for k in ("trees","leaf","seed","limit"))
            and 0 < extra["alpha"] and 0 < extra["material"] < 1,
            "Specify the two fitted score families, regularization, seed, iterations and downside threshold")


def evaluate(estimator, train, valid, test, intervals):
    from sklearn.exceptions import ConvergenceWarning
    x, y = zip(*train,strict=True)
    with warnings.catch_warnings():
        warnings.simplefilter("error",ConvergenceWarning)
        estimator.fit(x,y)
    def score(rows):
        a,b = zip(*rows,strict=True)
        values = estimator.predict_proba(a)[:,1].tolist()
        require(all(0 <= v <= 1 for v in values), "Invalid held score")
        pairs = list(zip(values,b,strict=True))
        points = alg.sweep(pairs)
        groups = ranks.by_class(pairs,lambda v:v)
        require(points == ranks.candidates(groups), "Class-rank enumeration disagrees with threshold sweep")
        return groups, points
    validation, points = score(valid)
    decisions = [regret.decide(points,limits) for limits in intervals]
    held, options = score(test)
    hull = regret.envelope(options)
    for i,(cuts,limits) in enumerate(zip(decisions,intervals,strict=True)):
        cells = [ranks.cell(held,t) for t in cuts]
        yield dict(interval=i, test=cells, candidates=len(points),
                   validation=[ranks.cell(validation,t) for t in cuts],
                   oracle=[list(c) for c in alg.endpoints(options,limits)],
                   loss=[list(regret.continuous(c,hull,limits)) for c in cells])


def collect(cfg, extra, previous, files, observations):
    import numpy
    import scipy
    import sklearn
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from threadpoolctl import threadpool_limits
    validate(cfg, extra, files)
    rows = []
    source = previous["config"], previous["followup"]["settings"]
    recorded = previous["observations"]["panels"], previous["followup"]["observations"]
    with threadpool_limits(limits=1):
        for phase,datasets in enumerate((source[0]["datasets"],cfg["additional"])):
            for spec,old in zip(datasets,recorded[phase],strict=True):
                loader = journal_transfer.dataset if phase else alg.read_dataset
                raw, sample = loader(files[spec["file"]].parent,spec)
                require(sample == old["sample"] and spec["name"] == old["name"], "The cohort changed")
                for seed,train,valid,test in alg.partitions(raw,spec["block"],source[phase]["seeds"]):
                    models = [
                        make_pipeline(StandardScaler(), LogisticRegression(alpha=extra["alpha"],
                                      max_iter=extra["limit"], solver="lbfgs")),
                        RandomForestClassifier(n_estimators=extra["trees"], min_samples_leaf=extra["leaf"],
                                               max_features="sqrt", random_state=extra["seed"], n_jobs=1)]
                    for name,estimator in zip(extra["scorers"],models,strict=True):
                        for row in evaluate(estimator, train, valid, test, cfg["ranges"]):
                            rows.append(dict(panel=phase,name=spec["name"],split=seed,scorer=name,**row))
    return dict(numpy=numpy.__version__,scipy=scipy.__version__,sklearn=sklearn.__version__,rows=rows)
