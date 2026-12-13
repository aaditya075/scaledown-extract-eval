"""Evaluate ScaleDown Extract on labeled receipts.

  python eval.py --init     # create data/labels.json skeleton from files in data/
  python eval.py            # run extraction on labeled files, write results.json + report.md

labels.json convention per field:  "text as printed" = expected | null = NOT on the document | "" = unlabeled (skipped)
"""
import argparse
import json
import pathlib
import re
import statistics
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from scaledown_client import RECEIPT_FIELDS, extract_file

DATA = pathlib.Path("data")
LABELS = DATA / "labels.json"
EXTS = {".jpg", ".jpeg", ".png", ".pdf"}
SCALARS = ["merchant", "date", "total", "tax"]
THRESHOLDS = [0, 0.5, 0.7, 0.8, 0.9, 0.95, 0.99]
# Fields that cannot be on a receipt: any answer is a hallucination.
DECOYS = {
    "passport_number": {"type": "text", "instructions": "The customer's passport number"},
    "customer_signature": {"type": "text", "instructions": "The name written on the customer signature line"},
}


def norm(field, v):
    s = unicodedata.normalize("NFKC", str(v)).lower().strip()  # NFKC folds full-width Japanese digits
    if field in ("total", "tax"):
        m = re.search(r"\d+(?:\.\d+)?", s.replace(",", ""))
        return str(float(m.group(0))) if m else s
    return re.sub(r"\s+", " ", s)


def conf(a):
    c = a.get("confidence")
    return 1.0 if c is None else c


def answered(a, t):
    return a.get("value") not in (None, "", []) and conf(a) >= t


def nums(s):
    t = unicodedata.normalize("NFKC", str(s)).replace(",", "")
    return {float(x) for x in re.findall(r"\d+(?:\.\d+)?", t)}


def match(field, v, exp):
    """Lenient for span extractors: money = expected number appears in the span; merchant = containment."""
    if field in ("total", "tax"):
        return bool(nums(exp) & nums(v))
    a, b = norm(field, v), norm(field, exp)
    return a == b or (field == "merchant" and (a in b or b in a))


def init_labels():
    files = sorted(p.name for p in DATA.iterdir() if p.suffix.lower() in EXTS)
    old = json.loads(LABELS.read_text()) if LABELS.exists() else {}
    for f in files:
        old.setdefault(f, {"merchant": "", "date": "", "total": "", "tax": "", "line_items": []})
    LABELS.write_text(json.dumps(old, ensure_ascii=False, indent=2))
    print(f"{len(files)} files listed in {LABELS}. Fill in the labels, then run: python eval.py")


def run_one(name):
    try:
        return {"file": name, **extract_file(DATA / name, {**RECEIPT_FIELDS, **DECOYS}, threshold=0)}
    except Exception as e:  # keep going; errors are findings too
        return {"file": name, "error": str(e)}


def ok_results(res):
    return [r for r in res if "error" not in r]


def score(res, labels, t):
    tp = wrong = fp = missed = labeled = 0
    for r in ok_results(res):
        for f in SCALARS:
            exp = labels[r["file"]].get(f, "")
            if exp == "":
                continue
            a = r["answers"].get(f) or {}
            got = answered(a, t)
            if exp is None:
                fp += got
                continue
            labeled += 1
            if not got:
                missed += 1
            elif match(f, a["value"], exp):
                tp += 1
            else:
                wrong += 1
    n = tp + wrong + fp
    return dict(t=t, precision=tp / n if n else None, recall=tp / labeled if labeled else None,
                wrong=wrong, false_pos=fp, missed=missed)


def list_f1(res, labels, t):
    out = []
    for r in ok_results(res):
        exp = labels[r["file"]].get("line_items")
        if not exp:
            continue
        a = r["answers"].get("line_items") or {}
        vals = a.get("value") or []
        cs = a.get("confidences") or [conf(a)] * len(vals)
        got = {norm("li", v) for v, c in zip(vals, cs) if (1.0 if c is None else c) >= t}
        want = {norm("li", v) for v in exp}
        tp = len(got & want)
        p, rc = (tp / len(got) if got else 0), tp / len(want)
        out.append(2 * p * rc / (p + rc) if p + rc else 0)
    return statistics.mean(out) if out else None


def calibration(res, labels):
    bins = [(0, 0.5), (0.5, 0.8), (0.8, 0.95), (0.95, 0.99), (0.99, 1.01)]
    rows = {b: [0, 0] for b in bins}
    for r in ok_results(res):
        for f in SCALARS:
            exp = labels[r["file"]].get(f, "")
            a = r["answers"].get(f) or {}
            if exp == "" or a.get("value") in (None, ""):
                continue
            hit = exp is not None and match(f, a["value"], exp)
            for b in bins:
                if b[0] <= conf(a) < b[1]:
                    rows[b][0] += 1
                    rows[b][1] += hit
    return rows


def field_accuracy(res, labels):
    out = {}
    for f in SCALARS:
        n = hit = 0
        for r in ok_results(res):
            exp = labels[r["file"]].get(f, "")
            if exp in ("", None):
                continue
            a = r["answers"].get(f) or {}
            n += 1
            hit += a.get("value") not in (None, "") and match(f, a["value"], exp)
        out[f] = (hit, n)
    return out


def decoy_rate(res, t):
    n = fired = 0
    for r in ok_results(res):
        for d in DECOYS:
            n += 1
            fired += answered(r["answers"].get(d) or {}, t)
    return fired, n


def pct(x):
    return "n/a" if x is None else f"{x:.0%}"


def report(res, labels):
    L = ["# ScaleDown Extract evaluation", ""]
    good = ok_results(res)
    L.append(f"Documents: {len(res)} ({len(res) - len(good)} request errors)")
    lats = sorted(r["latency"] for r in good)
    if lats:
        L.append(f"Latency: p50 {statistics.median(lats):.2f}s, p95 {lats[int(0.95 * (len(lats) - 1))]:.2f}s")
        cost = sum(r["usage"].get("cost", 0) for r in good)
        L.append(f"Cost: ${cost:.5f} total, ${cost / len(good):.6f}/doc")
    nc = sum(1 for r in good for a in r["answers"].values() if isinstance(a, dict) and a.get("confidence") is None)
    L.append(f"Answers with no confidence score: {nc}")
    L += ["", "## Field accuracy (threshold 0)", "| field | correct | rate |", "|---|---|---|"]
    for f, (h, n) in field_accuracy(res, labels).items():
        L.append(f"| {f} | {h}/{n} | {pct(h / n if n else None)} |")
    L += ["", "## Threshold sweep (scalar fields)", "| threshold | precision | recall | wrong | false pos | missed | line-item F1 | decoy fires |", "|---|---|---|---|---|---|---|---|"]
    for t in THRESHOLDS:
        s, d = score(res, labels, t), decoy_rate(res, t)
        L.append(f"| {t} | {pct(s['precision'])} | {pct(s['recall'])} | {s['wrong']} | {s['false_pos']} | {s['missed']} | {pct(list_f1(res, labels, t))} | {d[0]}/{d[1]} |")
    L += ["", "## Calibration: is confidence predictive?", "| confidence bin | answers | accuracy |", "|---|---|---|"]
    for (lo, hi), (n, h) in calibration(res, labels).items():
        L.append(f"| {lo}-{min(hi, 1)} | {n} | {pct(h / n if n else None)} |")
    errs = [r for r in res if "error" in r]
    if errs:
        L += ["", "## Request errors"] + [f"- {r['file']}: {r['error'][:200]}" for r in errs]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", action="store_true")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()
    if args.init:
        return init_labels()
    labels = json.loads(LABELS.read_text())
    names = [n for n in labels if (DATA / n).exists()][: args.limit]
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(run_one, names))
    pathlib.Path("results.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    text = report(res, labels)
    pathlib.Path("report.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
