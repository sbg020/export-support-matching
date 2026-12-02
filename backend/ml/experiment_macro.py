"""판정 일치율 원인 분석과 매크로 점수 개선 실험 (2026-12-02). 사람 검수 없이, 설정은 300건 dev 교차검증으로만 고른다.

    cd backend && python ml/experiment_macro.py --dev-only   # dev 교차검증만 (test를 보지 않는다)
    cd backend && python ml/experiment_macro.py              # dev 교차검증 → 설정 고르기 → test 1번 평가 → 보고서·후보 모델 저장
    cd backend && python ml/experiment_macro.py --render-only

- fold: dev 원공고를 '공고 그룹'(지원분류 inventory_150의 group: 같은 서식·시리즈·재공고) 단위로 5겹에 나눈다. 세 과제
  (문장 라벨·조건 유형·분야)와 끝단 판정이 모두 같은 fold를 쓴다.
- 비교하는 설정
  문장 라벨  S0 기본 / S1 추가 150건의 '기타' 문장을 학습에서 뺌 / S2 추가 150건 중 자격 구간(in_elig_section=Y)의 '기타'만 뺌
             ('검수 필요'는 모든 설정에서 학습·평가에서 뺀다). 평가 문장은 세 설정이 같다.
  조건 유형  T0 모델만 / T1 사례가 적은 유형(dev 40건 미만)만 근거 문장 키워드 규칙 먼저 / T2 키워드 규칙이 있는 모든 유형에 규칙 먼저
  값 변환    V0 기존 정규식(build_expr) / V1 값사전 정규화(A01 기업 유형·A02·A03 지역·A04 업종, 지역 필수 조건은 한 그룹(OR))
             / V2 V1 + A01~A04로 분류된 문장에서 지역·기업 유형·업종을 모두 뽑음. 사전으로 못 바꾼 값은 V0 결과를 쓴다.
  분야       입력(공고 전체 / '지원내용' 구간) × class_weight(balanced / 없음) × C(4, 16) × 임계값(공통 / 분류별)
             × 희귀 분류 키워드 규칙(없음 / 규칙만 / 모델+규칙). 임계값과 규칙 키워드는 평가 fold 밖에서만 고른다.
- 고르는 방법: 과제별 dev 교차검증 Macro F1(판정은 일치율)이 가장 높은 설정. 단, 끝단 판정 오충족률이 기준(S0·T0·V0)보다
  높아지는 설정은 점수가 올라도 채택하지 않고 표시한다. 분야는 판정에 쓰이지 않아 오충족률과 무관하다.
- test(기존 33 + 추가 39 원공고)는 마지막에 1번만 평가한다. 원인 분석 A2(정답 문장·유형을 넣은 판정)와 A3(정답 불가 → 확인 필요
  원인)도 같은 실행에서 잰다. 판정 점수는 원래 정답(verdicts.csv final_verdict)과 자동 보정 정답(verdicts_autofix.csv) 두 기준.
- 최종 모델은 ml/models/eligibility_v2_candidate/ 에 저장만 한다. 사이트 추출기(ml/extract.py)와 사이트 데이터는 바꾸지 않는다.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import ml.evaluate_goldset300 as E  # noqa: E402  (django.setup 포함)

import joblib  # noqa: E402
import numpy as np  # noqa: E402
from openpyxl import load_workbook  # noqa: E402
from sklearn.feature_extraction.text import TfidfVectorizer  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import precision_recall_fscore_support  # noqa: E402
from sklearn.model_selection import GroupKFold  # noqa: E402
from sklearn.multiclass import OneVsRestClassifier  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402

from ml import value_dict as VD  # noqa: E402
from ml.extract import build_expr  # noqa: E402
from ml.textify import split_sentences  # noqa: E402

ROOT = BACKEND.parent
GOLD = E.GOLD
CLS_WORKBOOKS = [ROOT / "EC_지원분류_정답세트_150건_최종.xlsx", ROOT / "EC_지원분류_정답세트_추가150건.xlsx"]
ELIG_WORKBOOKS = [ROOT / "EC_신청자격_정답세트_150건_최종.xlsx", ROOT / "EC_신청자격_정답세트_추가150건.xlsx"]
OUT_JSON = ROOT / "docs" / "ml" / "goldset300_macro.json"
AUDIT_JSON = ROOT / "docs" / "ml" / "goldset_audit.json"
REPORT_MD = E.REPORT_MD
CANDIDATE_DIR = BACKEND / "ml" / "models" / "eligibility_v2_candidate"
MARK_BEGIN = "<!-- 2026-12-02 원인 분석·매크로 점수 실험 (ml/experiment_macro.py) -->"
MARK_END = "<!-- /2026-12-02 실험 -->"
K = 5
BASE = {"sentence_C": 16.0, "type_C": 4.0, "category_C": 16.0, "category_threshold": 0.3}  # 이전 보고서 (b)(c) 설정
ELIG = E.ELIGIBILITY_LABELS
VERDICT_TYPES = ("A01", "A02", "A03", "A04")
THRESHOLD_GRID = [round(x, 2) for x in np.arange(0.1, 0.66, 0.05)]
SENTENCE_VARIANTS = {"S0": "기본", "S1": "추가 150건 '기타' 제외", "S2": "추가 150건 자격 구간 '기타' 제외"}
TYPE_VARIANTS = {"T0": "모델만", "T1": "희귀 유형 키워드 규칙 먼저", "T2": "모든 키워드 유형 규칙 먼저"}
VALUE_VARIANTS = {"V0": "기존 정규식", "V1": "값사전 정규화", "V2": "값사전 정규화 + 문장 속 여러 값",
                  "V3": "(참고) V2 + 값을 못 만든 A01~A04 확인 조건을 같은 그룹에서 뺌"}
ADOPTABLE_VALUES = ("V0", "V1", "V2")  # V3은 요청 범위(사전으로 못 바꾼 값은 기존 모델에 맡김) 밖이라 참고로만 잰다
RULE_MODES = {"none": "규칙 없음", "rules": "희귀 분류는 규칙만", "union": "모델 + 규칙"}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------- 데이터

def notice_groups() -> dict[str, str]:
    out = {}
    for path in CLS_WORKBOOKS:
        rows = list(load_workbook(path, read_only=True, data_only=True)["inventory_150"].iter_rows(values_only=True))
        keys = list(rows[1])
        i_pid, i_group = keys.index("pid"), keys.index("group")
        for r in rows[2:]:
            if len(r) > i_group and r[i_pid] and str(r[i_pid]).startswith("P"):
                out[str(r[i_pid])] = str(r[i_group]) if r[i_group] else str(r[i_pid])
    return out


def load_sentence_rows() -> list[dict]:
    in_elig = {}
    for path in ELIG_WORKBOOKS:
        rows = list(load_workbook(path, read_only=True, data_only=True)["문장라벨"].iter_rows(values_only=True))
        keys = list(rows[1])
        i_id, i_elig = keys.index("sent_id"), keys.index("in_elig_section")
        for r in rows[2:]:
            if r[i_id]:
                in_elig[str(r[i_id])] = str(r[i_elig] or "")
    out = []
    for r in csv.DictReader((GOLD / "sentences.csv").open(encoding="utf-8-sig")):
        label = E.norm_label(r["label"])
        if label and r["split"] in ("dev", "test") and r["text"].strip():
            out.append({"x": r["text"], "y": label, "split": r["split"], "parent": r["parent_id"],
                        "batch": E.batch_of(r["parent_id"]), "in_elig": in_elig.get(r["sent_id"], "")})
    return out


def load_gold_conditions() -> list[dict]:
    return list(csv.DictReader((GOLD / "conditions.csv").open(encoding="utf-8-sig")))


def load_verdicts() -> tuple[dict, dict, dict]:
    """원래 정답(사용자 승인 수정 전) · 수정 후 정답(verdicts.csv final_verdict) · 자동 보정 정답(AF1)."""
    rows = list(csv.DictReader((GOLD / "verdicts.csv").open(encoding="utf-8-sig")))
    original = {(r["profile_id"], r["program_id"]): r.get("final_verdict_before_fix") or r["final_verdict"] for r in rows}
    fixed = {(r["profile_id"], r["program_id"]): r["final_verdict"] for r in rows}
    autofix = {(r["profile_id"], r["program_id"]): r["autofix_verdict"]
               for r in csv.DictReader((GOLD / "verdicts_autofix.csv").open(encoding="utf-8-sig"))}
    return original, fixed, autofix


def make_folds(dev_parents: list[str], sentence_rows: list[dict], groups: dict[str, str]) -> dict[str, int]:
    keys = [r["parent"] for r in sentence_rows] + list(dev_parents)
    fold_of = {}
    for k, (_, idx) in enumerate(GroupKFold(n_splits=K).split(keys, groups=[groups.get(p[:4], p[:4]) for p in keys])):
        for i in idx:
            fold_of[keys[i]] = k
    return fold_of


# ---------------------------------------------------------------- 모델

def pipeline(C: float, max_features: int, multilabel: bool = False, balanced: bool = True) -> Pipeline:
    clf = LogisticRegression(max_iter=2000, class_weight="balanced" if balanced else None, C=C, random_state=E.RANDOM_STATE)
    return Pipeline([
        ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2, sublinear_tf=True, max_features=max_features)),
        ("clf", OneVsRestClassifier(clf) if multilabel else clf),
    ])


def sentence_train_filter(variant: str):
    if variant == "S1":
        return lambda r: not (r["batch"] == "new" and r["y"] == "기타")
    if variant == "S2":
        return lambda r: not (r["batch"] == "new" and r["y"] == "기타" and r["in_elig"] == "Y")
    return lambda r: True


def select_type_rules(rows: list[dict], types: list[str]) -> dict[str, list[tuple[str, float]]]:
    """후보 키워드 중 학습 조건에서 정밀도 0.8 이상·맞힌 사례 2건 이상인 것만 남긴다."""
    rules: dict[str, list[tuple[str, float]]] = {}
    for t in types:
        for w in VD.TYPE_KEYWORDS.get(t, []):
            hits = [r for r in rows if VD.keyword_hit(w, r["x"])]
            tp = sum(1 for r in hits if r["y"] == t)
            if tp >= 2 and tp / len(hits) >= 0.8:
                rules.setdefault(t, []).append((w, tp / len(hits)))
    return rules


def apply_type_rules(text: str, rules: dict) -> str | None:
    best = None
    for t, words in rules.items():
        ps = [p for w, p in words if VD.keyword_hit(w, text)]
        if ps and (best is None or max(ps) > best[0]):
            best = (max(ps), t)
    return best[1] if best else None


def doc_text(text: str, input_variant: str) -> str:
    if input_variant == "section":
        return VD.support_section(text) or text
    return text


def fit_category(C: float, texts: list[str], y: np.ndarray, balanced: bool) -> dict:
    present = [j for j in range(len(E.CATEGORIES)) if 0 < y[:, j].sum() < len(y)]
    model = pipeline(C, 60000, multilabel=True, balanced=balanced).fit(texts, y[:, present])
    return {"model": model, "present": present}


def select_category_rules(texts: list[str], y: np.ndarray) -> dict[str, list[tuple[str, int, float]]]:
    """희귀 분류 키워드: 학습 공고에서 '본문에 k번 이상'일 때 정밀도 0.5 이상·맞힌 공고 2건 이상인 가장 작은 k."""
    rules: dict[str, list[tuple[str, int, float]]] = {}
    for c in VD.RARE_CATEGORIES:
        j = E.CATEGORIES.index(c)
        for w in VD.CATEGORY_KEYWORDS[c]:
            counts = [VD.keyword_hit(w, t) for t in texts]
            for k in (1, 2, 3, 5):
                hit = [i for i, n in enumerate(counts) if n >= k]
                tp = sum(int(y[i, j]) for i in hit)
                if tp >= 2 and tp / len(hit) >= 0.5:
                    rules.setdefault(c, []).append((w, k, tp / len(hit)))
                    break
    return rules


def apply_category_rules(texts: list[str], rules: dict) -> np.ndarray:
    out = np.zeros((len(texts), len(E.CATEGORIES)), dtype=int)
    for i, t in enumerate(texts):
        for c, words in rules.items():
            if any(VD.keyword_hit(w, t) >= k for w, k, _ in words):
                out[i, E.CATEGORIES.index(c)] = 1
    return out


def combine_category(probs: np.ndarray, thresholds: np.ndarray, rule_pred: np.ndarray | None, mode: str) -> np.ndarray:
    pred = (probs >= thresholds[None, :]).astype(int)
    if rule_pred is not None and mode != "none":
        rare = [E.CATEGORIES.index(c) for c in VD.RARE_CATEGORIES]
        if mode == "rules":
            pred[:, rare] = rule_pred[:, rare]
        else:
            pred[:, rare] = np.maximum(pred[:, rare], rule_pred[:, rare])
    for i in range(len(pred)):  # 공고마다 최소 1개 분류
        if not pred[i].any():
            pred[i, int(probs[i].argmax())] = 1
    return pred


def choose_global_threshold(probs: np.ndarray, gold: list[list[str]]) -> float:
    scores = [(E.category_scores(gold, combine_category(probs, np.full(len(E.CATEGORIES), t), None, "none"))["macro_f1"], -abs(t - 0.3), t)
              for t in THRESHOLD_GRID]
    return max(scores)[2]


def choose_class_thresholds(probs: np.ndarray, gold: np.ndarray) -> np.ndarray:
    out = np.full(len(E.CATEGORIES), 1.01)
    for j in range(len(E.CATEGORIES)):
        if gold[:, j].sum() == 0:
            continue
        best = None
        for t in THRESHOLD_GRID:
            p, r, f, _ = precision_recall_fscore_support(gold[:, j], (probs[:, j] >= t).astype(int), average="binary", zero_division=0)
            key = (round(f, 6), -abs(t - 0.3))
            if best is None or key > best[0]:
                best = (key, t)
        out[j] = best[1]
    return out


# ---------------------------------------------------------------- 값 변환 (V0·V1·V2)

def dict_expr(cond_type: str, kind: str, text: str) -> dict | None:
    exclude = kind == "제외"
    if cond_type in ("A02", "A03"):
        regions = VD.regions_in(text)
        if regions:
            return {"atom": "hq_region" if cond_type == "A02" else "site_region", "op": "in", "value": regions}
        if "전국" in text and not exclude:
            return {"true": 1}
        return None
    if cond_type == "A01":
        tokens = VD.company_tokens(text, kind)
        return {"atom": "company_type", "op": "in", "value": tokens} if tokens else None
    if cond_type == "A04":
        if exclude and any(k in text for k in VD.EXCLUDED_INDUSTRY):
            return {"atom": "industry", "op": "in", "value": ["사행·유흥 등 지원제외업종"]}
        if exclude and "비제조" in text:
            return {"not": {"atom": "industry", "op": "in", "value": ["제조업"]}}
        tags = VD.industry_tags(text)
        return {"atom": "industry", "op": "in", "value": tags} if tags else None
    return None


def region_atom(text: str) -> str:
    if any(k in text for k in ("본사", "본점", "주된 사무소", "주사무소")) and not any(k in text for k in ("공장", "사업장", "지사", "연구소")):
        return "hq_region"
    return "site_region"  # 본사·공장 구분 없는 '소재'는 더 넓은 쪽 (disagreements 1번 결정)


def value_conditions(cond_type: str, kind: str, text: str, variant: str) -> list[tuple[str, dict, str]]:
    """(조건 유형, 판정식, 그룹) 목록."""
    if variant == "V3":
        variant = "V2"
    if variant == "V0" or cond_type not in VERDICT_TYPES:
        return [(cond_type, build_expr(cond_type, kind, text), cond_type)]
    region_group = "REGION"
    if variant == "V2":
        out = []
        regions = VD.regions_in(text)
        if regions:
            ct = "A02" if region_atom(text) == "hq_region" else "A03"
            out.append((ct, {"atom": region_atom(text), "op": "in", "value": regions}, region_group))
        tokens = VD.company_tokens(text, kind)
        if tokens:
            out.append(("A01", {"atom": "company_type", "op": "in", "value": tokens}, "A01"))
        expr = dict_expr("A04", kind, text)
        if expr:
            out.append(("A04", expr, "A04"))
        if out:
            return out
    expr = dict_expr(cond_type, kind, text) or build_expr(cond_type, kind, text)
    return [(cond_type, expr, region_group if cond_type in ("A02", "A03") else cond_type)]


def make_conditions(parent: str, items: list[tuple[str, str, str, str]], variant: str) -> list[dict]:
    """items: (program_id, kind, cond_type, text). extract_notice와 같은 규칙으로 판정용 조건을 만든다."""
    out = []
    for program_id, kind, cond_type, text in items:
        for ct, expr, group in value_conditions(cond_type, kind, text, variant):
            out.append({"cond_id": f"{parent}-X{len(out) + 1:02d}", "program_id": program_id, "parent_id": parent, "kind": kind,
                        "group": group if kind == "필수" else "", "cond_type": ct,
                        "affects_verdict": "N" if ct in ("C06", "C07", "C08") else "Y",
                        "expr": json.dumps(expr, ensure_ascii=False)})
    if variant == "V3":
        resolved = {c["group"] for c in out if c["kind"] == "필수" and c["cond_type"] in VERDICT_TYPES and '"check"' not in c["expr"]}
        out = [c for c in out if not (c["kind"] == "필수" and c["cond_type"] in VERDICT_TYPES and c["group"] in resolved
                                      and c["expr"].startswith('{"check"'))]
    return out


def verdict_scores(pairs: list[dict]) -> dict:
    return {basis: E.verdict_metrics([(x[basis], x["auto"]) for x in pairs if x.get(basis)])
            for basis in ("original", "fixed", "autofix") if any(x.get(basis) for x in pairs)}


# ---------------------------------------------------------------- 교차검증

def single_scores(gold: list[str], pred: list[str], labels: list[str]) -> dict:
    out = E.single_label_scores(gold, pred, labels)
    out["micro_f1"] = out["accuracy"]
    return out


def run_cv(data: dict) -> dict:
    sent_dev, cond_dev, docs_dev = data["sent_dev"], data["cond_dev"], data["docs_dev"]
    fold_of = data["fold_of"]
    folds = range(K)
    result: dict = {"folds": Counter(fold_of[d["parent"]] for d in docs_dev)}

    # ---- 문장 라벨
    sentence_models: dict[str, list] = {}
    result["sentence"] = {}
    gold = [r["y"] for r in sent_dev]
    for variant in SENTENCE_VARIANTS:
        keep = sentence_train_filter(variant)
        pred = [None] * len(sent_dev)
        models = []
        for k in folds:
            train = [r for r in sent_dev if fold_of[r["parent"]] != k and keep(r)]
            model = pipeline(BASE["sentence_C"], 60000).fit([r["x"] for r in train], [r["y"] for r in train])
            models.append(model)
            idx = [i for i, r in enumerate(sent_dev) if fold_of[r["parent"]] == k]
            for i, y in zip(idx, model.predict([sent_dev[i]["x"] for i in idx])):
                pred[i] = y
        sentence_models[variant] = models
        scores = single_scores(gold, pred, E.SENTENCE_LABELS)
        old_idx = [i for i, r in enumerate(sent_dev) if r["batch"] == "old"]
        scores["old_only_macro_f1"] = single_scores([gold[i] for i in old_idx], [pred[i] for i in old_idx], E.SENTENCE_LABELS)["macro_f1"]
        scores["eligibility_recall"] = float(np.mean([p in ELIG for g, p in zip(gold, pred) if g in ELIG]))
        result["sentence"][variant] = scores
        log(f"문장 {variant}: macro {scores['macro_f1']:.3f} (기존 150건 문장만 {scores['old_only_macro_f1']:.3f})")

    # ---- 조건 유형
    dev_type_counts = Counter(r["y"] for r in cond_dev)
    rare_types = sorted(t for t in VD.TYPE_KEYWORDS if dev_type_counts[t] < 40)
    rule_types = {"T0": [], "T1": rare_types, "T2": sorted(VD.TYPE_KEYWORDS)}
    type_models, type_rules = [], {v: [] for v in TYPE_VARIANTS}
    model_pred = [None] * len(cond_dev)
    for k in folds:
        train = [r for r in cond_dev if fold_of[r["parent"]] != k]
        model = pipeline(BASE["type_C"], 30000).fit([r["x"] for r in train], [r["y"] for r in train])
        type_models.append(model)
        for v in TYPE_VARIANTS:
            type_rules[v].append(select_type_rules(train, rule_types[v]))
        idx = [i for i, r in enumerate(cond_dev) if fold_of[r["parent"]] == k]
        for i, y in zip(idx, model.predict([cond_dev[i]["x"] for i in idx])):
            model_pred[i] = y
    gold_t = [r["y"] for r in cond_dev]
    labels_t = sorted(set(gold_t))
    result["type"] = {"rare_types": rare_types}
    for v in TYPE_VARIANTS:
        pred = [apply_type_rules(r["x"], type_rules[v][fold_of[r["parent"]]]) or model_pred[i] for i, r in enumerate(cond_dev)]
        scores = single_scores(gold_t, pred, labels_t)
        scores["rules_used"] = sorted({t for fold in type_rules[v] for t in fold})
        result["type"][v] = scores
        log(f"유형 {v}: macro {scores['macro_f1']:.3f} micro {scores['micro_f1']:.3f}")

    # ---- 분야
    docs = [d for d in docs_dev if d["x"]]
    gold_c = [d["y"] for d in docs]
    Y = E.to_matrix(gold_c)
    fold_c = np.array([fold_of[d["parent"]] for d in docs])
    result["category"] = {}
    rule_cache = {}
    for input_variant in ("full", "section"):
        texts = [doc_text(d["x"], input_variant) for d in docs]
        fold_rules = []
        rule_pred = np.zeros_like(Y)
        for k in folds:
            tr, va = np.where(fold_c != k)[0], np.where(fold_c == k)[0]
            rules = select_category_rules([texts[i] for i in tr], Y[tr])
            fold_rules.append(rules)
            rule_pred[va] = apply_category_rules([texts[i] for i in va], rules)
        rule_cache[input_variant] = fold_rules
        result["category"][f"rules_alone|{input_variant}"] = {
            c: {"precision": float(precision_recall_fscore_support(Y[:, E.CATEGORIES.index(c)], rule_pred[:, E.CATEGORIES.index(c)], average="binary", zero_division=0)[0]),
                "recall": float(precision_recall_fscore_support(Y[:, E.CATEGORIES.index(c)], rule_pred[:, E.CATEGORIES.index(c)], average="binary", zero_division=0)[1]),
                "support": int(Y[:, E.CATEGORIES.index(c)].sum()), "predicted": int(rule_pred[:, E.CATEGORIES.index(c)].sum())}
            for c in VD.RARE_CATEGORIES}
        for balanced in (True, False):
            for C in (4.0, 16.0):
                probs = np.zeros(Y.shape)
                for k in folds:
                    tr, va = np.where(fold_c != k)[0], np.where(fold_c == k)[0]
                    fitted = fit_category(C, [texts[i] for i in tr], Y[tr], balanced)
                    probs[va] = 0
                    probs[np.ix_(va, fitted["present"])] = fitted["model"].predict_proba([texts[i] for i in va])
                for th_mode in ("global", "class"):
                    thresholds = np.zeros(Y.shape)
                    for k in folds:
                        other, va = np.where(fold_c != k)[0], np.where(fold_c == k)[0]
                        if th_mode == "global":
                            thresholds[va] = choose_global_threshold(probs[other], [gold_c[i] for i in other])
                        else:
                            thresholds[va] = choose_class_thresholds(probs[other], Y[other])
                    for mode in RULE_MODES:
                        pred = np.zeros_like(Y)
                        for k in folds:
                            va = np.where(fold_c == k)[0]
                            pred[va] = combine_category(probs[va], thresholds[va][0], rule_pred[va], mode)
                        key = f"{input_variant}|{'balanced' if balanced else 'none'}|C={C:g}|{th_mode}|{mode}"
                        scores = E.category_scores(gold_c, pred)
                        scores["macro_f1_support5"] = float(np.mean([r["f1"] for r in scores["per_label"] if r["support"] >= E.SMALL_SUPPORT]))
                        scores["rare_macro_f1"] = float(np.mean([r["f1"] for r in scores["per_label"] if r["label"] in VD.RARE_CATEGORIES and r["support"] > 0]))
                        result["category"][key] = scores
                    prefix = f"{input_variant}|{'balanced' if balanced else 'none'}|C={C:g}|{th_mode}"
                    log(f"분야 {prefix}: " + " / ".join(f"{m} {result['category'][f'{prefix}|{m}']['macro_f1']:.3f}" for m in RULE_MODES))

    # ---- 끝단 판정 (S × T × V)
    reference = E.load_reference()
    verdicts, autofix = data["verdicts"], data["autofix"]
    programs_by_parent = defaultdict(list)
    for p in data["programs_dev"]:
        programs_by_parent[p["parent_id"]].append(p)
    text_of = {d["parent"]: d["x"] for d in docs_dev}
    pairs = {(s, t, v): [] for s in SENTENCE_VARIANTS for t in TYPE_VARIANTS for v in VALUE_VARIANTS}
    for k in folds:
        parents = sorted(p for p in programs_by_parent if fold_of.get(p) == k and text_of.get(p))
        for parent in parents:
            lines = split_sentences([text_of[parent]])
            texts = [t for _, t in lines]
            if not texts:
                continue
            for s in SENTENCE_VARIANTS:
                labels = sentence_models[s][k].predict(texts)
                elig = [(lab, t) for lab, t in zip(labels, texts) if lab in ELIG]
                model_types = list(type_models[k].predict([t for _, t in elig])) if elig else []
                for tv in TYPE_VARIANTS:
                    types = [apply_type_rules(t, type_rules[tv][k]) or mt for (_, t), mt in zip(elig, model_types)]
                    for v in VALUE_VARIANTS:
                        items = [(parent, "제외" if lab == "자격-제외" else "필수", ct, t) for (lab, t), ct in zip(elig, types)]
                        conds = make_conditions(parent, items, v)
                        for pr in programs_by_parent[parent]:
                            for prof in data["profiles"]:
                                key = (prof["profile_id"], pr["program_id"])
                                if key not in verdicts:
                                    continue
                                auto = reference.judge(conds, prof, pr["program_id"], parent)[0]
                                pairs[(s, tv, v)].append({"original": verdicts[key], "fixed": data["fixed"].get(key), "autofix": autofix.get(key), "auto": auto})
        log(f"판정 fold {k} 완료")
    result["verdict"] = {f"{s}|{t}|{v}": verdict_scores(x) for (s, t, v), x in pairs.items()}
    base = result["verdict"]["S0|T0|V0"]["original"]
    log(f"판정 기준 S0·T0·V0: 일치율 {base['agreement']:.3f} 오충족률 {base['false_eligible_rate']:.3f} (쌍 {base['n']})")
    for key in ("S0|T0|V1", "S0|T0|V2"):
        x = result["verdict"][key]["original"]
        log(f"판정 {key}: 일치율 {x['agreement']:.3f} 오충족률 {x['false_eligible_rate']:.3f}")
    return result


def choose(cv: dict) -> dict:
    """과제별 최고 설정. 끝단 판정 오충족률이 기준보다 높아지는 설정은 채택하지 않는다."""
    verdict = cv["verdict"]
    base_fe = verdict["S0|T0|V0"]["original"]["false_eligible_rate"]

    def fe(s="S0", t="T0", v="V0"):
        return verdict[f"{s}|{t}|{v}"]["original"]["false_eligible_rate"]

    flagged = []
    s_rank = sorted(SENTENCE_VARIANTS, key=lambda s: (-round(cv["sentence"][s]["macro_f1"], 6), s))
    s_best = next((s for s in s_rank if fe(s=s) <= base_fe + 1e-12), "S0")
    flagged += [f"문장 {s}" for s in s_rank if fe(s=s) > base_fe + 1e-12 and cv["sentence"][s]["macro_f1"] > cv["sentence"]["S0"]["macro_f1"]]
    t_rank = sorted(TYPE_VARIANTS, key=lambda t: (-round(cv["type"][t]["macro_f1"], 6), t))
    t_best = next((t for t in t_rank if fe(t=t) <= base_fe + 1e-12), "T0")
    flagged += [f"유형 {t}" for t in t_rank if fe(t=t) > base_fe + 1e-12 and cv["type"][t]["macro_f1"] > cv["type"]["T0"]["macro_f1"]]
    v_rank = sorted(ADOPTABLE_VALUES, key=lambda v: (-round(verdict[f"{s_best}|{t_best}|{v}"]["original"]["agreement"], 6), v))
    v_best = next((v for v in v_rank if fe(s_best, t_best, v) <= base_fe + 1e-12), "V0")
    flagged += [f"값 {v}" for v in v_rank if fe(s_best, t_best, v) > base_fe + 1e-12
                and verdict[f"{s_best}|{t_best}|{v}"]["original"]["agreement"] > verdict[f"{s_best}|{t_best}|V0"]["original"]["agreement"]]
    # 고른 조합 자체가 기준보다 오충족률이 높으면 값 → 유형 → 문장 순서로 기본으로 되돌린다
    combo = [s_best, t_best, v_best]
    for i, default in ((2, "V0"), (1, "T0"), (0, "S0")):
        if fe(*combo) <= base_fe + 1e-12:
            break
        flagged.append(f"조합 {'·'.join(combo)} (오충족률 상승 → {default}로 되돌림)")
        combo[i] = default
    cat_keys = [k for k in cv["category"] if not k.startswith("rules_alone")]
    cat_best = max(cat_keys, key=lambda k: (round(cv["category"][k]["macro_f1"], 6), round(cv["category"][k]["micro_f1"], 6)))
    return {"sentence": combo[0], "type": combo[1], "value": combo[2], "category": cat_best, "flagged": flagged,
            "base_false_eligible_rate": base_fe}


# ---------------------------------------------------------------- 최종 학습·test 1번

def train_final(data: dict, chosen: dict) -> dict:
    sent_dev, cond_dev, docs_dev = data["sent_dev"], data["cond_dev"], data["docs_dev"]
    keep = sentence_train_filter(chosen["sentence"])
    train_s = [r for r in sent_dev if keep(r)]
    sentence = pipeline(BASE["sentence_C"], 60000).fit([r["x"] for r in train_s], [r["y"] for r in train_s])
    type_model = pipeline(BASE["type_C"], 30000).fit([r["x"] for r in cond_dev], [r["y"] for r in cond_dev])
    rare_types = data["cv"]["type"]["rare_types"]
    rule_types = {"T0": [], "T1": rare_types, "T2": sorted(VD.TYPE_KEYWORDS)}[chosen["type"]]
    type_rules = select_type_rules(cond_dev, rule_types)
    input_variant, cw, c_text, th_mode, mode = chosen["category"].split("|")
    C = float(c_text.split("=")[1])
    docs = [d for d in docs_dev if d["x"]]
    texts = [doc_text(d["x"], input_variant) for d in docs]
    Y = E.to_matrix([d["y"] for d in docs])
    fitted = fit_category(C, texts, Y, cw == "balanced")
    # 임계값은 dev 교차검증 확률(fold 밖 예측)로 고른다
    fold_c = np.array([data["fold_of"][d["parent"]] for d in docs])
    probs = np.zeros(Y.shape)
    for k in range(K):
        tr, va = np.where(fold_c != k)[0], np.where(fold_c == k)[0]
        f = fit_category(C, [texts[i] for i in tr], Y[tr], cw == "balanced")
        probs[np.ix_(va, f["present"])] = f["model"].predict_proba([texts[i] for i in va])
    thresholds = (np.full(len(E.CATEGORIES), choose_global_threshold(probs, [d["y"] for d in docs])) if th_mode == "global"
                  else choose_class_thresholds(probs, Y))
    cat_rules = select_category_rules(texts, Y) if mode != "none" else {}
    return {"sentence": sentence, "type": type_model, "type_rules": type_rules,
            "category": {**fitted, "thresholds": thresholds.tolist(), "rules": cat_rules, "rule_mode": mode, "input": input_variant},
            "value": chosen["value"], "sentence_variant": chosen["sentence"], "type_variant": chosen["type"],
            "counts": {"sentences": len(train_s), "conditions": len(cond_dev), "documents": len(docs)}}


def baseline_models(data: dict) -> dict:
    """이전 보고서 (b)(c) 모델과 같은 설정 (S0·T0·V0, 분야 공고 전체·C=16·임계값 0.3·규칙 없음)."""
    sent_dev, cond_dev, docs_dev = data["sent_dev"], data["cond_dev"], data["docs_dev"]
    sentence = pipeline(BASE["sentence_C"], 60000).fit([r["x"] for r in sent_dev], [r["y"] for r in sent_dev])
    type_model = pipeline(BASE["type_C"], 30000).fit([r["x"] for r in cond_dev], [r["y"] for r in cond_dev])
    docs = [d for d in docs_dev if d["x"]]
    fitted = fit_category(BASE["category_C"], [d["x"] for d in docs], E.to_matrix([d["y"] for d in docs]), True)
    return {"sentence": sentence, "type": type_model, "type_rules": {},
            "category": {**fitted, "thresholds": [BASE["category_threshold"]] * len(E.CATEGORIES), "rules": {}, "rule_mode": "none", "input": "full"},
            "value": "V0", "sentence_variant": "S0", "type_variant": "T0"}


def predict_category(models: dict, texts_full: list[str]) -> np.ndarray:
    cat = models["category"]
    texts = [doc_text(t, cat["input"]) for t in texts_full]
    probs = np.zeros((len(texts), len(E.CATEGORIES)))
    probs[:, cat["present"]] = cat["model"].predict_proba(texts)
    rule_pred = apply_category_rules(texts, cat["rules"]) if cat["rules"] else None
    return combine_category(probs, np.array(cat["thresholds"]), rule_pred, cat["rule_mode"])


def evaluate_test(models: dict, data: dict) -> dict:
    sent_test, cond_test, docs_test = data["sent_test"], data["cond_test"], data["docs_test"]
    out = {}
    s_gold = [r["y"] for r in sent_test]
    s_pred = list(models["sentence"].predict([r["x"] for r in sent_test]))
    out["sentence"] = single_scores(s_gold, s_pred, E.SENTENCE_LABELS)
    out["sentence"]["eligibility_recall"] = float(np.mean([p in ELIG for g, p in zip(s_gold, s_pred) if g in ELIG]))
    t_gold = [r["y"] for r in cond_test]
    t_model = list(models["type"].predict([r["x"] for r in cond_test]))
    t_pred = [apply_type_rules(r["x"], models["type_rules"]) or m for r, m in zip(cond_test, t_model)]
    out["type"] = single_scores(t_gold, t_pred, sorted(set(t_gold)))
    docs = [d for d in docs_test if d["x"]]
    pred = predict_category(models, [d["x"] for d in docs])
    out["category"] = E.category_scores([d["y"] for d in docs], pred)
    for key, labels_key in (("sentence", None), ("type", None), ("category", None)):
        rows = out[key]["per_label"]
        out[key]["macro_f1_support5"] = float(np.mean([r["f1"] for r in rows if r["support"] >= E.SMALL_SUPPORT])) if any(r["support"] >= E.SMALL_SUPPORT for r in rows) else 0.0
        if key != "category":
            out[key]["micro_f1"] = out[key]["accuracy"]
    return out


def stage_pairs(models: dict, data: dict, programs: list[dict], stage: str) -> list[dict]:
    """A2: (a) 모델 전체 / (b) 정답 문장 + 모델 유형·값 / (c) 정답 문장·유형 + 모델 값 / (ceiling) 정답 판정식."""
    reference = E.load_reference()
    text_of = {d["parent"]: d["x"] for d in data["docs_test"]}
    gold_by_parent = defaultdict(list)
    for c in data["gold_conditions"]:
        gold_by_parent[c["parent_id"]].append(c)
    out = []
    cache = {}
    for pr in programs:
        parent = pr["parent_id"]
        if not text_of.get(parent):
            continue
        if parent not in cache:
            if stage == "a":
                texts = [t for _, t in split_sentences([text_of[parent]])]
                labels = models["sentence"].predict(texts) if texts else []
                elig = [(lab, t) for lab, t in zip(labels, texts) if lab in ELIG]
                mtypes = list(models["type"].predict([t for _, t in elig])) if elig else []
                items = [(parent, "제외" if lab == "자격-제외" else "필수", apply_type_rules(t, models["type_rules"]) or mt, t)
                         for (lab, t), mt in zip(elig, mtypes)]
                cache[parent] = make_conditions(parent, items, models["value"])
            elif stage == "b":
                golds = [c for c in gold_by_parent[parent] if c["evidence"].strip()]
                mtypes = list(models["type"].predict([c["evidence"] for c in golds])) if golds else []
                items = [(c["program_id"], c["kind"], apply_type_rules(c["evidence"], models["type_rules"]) or mt, c["evidence"])
                         for c, mt in zip(golds, mtypes)]
                cache[parent] = make_conditions(parent, items, models["value"])
            elif stage == "c":
                conds = []
                for c in gold_by_parent[parent]:
                    text = c["evidence"] or c["expr_text"]
                    exprs = value_conditions(c["cond_type"], c["kind"], text, models["value"])
                    for ct, expr, _ in exprs:
                        conds.append({**c, "expr": json.dumps(expr, ensure_ascii=False)})
                cache[parent] = conds
            else:
                cache[parent] = gold_by_parent[parent]
        for prof in data["profiles"]:
            key = (prof["profile_id"], pr["program_id"])
            if key not in data["verdicts"]:
                continue
            verdict, fails, unknown = reference.judge(cache[parent], prof, pr["program_id"], parent)
            out.append({"original": data["verdicts"][key], "fixed": data["fixed"].get(key), "autofix": data["autofix"].get(key), "auto": verdict,
                        "parent": parent, "program": pr["program_id"], "profile": prof["profile_id"]})
    return out


def a3_breakdown(pairs: list[dict], data: dict) -> dict:
    """정답 '신청 불가' → 예측 '확인 필요' 쌍을 정답의 불가 사유 조건 유형별로 센다 (판정정답 fail_conds)."""
    cond_type = {c["cond_id"]: c["cond_type"] for c in data["gold_conditions"]}
    fail_of = {(r["profile_id"], r["program_id"]): r["fail_conds"] for r in csv.DictReader((GOLD / "verdicts.csv").open(encoding="utf-8-sig"))}
    hits = [x for x in pairs if x["original"] == "신청 불가" and x["auto"] == "확인 필요"]
    by_type_pairs, by_type_programs, by_combo = Counter(), defaultdict(set), Counter()
    for x in hits:
        ids = [i.strip() for i in fail_of.get((x["profile"], x["program"]), "").replace(";", ",").split(",") if i.strip()]
        types = sorted({cond_type.get(i, "?") for i in ids}) or ["(사유 없음)"]
        by_combo["+".join(types)] += 1
        for t in types:
            by_type_pairs[t] += 1
            by_type_programs[t].add(x["program"])
    return {"n_pairs": len(hits), "n_programs": len({x["program"] for x in hits}), "n_parents": len({x["parent"] for x in hits}),
            "by_type": {t: {"pairs": n, "programs": len(by_type_programs[t])} for t, n in by_type_pairs.most_common()},
            "by_combo": dict(by_combo.most_common(15))}


def save_candidate(models: dict, chosen: dict, cv: dict) -> list[str]:
    CANDIDATE_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(models["sentence"], CANDIDATE_DIR / "sentence_label.joblib", compress=3)
    joblib.dump(models["type"], CANDIDATE_DIR / "condition_type.joblib", compress=3)
    cat = models["category"]
    joblib.dump({"model": cat["model"], "present": cat["present"], "classes": E.CATEGORIES, "thresholds": cat["thresholds"],
                 "input": cat["input"]}, CANDIDATE_DIR / "category.joblib", compress=3)
    rules = {"type_rules": {t: [w for w, _ in ws] for t, ws in models["type_rules"].items()},
             "category_rules": {c: [[w, k] for w, k, _ in ws] for c, ws in cat["rules"].items()},
             "category_rule_mode": cat["rule_mode"], "value_variant": models["value"]}
    (CANDIDATE_DIR / "rules.json").write_text(json.dumps(rules, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    meta = {"date": date.today().isoformat(), "status": "후보 (사이트에 연결하지 않음)", "trained_on": "300건 정답세트 dev",
            "chosen": chosen, "base": BASE, "counts": models["counts"],
            "note": "ml/extract.py는 eligibility_v1을 쓴다. 이 폴더는 experiment_macro.py 결과 보관용이다."}
    (CANDIDATE_DIR / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return sorted(p.name for p in CANDIDATE_DIR.iterdir())


# ---------------------------------------------------------------- 실행

def load_all() -> dict:
    groups = notice_groups()
    sentences = load_sentence_rows()
    conditions = E.load_conditions()
    documents = E.load_documents()
    programs = list(csv.DictReader((GOLD / "programs_summary.csv").open(encoding="utf-8-sig")))
    verdicts, fixed, autofix = load_verdicts()
    dev_parents = sorted({d["parent"] for d in documents if d["split"] == "dev"} | {p["parent_id"] for p in programs if p["split"] == "dev"})
    sent_dev = [r for r in sentences if r["split"] == "dev"]
    fold_of = make_folds(dev_parents, sent_dev, groups)
    return {
        "groups": groups, "fold_of": fold_of,
        "sent_dev": sent_dev, "sent_test": [r for r in sentences if r["split"] == "test"],
        "cond_dev": [r for r in conditions if r["split"] == "dev"], "cond_test": [r for r in conditions if r["split"] == "test"],
        "docs_dev": [d for d in documents if d["split"] == "dev"], "docs_test": [d for d in documents if d["split"] == "test"],
        "programs_dev": [p for p in programs if p["split"] == "dev"], "programs_test": [p for p in programs if p["split"] == "test"],
        "profiles": json.loads((GOLD / "profiles.json").read_text(encoding="utf-8")),
        "gold_conditions": load_gold_conditions(), "verdicts": verdicts, "fixed": fixed, "autofix": autofix,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dev-only", action="store_true")
    parser.add_argument("--render-only", action="store_true")
    parser.add_argument("--rescore", action="store_true",
                        help="이미 고른 설정(JSON의 chosen)을 그대로 다시 학습해 판정 점수만 수정 후 정답 기준으로 다시 잰다 (설정은 바꾸지 않음)")
    args = parser.parse_args()
    if args.render_only:
        write_report(json.loads(OUT_JSON.read_text(encoding="utf-8")))
        return
    if args.rescore:
        rescore()
        return
    data = load_all()
    n_groups = len({data["groups"].get(p[:4], p[:4]) for p in data["fold_of"]})
    log(f"dev 문장 {len(data['sent_dev'])} · 조건 {len(data['cond_dev'])} · 원공고 {len(data['docs_dev'])} · 공고 그룹 {n_groups}")
    cv = run_cv(data)
    data["cv"] = cv
    chosen = choose(cv)
    log(f"고른 설정: {chosen}")
    payload = {"date": date.today().isoformat(), "base": BASE, "cv": cv, "chosen": chosen,
               "dev_counts": {"sentences": len(data["sent_dev"]), "conditions": len(data["cond_dev"]),
                              "documents": len(data["docs_dev"]), "groups": n_groups}}
    if args.dev_only:
        OUT_JSON.with_suffix(".dev.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8", newline="\n")
        return

    # ---- test 1번
    log("최종 학습 (dev 전체)")
    final = train_final(data, chosen)
    base = baseline_models(data)
    log("test 평가")
    tests = {"final": evaluate_test(final, data), "baseline": evaluate_test(base, data)}
    programs = data["programs_test"]
    stages = {}
    for name, models in (("baseline", base), ("final", final)):
        stages[name] = {}
        for stage in ("a", "b", "c", "ceiling"):
            pairs = stage_pairs(models, data, programs, stage)
            stages[name][stage] = verdict_scores(pairs)
            if stage == "a":
                stages[name]["a3"] = a3_breakdown(pairs, data)
                stages[name]["a_by_batch"] = {b: verdict_scores([x for x in pairs if E.batch_of(x["parent"]) == b]) for b in ("old", "new")}
        log(f"{name}: " + " · ".join(f"{s} {stages[name][s]['original']['agreement']:.3f}/{stages[name][s]['original']['false_eligible_rate']:.3f}"
                                     for s in ("a", "b", "c", "ceiling")))
    files = save_candidate(final, chosen, cv)
    payload.update({"test": tests, "stages": stages, "candidate_files": files,
                    "test_counts": {"sentences": len(data["sent_test"]), "conditions": len(data["cond_test"]),
                                    "documents": len([d for d in data["docs_test"] if d["x"]]), "programs": len(programs)}})
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8", newline="\n")
    write_report(payload)
    log("끝")


def rescore() -> None:
    """사용자 승인 정답 수정(2026-12-02) 뒤 점수를 수정 전·후 두 기준으로 보고하기 위한 재채점.
    설정·규칙·임계값은 저장된 결과(chosen)를 그대로 쓰고 같은 dev로 같은 순서로 다시 학습한다(결정적).
    수정 전 기준 점수가 저장된 값과 같은지 확인해 같은 모델임을 보인다."""
    payload = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    data = load_all()
    data["cv"] = payload["cv"]
    chosen = payload["chosen"]
    final, base = train_final(data, chosen), baseline_models(data)
    tests = {"final": evaluate_test(final, data), "baseline": evaluate_test(base, data)}
    for name in ("final", "baseline"):
        for task in ("category", "sentence", "type"):
            old, new = payload["test"][name][task]["macro_f1"], tests[name][task]["macro_f1"]
            if abs(old - new) > 1e-9:
                raise SystemExit(f"재학습 모델이 저장된 결과와 다르다: {name} {task} {old} ≠ {new}")
    stages = {}
    for name, models in (("baseline", base), ("final", final)):
        stages[name] = {}
        for stage in ("a", "b", "c", "ceiling"):
            pairs = stage_pairs(models, data, data["programs_test"], stage)
            stages[name][stage] = verdict_scores(pairs)
            if stage == "a":
                stages[name]["a3"] = a3_breakdown(pairs, data)
                stages[name]["a_by_batch"] = {b: verdict_scores([x for x in pairs if E.batch_of(x["parent"]) == b]) for b in ("old", "new")}
        for stage in ("a", "b", "c", "ceiling"):
            old, new = payload["stages"][name][stage]["original"], stages[name][stage]["original"]
            if (old["agreement"], old["false_eligible"]) != (new["agreement"], new["false_eligible"]):
                raise SystemExit(f"수정 전 기준 점수가 저장된 값과 다르다: {name} {stage}")
        log(f"{name}: " + " · ".join(f"{s} 수정 전 {stages[name][s]['original']['agreement']:.3f} / 수정 후 {stages[name][s]['fixed']['agreement']:.3f}"
                                     for s in ("a", "b", "c", "ceiling")))
    payload["stages"] = stages
    payload["rescored"] = {"date": date.today().isoformat(), "note": "verdict_corrections.csv(R1) 적용 뒤 같은 모델로 판정만 다시 채점"}
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8", newline="\n")
    write_report(payload)


# ---------------------------------------------------------------- 보고서

def f3(x) -> str:
    return "-" if x is None else f"{x:.3f}"


def pct(x) -> str:
    return "-" if x is None else f"{x * 100:.1f}%"


def write_report(payload: dict) -> None:
    md = REPORT_MD.read_text(encoding="utf-8")
    tail = ""
    if MARK_BEGIN in md:
        md, rest = md.split(MARK_BEGIN, 1)
        md = md.rstrip() + "\n"
        tail = rest.split(MARK_END, 1)[1].lstrip("\n") if MARK_END in rest else ""  # 뒤에 붙은 후속 보고(experiment_followup.py)는 남긴다
    audit = json.loads(AUDIT_JSON.read_text(encoding="utf-8"))
    md += "\n" + MARK_BEGIN + "\n" + render(payload, audit) + "\n" + MARK_END + "\n" + ("\n" + tail if tail else "")
    REPORT_MD.write_text(md, encoding="utf-8", newline="\n")


def render(payload: dict, audit: dict) -> str:
    from ml.experiment_macro_report import render as _render
    return _render(payload, audit)


if __name__ == "__main__":
    main()
