"""Tiny offline inference engine for exported multinomial logistic regression."""

import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STOP = set(
    "i me my he him her she they them their his our a an the it is am are was do on have has be to at from by and for in of with can you want wants asked asking says said should someone says told this that there need got just will would what how why please".split()
)


def normalize(text):
    s = text[:700].lower().replace("’", "'")
    s = re.sub(r"[^a-z0-9']+", " ", s).strip()
    return re.sub(r"\bo *t *p\b|\bone time (?:pass ?word|passcode)\b", "otp", s)


def features(s):
    words = [w for w in normalize(s).split() if w not in STOP and not w.isdigit()]
    return words + [x + " " + y for x, y in zip(words, words[1:])]


@lru_cache(maxsize=1)
def weights():
    return json.loads((ROOT / "model.json").read_text(encoding="utf-8"))


def predict(text):
    m = weights()
    counts = Counter(features(text))
    x = {k: n * m["idf"][k] for k, n in counts.items() if k in m["idf"]}
    norm = math.sqrt(sum(t * t for t in x.values())) or 1.0
    scores = list(m["bias"])
    for k, v in x.items():
        for j, w in enumerate(m["coef"][k]):
            scores[j] += w * v / norm
    exps = [math.exp(s - max(scores)) for s in scores]
    total = sum(exps)
    return {k: v / total for k, v in zip(m["labels"], exps)}
