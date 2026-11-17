"""Function-word style distance (Burrows' Delta).

Function words (the, of, and, to...) carry style and little topic, so the score is steady across
subjects and small corpora. REPORTED ONLY: it never changes a verdict until it has been shown to
separate the author's held-out posts from other writers' and AI-assisted posts on the same corpus.
"""
import math
import re
import statistics

FUNCTION_WORDS = """the of and to a in that is was he for it with as his on be at by i this had not are but from or have an they which
one you were her all she there would their we him been has when who will more no if out so said what up its about into than them can only other new
some could time these two may then do first any my now such like our over man me even most made after also did many before must through back years
where much your way well down should because each just those people how too little state good very make world still own see men work long get here
between both life being under never day same another know while last might us great old year off come since against go came right used take three
does let put end why again off every again whether within without upon around among across""".split()
FUNCTION_WORDS = sorted(set(FUNCTION_WORDS))
CHUNK = 400
MIN_WORDS = 150
_TOK = re.compile(r"[a-z’']+")


def _words(text: str) -> list:
    return _TOK.findall(text.lower().replace("’", "'"))


def _vector(words: list) -> list:
    n = max(len(words), 1)
    counts = {}
    for w in words:
        if w in counts or w in _SET:
            counts[w] = counts.get(w, 0) + 1
    return [counts.get(f, 0) / n for f in FUNCTION_WORDS]


_SET = set(FUNCTION_WORDS)


LENGTHS = (150, 250, 400)


def fit(texts: list) -> dict:
    """texts: the author's training texts in a fixed order. Returns a small JSON-able model, or {} if too little text.

    Short texts vary more than long ones, so the 'normal range' is measured at three lengths
    (150, 250 and 400 words) from windows of the author's own text, and a draft is compared with
    the range for its own length.
    """
    stream = [w for t in texts for w in _words(t)]
    chunks = [stream[i:i + CHUNK] for i in range(0, len(stream) - CHUNK + 1, CHUNK)]
    if len(chunks) < 8:
        return {}
    vecs = [_vector(c) for c in chunks]
    mean = [statistics.fmean(col) for col in zip(*vecs)]
    sd = [max(statistics.pstdev(col), 1e-4) for col in zip(*vecs)]
    calib = {}
    for L in LENGTHS:
        ds = sorted(_delta(_vector(stream[i:i + L]), mean, sd) for i in range(0, len(stream) - L + 1, max(L // 2, 1)))
        calib[str(L)] = {"median": round(statistics.median(ds), 3), "p90": round(ds[int(0.9 * (len(ds) - 1))], 3), "n": len(ds)}
    return {"words": FUNCTION_WORDS, "mean": [round(x, 6) for x in mean], "sd": [round(x, 6) for x in sd], "train_chunks": len(chunks), "calib": calib,
            "train_median": calib["400"]["median"], "train_p90": calib["400"]["p90"]}


def _range_for(model: dict, n: int) -> dict:
    cal = model.get("calib")
    if not cal:  # a model saved by the first version
        return {"median": model["train_median"], "p90": model["train_p90"]}
    pts = sorted((int(k), v) for k, v in cal.items())
    if n <= pts[0][0]:
        return pts[0][1]
    if n >= pts[-1][0]:
        return pts[-1][1]
    for (l0, v0), (l1, v1) in zip(pts, pts[1:]):
        if l0 <= n <= l1:
            f = (n - l0) / (l1 - l0)
            return {k: v0[k] + f * (v1[k] - v0[k]) for k in ("median", "p90")}
    return pts[-1][1]


def _delta(vec, mean, sd) -> float:
    return statistics.fmean(abs((v - m) / s) for v, m, s in zip(vec, mean, sd))


def distance(text: str, model: dict):
    if not model:
        return None
    words = _words(text)
    if len(words) < MIN_WORDS:
        return {"status": "too_short", "reported_only": True, "note": f"needs {MIN_WORDS}+ words"}
    d = _delta(_vector(words), model["mean"], model["sd"])
    r = _range_for(model, len(words))
    return {"value": round(d, 3), "range_median": round(r["median"], 3), "range_p90": round(r["p90"], 3), "words": len(words),
            "status": "above_range" if d > r["p90"] else "within_range", "reported_only": True}
