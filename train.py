"""Run only when retraining. Serving the model needs no ML packages."""

import csv, json
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from classifier import ROOT, features, normalize, predict, weights


def read(split):
    with (ROOT / "data" / f"{split}.csv").open(encoding="utf-8-sig") as fp:
        return list(csv.DictReader(fp))


if __name__ == "__main__":
    rows = read("train")
    x = [r["text"] for r in rows]
    y = [r["topic"] for r in rows]
    assert len(set(map(normalize, x))) == len(x)
    assert not set(map(normalize, x)).intersection(
        normalize(r["text"]) for r in read("challenge")
    )
    vec = TfidfVectorizer(analyzer=features)
    X = vec.fit_transform(x)
    clf = LogisticRegression(C=6, max_iter=1000, class_weight="balanced").fit(X, y)
    names = vec.get_feature_names_out()
    model = dict(
        labels=clf.classes_.tolist(),
        bias=clf.intercept_.tolist(),
        idf=dict(zip(names, vec.idf_.tolist())),
        coef=dict(zip(names, clf.coef_.T.tolist())),
    )
    (ROOT / "model.json").write_text(
        json.dumps(model, separators=(",", ":")), encoding="utf-8"
    )
    weights.cache_clear()
    np.testing.assert_allclose(
        [list(predict(t).values()) for t in x], clf.predict_proba(X), atol=1e-9
    )
    print(
        f"Exported {len(names)} features from {len(rows)} turns. Inference parity passed."
    )
