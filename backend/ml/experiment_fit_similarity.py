"""적합도 '제품·사업 내용 유사도': 글자 TF-IDF vs 로컬 임베딩 비교 (2026-12-04)

    cd backend && python ml/experiment_fit_similarity.py

- 정답: docs/ml/fit_similarity_labeling.xlsx 의 '합의' 열 (팀 라벨, 0=관련 없음 · 1=일부 관련 · 2=직접 관련).
  합의 칸에 글이 섞인 행(예: '포장 디자인이라 2')은 글 속 숫자 하나를 값으로 읽는다. 엑셀 원본은 고치지 않는다.
- 기업 글 = 업종명 + 제품 (사이트 evaluateAll과 같이 공백으로 잇는다).
  공고 글 = 사이트 noticeText와 같다 (제목 · 세부사업명 · 지원 대상 · 쉬운 설명 · 조건 근거 문장).
- 비교군:
  - TF-IDF (현재 사이트): 글자 2-gram TF-IDF 코사인. IDF는 업종 조건 없는 게시 공고 전체(라벨링 모집단)로 만든다.
  - 임베딩 3종(e5-small · KURE-v1 · bge-m3) × 공고 표현 2가지
    · 전체: 공고 글 전체를 한 번에 임베딩 (앞 256토큰)
    · 줄 최대: 공고 글의 줄마다 임베딩해 기업 글과의 코사인 최댓값
- 평가 (미리 정한 방법):
  - 3분류 Macro F1: 유사도 → 0/1/2 경계값 2개를 '기업 하나 빼기' 교차검증(18겹)으로 고른다
    (나머지 17곳의 쌍에서 Macro F1이 가장 높은 경계값을 빼 둔 기업에 적용). 경계값을 평가 쌍에 맞추지 않는다.
  - 보조: 2분류(관련 없음 0 vs 관련 있음 1·2) Macro F1(같은 교차검증), AUC(0 vs 1·2), 스피어만 순위상관.
  - 95% 구간: 기업 단위 복원추출 1,000회(시드 20261204). TF-IDF와의 차이 구간도 같은 회차로 낸다.
  - 사람 기준: 라벨1·2·3 각각을 합의와 비교한 Macro F1, 세 사람 일치도(Fleiss kappa).
- 선정 규칙 (2026-12-03 안내한 규칙): 3분류 Macro F1이 가장 높은 임베딩 비교군이라도
  TF-IDF와의 차이 95% 구간이 0보다 위(하한 > 0)가 아니면 TF-IDF를 유지한다.
- 결과: docs/ml/fit_similarity_eval.json · docs/ml/fit_similarity_eval.md
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import numpy as np  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from scipy.stats import spearmanr  # noqa: E402
from sklearn.metrics import f1_score, roc_auc_score  # noqa: E402

from ml import make_fit_labeling_sheet as S  # noqa: E402
from ml import model_v2 as M  # noqa: E402

ROOT = BACKEND.parent
SHEET = ROOT / "docs" / "ml" / "fit_similarity_labeling.xlsx"
OUT_JSON = ROOT / "docs" / "ml" / "fit_similarity_eval.json"
OUT_MD = ROOT / "docs" / "ml" / "fit_similarity_eval.md"
CACHE = BACKEND / "ml" / "cache"
SEED = 20261204
N_BOOT = 1000
TFIDF = "TF-IDF (현재)"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------- 데이터

def label_value(v) -> int | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    nums = re.findall(r"[0-2]", str(v))
    return int(nums[-1]) if len(nums) >= 1 else None


def load_labels() -> list[dict]:
    ws = load_workbook(SHEET)["라벨링"]
    head = [c.value for c in ws[1]]
    col = {name: head.index(name) for name in head if name}
    raters = [h for h in head if h and h.startswith("라벨")]
    rows = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if not r[col["쌍 ID"]]:
            continue
        rows.append({"pair": r[col["쌍 ID"]], "company": r[col["기업 ID"]], "notice": r[col["공고 ID"]],
                     "raw_consensus": r[col["합의"]], "y": label_value(r[col["합의"]]),
                     "raters": {h: label_value(r[col[h]]) for h in raters}})
    return rows


def notice_text(n: dict) -> str:
    """frontend/src/lib/engine/fitV1.ts noticeText와 같다."""
    parts = [n.get("title"), n.get("subProgramName"), n.get("targetDescription"), n.get("summaryEasy")]
    parts += [c.get("evidence") for c in n.get("conditions") or []]
    return "\n".join(p for p in parts if p)


def notice_lines(n: dict) -> list[str]:
    seen = []
    for line in notice_text(n).split("\n"):
        line = re.sub(r"\s+", " ", line).strip()
        if len(normalize(line)) >= 2 and line not in seen:
            seen.append(line)
    return seen


# ---------------------------------------------------------------- TF-IDF (textSimilarity.ts와 같은 정의)

def normalize(text: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", unicodedata.normalize("NFKC", text).lower())


def bigrams(text: str) -> Counter:
    t = normalize(text)
    return Counter(t[i:i + 2] for i in range(len(t) - 1))


def tfidf_similarity(company: str, corpus: dict[str, str]) -> dict[str, float]:
    docs = {k: bigrams(v) for k, v in corpus.items()}
    df = Counter(term for d in docs.values() for term in d)
    n = len(docs)
    idf = {t: math.log((1 + n) / (1 + c)) + 1 for t, c in df.items()}

    def vec(counts: Counter) -> dict[str, float]:
        v = {t: c * idf[t] for t, c in counts.items() if t in idf}
        norm = math.sqrt(sum(x * x for x in v.values()))
        return {t: x / norm for t, x in v.items()} if norm > 0 else v

    q = vec(bigrams(company))
    return {k: sum(x * vec(d).get(t, 0.0) for t, x in q.items()) for k, d in docs.items()}


# ---------------------------------------------------------------- 임베딩 (모델별 캐시)

def cached_vectors(key: str, texts: list[str]) -> dict[str, np.ndarray]:
    folder = CACHE / key
    folder.mkdir(parents=True, exist_ok=True)
    npy, idx = folder / "fit.npy", folder / "fit.texts.json"
    have: dict[str, np.ndarray] = {}
    if npy.exists() and idx.exists():
        have = dict(zip(json.loads(idx.read_text(encoding="utf-8")), np.load(npy)))
    missing = sorted({t for t in texts if t not in have})
    if missing:
        t0 = time.time()
        vecs = M.Embedder(key).encode(missing)
        have.update(zip(missing, vecs))
        keys = sorted(have)
        np.save(npy, np.stack([have[k] for k in keys]))
        idx.write_text(json.dumps(keys, ensure_ascii=False), encoding="utf-8")
        log(f"{key}: {len(missing)}건 임베딩 {time.time() - t0:.0f}초")
    return have


# ---------------------------------------------------------------- 평가

def thresholds_3(scores: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    cuts = np.unique(scores)
    cand = np.concatenate([[cuts[0] - 1e-9], (cuts[:-1] + cuts[1:]) / 2, [cuts[-1] + 1e-9]])
    best, best_t = -1.0, (cand[0], cand[-1])
    for i, a in enumerate(cand):
        for b in cand[i:]:
            pred = np.where(scores >= b, 2, np.where(scores >= a, 1, 0))
            f = f1_score(y, pred, labels=[0, 1, 2], average="macro", zero_division=0)
            if f > best + 1e-12:
                best, best_t = f, (float(a), float(b))
    return best_t


def threshold_2(scores: np.ndarray, y: np.ndarray) -> float:
    cuts = np.unique(scores)
    cand = np.concatenate([[cuts[0] - 1e-9], (cuts[:-1] + cuts[1:]) / 2, [cuts[-1] + 1e-9]])
    yb = (y >= 1).astype(int)
    fs = [f1_score(yb, (scores >= t).astype(int), labels=[0, 1], average="macro", zero_division=0) for t in cand]
    return float(cand[int(np.argmax(fs))])


def loco_predictions(scores: np.ndarray, y: np.ndarray, groups: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    p3, p2 = np.zeros_like(y), np.zeros_like(y)
    for g in np.unique(groups):
        tr, te = groups != g, groups == g
        a, b = thresholds_3(scores[tr], y[tr])
        p3[te] = np.where(scores[te] >= b, 2, np.where(scores[te] >= a, 1, 0))
        t = threshold_2(scores[tr], y[tr])
        p2[te] = (scores[te] >= t).astype(int)
    return p3, p2


def metrics(y: np.ndarray, scores: np.ndarray, p3: np.ndarray, p2: np.ndarray) -> dict:
    yb = (y >= 1).astype(int)
    out = {"macro_f1_3": f1_score(y, p3, labels=[0, 1, 2], average="macro", zero_division=0),
           "macro_f1_2": f1_score(yb, p2, labels=[0, 1], average="macro", zero_division=0),
           "per_class_f1_3": f1_score(y, p3, labels=[0, 1, 2], average=None, zero_division=0).tolist()}
    out["auc"] = roc_auc_score(yb, scores) if 0 < yb.sum() < len(yb) else None
    rho = spearmanr(scores, y).correlation
    out["spearman"] = None if rho is None or np.isnan(rho) else float(rho)
    return out


def fleiss_kappa(table: np.ndarray) -> float:
    n = table.sum(axis=1)[0]
    p = table.sum(axis=0) / table.sum()
    P = ((table * table).sum(axis=1) - n) / (n * (n - 1))
    pe = (p * p).sum()
    return float((P.mean() - pe) / (1 - pe))


def main() -> None:
    rows = load_labels()
    assert all(r["y"] is not None for r in rows), [r["pair"] for r in rows if r["y"] is None]
    notices = {n["id"]: n for n in json.loads(S.NOTICES.read_text(encoding="utf-8"))["notices"]}
    population = {k: notice_text(n) for k, n in notices.items()
                  if n.get("publishStatus") == "published" and not S.has_industry_condition(n)}
    comps = {c["id"]: c for c in S.companies()}
    company_text = {k: " ".join(x for x in (c["industry"], c["product"]) if x and x != "-") for k, c in comps.items()}
    y = np.array([r["y"] for r in rows])
    groups = np.array([r["company"] for r in rows])
    log(f"쌍 {len(rows)} · 기업 {len(set(groups))} · 합의 분포 {dict(sorted(Counter(y.tolist()).items()))} · IDF 모집단 공고 {len(population)}")

    # ---- 점수
    scores: dict[str, np.ndarray] = {}
    tf_cache = {}
    vals = []
    for r in rows:
        if r["company"] not in tf_cache:
            tf_cache[r["company"]] = tfidf_similarity(company_text[r["company"]], population)
        vals.append(tf_cache[r["company"]][r["notice"]])
    scores[TFIDF] = np.array(vals)
    timing = {}
    for key in M.EMBEDDING_MODELS:
        full_texts = {r["notice"]: notice_text(notices[r["notice"]]) for r in rows}
        line_texts = {r["notice"]: notice_lines(notices[r["notice"]]) for r in rows}
        all_texts = sorted(set(company_text.values()) | set(full_texts.values()) | {t for ls in line_texts.values() for t in ls})
        t0 = time.time()
        vec = cached_vectors(key, all_texts)
        timing[key] = round(time.time() - t0, 1)
        name = M.EMBEDDING_MODELS[key][0].split("/")[-1]
        scores[f"임베딩 {name} · 전체"] = np.array([float(vec[company_text[r["company"]]] @ vec[full_texts[r["notice"]]]) for r in rows])
        scores[f"임베딩 {name} · 줄 최대"] = np.array([max(float(vec[company_text[r["company"]]] @ vec[t]) for t in line_texts[r["notice"]])
                                                    for r in rows])

    # ---- 평가
    rng = np.random.default_rng(SEED)
    comp_ids = np.unique(groups)
    boots = [rng.choice(comp_ids, size=len(comp_ids), replace=True) for _ in range(N_BOOT)]
    index_of = {g: np.where(groups == g)[0] for g in comp_ids}
    preds = {}
    results = {}
    for name, s in scores.items():
        p3, p2 = loco_predictions(s, y, groups)
        preds[name] = (p3, p2)
        results[name] = {"metrics": metrics(y, s, p3, p2), "scores": [round(float(v), 4) for v in s],
                         "pred3": p3.tolist(),
                         "thresholds_all": list(thresholds_3(s, y))}
    for name in scores:
        f3, f2, d3, d2 = [], [], [], []
        for b in boots:
            idx = np.concatenate([index_of[g] for g in b])
            yy = y[idx]
            a3 = f1_score(yy, preds[name][0][idx], labels=[0, 1, 2], average="macro", zero_division=0)
            a2 = f1_score((yy >= 1).astype(int), preds[name][1][idx], labels=[0, 1], average="macro", zero_division=0)
            t3 = f1_score(yy, preds[TFIDF][0][idx], labels=[0, 1, 2], average="macro", zero_division=0)
            t2 = f1_score((yy >= 1).astype(int), preds[TFIDF][1][idx], labels=[0, 1], average="macro", zero_division=0)
            f3.append(a3), f2.append(a2), d3.append(a3 - t3), d2.append(a2 - t2)
        q = lambda xs: [float(np.percentile(xs, 2.5)), float(np.percentile(xs, 97.5))]  # noqa: E731
        results[name]["ci"] = {"macro_f1_3": q(f3), "macro_f1_2": q(f2), "diff_vs_tfidf_3": q(d3), "diff_vs_tfidf_2": q(d2)}
        m = results[name]["metrics"]
        log(f"{name}: 3분류 {m['macro_f1_3']:.3f} [{q(f3)[0]:.3f}, {q(f3)[1]:.3f}] · 2분류 {m['macro_f1_2']:.3f} · "
            f"AUC {m['auc']:.3f} · ρ {m['spearman']:.3f} · TF-IDF 대비 {np.mean(d3):+.3f} [{q(d3)[0]:+.3f}, {q(d3)[1]:+.3f}]")

    # ---- 사람 기준
    raters = sorted(rows[0]["raters"])
    human = {}
    for h in raters:
        pred = np.array([r["raters"][h] for r in rows])
        human[h] = {"macro_f1_3": f1_score(y, pred, labels=[0, 1, 2], average="macro", zero_division=0),
                    "macro_f1_2": f1_score((y >= 1).astype(int), (pred >= 1).astype(int), labels=[0, 1], average="macro", zero_division=0),
                    "distribution": dict(sorted(Counter(pred.tolist()).items()))}
    table = np.array([[sum(1 for h in raters if r["raters"][h] == k) for k in (0, 1, 2)] for r in rows])
    kappa = fleiss_kappa(table)
    disagree = int(sum(1 for r in rows if len(set(r["raters"].values())) > 1))

    # ---- 선정
    emb = [n for n in results if n != TFIDF]
    best = max(emb, key=lambda n: results[n]["metrics"]["macro_f1_3"])
    lo = results[best]["ci"]["diff_vs_tfidf_3"][0]
    if results[best]["metrics"]["macro_f1_3"] <= results[TFIDF]["metrics"]["macro_f1_3"]:
        pick, why = TFIDF, f"임베딩 최고({best})가 TF-IDF보다 낮거나 같다"
    elif lo <= 0:
        pick, why = TFIDF, f"임베딩 최고({best})와 TF-IDF 차이의 95% 구간 하한 {lo:+.3f} ≤ 0 → TF-IDF 유지"
    else:
        pick, why = best, f"{best}: TF-IDF 대비 차이 95% 구간 하한 {lo:+.3f} > 0"
    log(f"선정: {pick} ({why})")

    payload = {"date": date.today().isoformat(), "pairs": len(rows), "companies": int(len(comp_ids)),
               "distribution": dict(sorted(Counter(y.tolist()).items())),
               "consensus_text_rows": [{"pair": r["pair"], "raw": r["raw_consensus"], "read_as": r["y"]} for r in rows
                                       if not isinstance(r["raw_consensus"], (int, float))],
               "idf_population": len(population), "embedding_seconds": timing,
               "human": human, "fleiss_kappa": kappa, "rater_disagreements": disagree,
               "results": results, "selection": {"pick": pick, "reason": why, "best_embedding": best},
               "rows": [{"pair": r["pair"], "company": r["company"], "notice": r["notice"], "y": r["y"]} for r in rows],
               "company_text": {k: company_text[k] for k in sorted(set(groups))}}
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=float), encoding="utf-8", newline="\n")
    OUT_MD.write_text(render(payload), encoding="utf-8", newline="\n")
    log(f"저장: {OUT_JSON.name} · {OUT_MD.name}")


def render(p: dict) -> str:
    p = {**p, "distribution": {int(k): v for k, v in p["distribution"].items()},
         "human": {h: {**v, "distribution": {int(k): c for k, c in v["distribution"].items()}} for h, v in p["human"].items()}}
    L = []
    w = L.append
    w("# 적합도 '제품·사업 내용 유사도': 글자 TF-IDF vs 로컬 임베딩 (2026-12-04)")
    w("")
    w("> `backend/ml/experiment_fit_similarity.py` · 결과 JSON `docs/ml/fit_similarity_eval.json` · 라벨 `docs/ml/fit_similarity_labeling.xlsx`")
    w("")
    w("## 1. 데이터와 방법")
    w("")
    w(f"- 팀 라벨 {p['pairs']}쌍(기업 {p['companies']}곳). '합의' 분포: 0(관련 없음) {p['distribution'].get(0, 0)} · "
      f"1(일부 관련) {p['distribution'].get(1, 0)} · 2(직접 관련) {p['distribution'].get(2, 0)}.")
    for r in p["consensus_text_rows"]:
        w(f"  - {r['pair']}의 합의 칸은 '{r['raw']}'라서 {r['read_as']}로 읽었다(엑셀은 고치지 않음).")
    w(f"- 라벨러 3명이 서로 다르게 매긴 쌍 {p['rater_disagreements']}개, 세 사람 일치도(Fleiss kappa) {p['fleiss_kappa']:.3f}.")
    w("- 기업 글 = 업종명 + 제품. 공고 글 = 사이트와 같은 제목·세부사업명·지원 대상·쉬운 설명·조건 근거 문장.")
    w(f"- TF-IDF는 사이트와 같은 글자 2-gram 정의이고, IDF는 업종 조건 없는 게시 공고 {p['idf_population']}건으로 만들었다(사이트는 기업별 '신청 가능' 공고로 만든다).")
    w("- 임베딩은 로컬 3종(e5-small은 \"query: \" 접두어). '전체'는 공고 글 전체(앞 256토큰), '줄 최대'는 줄마다의 코사인 최댓값.")
    w("- 3분류 Macro F1: 경계값 2개를 '기업 하나 빼기' 교차검증으로 골라 빼 둔 기업에 적용했다. 2분류(0 vs 1·2)도 같은 방식.")
    w("- 95% 구간: 기업 단위 복원추출 1,000회. 'TF-IDF 대비'는 같은 회차에서 잰 차이.")
    w("- 선정 규칙(미리 정함): 임베딩 최고 비교군의 TF-IDF 대비 3분류 Macro F1 차이 95% 구간 하한이 0보다 커야 바꾼다.")
    w("")
    w("## 2. 결과")
    w("")
    w("| 비교군 | 3분류 Macro F1 [95% 구간] | TF-IDF 대비 [95% 구간] | 2분류 Macro F1 | AUC (0 vs 1·2) | 스피어만 ρ | 분류별 F1 (0/1/2) |")
    w("|---|---|---|---|---|---|---|")
    R = p["results"]
    for name in sorted(R, key=lambda n: -R[n]["metrics"]["macro_f1_3"]):
        m, ci = R[name]["metrics"], R[name]["ci"]
        diff = "-" if name == TFIDF else f"[{ci['diff_vs_tfidf_3'][0]:+.3f}, {ci['diff_vs_tfidf_3'][1]:+.3f}]"
        mark = " **(선정)**" if p["selection"]["pick"] == name else ""
        w(f"| {name}{mark} | {m['macro_f1_3']:.3f} [{ci['macro_f1_3'][0]:.3f}, {ci['macro_f1_3'][1]:.3f}] | {diff} | "
          f"{m['macro_f1_2']:.3f} | {m['auc']:.3f} | {m['spearman']:.3f} | {' / '.join(f'{x:.2f}' for x in m['per_class_f1_3'])} |")
    w("")
    w("사람 기준 (각 라벨러 vs 합의, 합의는 라벨러 값으로 정해졌으므로 위쪽으로 치우친 상한 참고값):")
    w("")
    w("| 라벨러 | 3분류 Macro F1 | 2분류 Macro F1 | 분포 (0/1/2) |")
    w("|---|---|---|---|")
    for h, v in p["human"].items():
        d = v["distribution"]
        w(f"| {h} | {v['macro_f1_3']:.3f} | {v['macro_f1_2']:.3f} | {d.get(0, 0)} / {d.get(1, 0)} / {d.get(2, 0)} |")
    w("")
    w("## 3. 선정")
    w("")
    w(f"- **{p['selection']['pick']}** — {p['selection']['reason']}")
    w("")
    w("## 4. 해석")
    w("")
    w("- 모든 비교군이 우연 수준이다.")
    w("  - AUC는 0.41~0.56, 스피어만 ρ는 -0.07~0.10이다.")
    w(f"  - 3분류 Macro F1은 0.20~0.32로, 늘 '1'로 답할 때의 값({2 * p['distribution'].get(1, 0) / (p['distribution'].get(1, 0) + p['pairs']) / 3:.3f}) 근처다.")
    w("  - 사람 라벨러 셋의 3분류 Macro F1은 0.69~0.83이다. 사람 사이에는 신호가 있지만, 업종명·제품 글자와 공고 글의 유사도로는 그 신호를 잡지 못한다.")
    nz = sum(1 for s in p["results"][TFIDF]["scores"] if s > 0)
    w(f"- 글자 TF-IDF가 0보다 큰 쌍은 {nz}/{p['pairs']}쌍뿐이다.")
    w("  - 기업 글(업종명·제품)이 짧고 공고 글과 같은 글자 조각이 거의 없다.")
    w("- 임베딩은 내용과 관계없이 비슷한 값을 낸다.")
    w("  - 공고 글이 '수출·지원·모집' 같은 공통 표현으로 채워져 있어서, 관련 없는 쌍도 0.35~0.50을 받는다.")
    w("- 라벨 분포가 '1(일부 관련)'에 몰려 있다(39/50). '2'가 3쌍뿐이라, 3분류 Macro F1과 그 구간은 쌍 하나로도 크게 바뀐다.")
    w("- 사이트 반영: 규칙대로 글자 유사도를 유지했다. 관리자 설정 · 맞춤 추천 기준 안내에 이 검증 결과(참고값)를 적었다.")
    w("  - 요소의 가중치를 낮추거나 빼는 것은 사용자 결정으로 남겼다.")
    w("- **2026-12-04 사용자 결정:** 이 결과를 보고 적합도에서 '제품·사업 내용 유사도'를 삭제했다.")
    w("  - 적합도 fit-v1.1은 관심 분야 · 수출단계 · 재무 원형 3개 요소, 각 1/3이다(revision_05_inventory §29).")
    w("  - 다음 비교에는 '2' 쌍을 더 모으고, 기업 글에 주력 제품 설명·수출 품목처럼 더 긴 글을 넣는 방법을 생각할 수 있다.")
    w("")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "render":
        OUT_MD.write_text(render(json.loads(OUT_JSON.read_text(encoding="utf-8"))), encoding="utf-8", newline="\n")
    else:
        main()
