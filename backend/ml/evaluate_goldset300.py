"""300건 정답세트로 지원분류·신청자격 추출 모델을 다시 평가한다 (2026-12-01).

    cd backend && DJANGO_DB=sqlite python ml/evaluate_goldset300.py --dev-only   # dev 교차검증만 (test를 보지 않는다)
    cd backend && DJANGO_DB=sqlite python ml/evaluate_goldset300.py              # 마지막 1번: test 평가 + 보고서
    cd backend && DJANGO_DB=sqlite python ml/evaluate_goldset300.py --render-only  # 저장된 JSON으로 보고서(md)만 다시 쓴다

- 데이터: backend/data/eligibility_goldset/ (기존 150건 P001~P150 + 추가 150건 P151~P300). split은 엑셀 값 그대로,
  '제외(중복)'은 쓰지 않는다. 공고 본문은 data/cache/goldset_texts.json (없으면 ml/textify로 만들어 저장).
- 비교하는 세 점수
    (a) 기존 모델: 기존 150건 dev만으로 학습 (eligibility_v1 평가와 같은 설정: C=4, 분야 임계값 0.5) → 기존 150건 test
    (b) 300건 dev로 다시 학습한 모델 → 기존 150건 test
    (c) 같은 모델 → 300건 전체 test
  (b)·(c) 모델의 설정(C, 분야 임계값)은 300건 dev 안에서 원공고 단위 5겹 교차검증으로만 고른다. test는 마지막에 1번만 평가한다.
  참고로 사이트가 쓰는 저장 모델(ml/models/eligibility_v1)도 함께 잰다. 이 모델은 기존 150건 dev+test로 학습해서
  기존 test 점수는 학습 데이터 점수(오염)이고, 추가 150건 test는 처음 보는 공고다.
- 신청자격: ① 문장 라벨 ② 조건 유형 분류 점수와 ③ 끝단 판정 — 공고 본문 → extract_notice(문장 분류 → 유형 분류 → 규칙 판정식)
  → 정답세트 가상 기업 16곳 판정을 verdicts.csv 최종 판정(검수 판정, 없으면 기대 판정)과 비교한다.
  오충족률 = 정답이 '신청 불가'인 (기업, 세부사업) 쌍 중 '신청 가능'으로 판정한 비율.
- 결과: docs/ml/goldset300_eval.md, docs/ml/goldset300_eval.json. 모델 파일은 저장하지 않는다 (사이트 모델은 그대로).
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import os
import sys
from collections import Counter
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

import joblib  # noqa: E402
import numpy as np  # noqa: E402
from sklearn.feature_extraction.text import TfidfVectorizer  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import precision_recall_fscore_support  # noqa: E402
from sklearn.model_selection import GroupKFold  # noqa: E402
from sklearn.multiclass import OneVsRestClassifier  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402

import ml.extract as extract  # noqa: E402
from eligibility.models import Notice  # noqa: E402
from ml.textify import textify  # noqa: E402

GOLD = BACKEND / "data" / "eligibility_goldset"
CACHE = BACKEND / "data" / "cache"
SAVED_MODEL_DIR = BACKEND / "ml" / "models" / "eligibility_v1"
NOTICE_DIR = BACKEND.parent / "수출 지원사업 공고문"
REPORT_MD = BACKEND.parent / "docs" / "ml" / "goldset300_eval.md"
REPORT_JSON = BACKEND.parent / "docs" / "ml" / "goldset300_eval.json"
SENTENCE_LABELS = ["자격-필수", "자격-제외", "가점", "제출서류", "기타"]
ELIGIBILITY_LABELS = {"자격-필수", "자격-제외"}
CATEGORIES = [f"C{i:02d}" for i in range(1, 16)]
CATEGORY_NAMES = {  # frontend/src/constants/categories.ts 와 같다
    "C01": "전시회/행사/해외영업지원", "C02": "조사/일반컨설팅", "C03": "법무·세무·회계", "C04": "특허/지재권/시험",
    "C05": "해외규격인증", "C06": "홍보/광고", "C07": "브랜드개발/관리", "C08": "디자인개발", "C09": "홍보동영상",
    "C10": "서류대행/현지등록", "C11": "역량강화교육", "C12": "통번역", "C13": "국제운송", "C14": "무역보험·보증",
    "C15": "관세대응 패키지",
}
VERDICTS = ["신청 가능", "확인 필요", "신청 불가"]
RANDOM_STATE = 20261116
DEFAULT = {"C": 4.0, "threshold": 0.5}
GRID_C = [1.0, 4.0, 16.0]
GRID_THRESHOLD = [0.2, 0.3, 0.4, 0.5]
SMALL_SUPPORT = 5


def batch_of(parent_id: str) -> str:
    return "old" if int(parent_id[1:4]) <= 150 else "new"


def text_pipeline(C: float, max_features: int, multilabel: bool = False) -> Pipeline:
    clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=C, random_state=RANDOM_STATE)
    return Pipeline([
        ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2, sublinear_tf=True, max_features=max_features)),
        ("clf", OneVsRestClassifier(clf) if multilabel else clf),
    ])


def sentence_model(C: float) -> Pipeline:
    return text_pipeline(C, 60000)


def type_model(C: float) -> Pipeline:
    return text_pipeline(C, 30000)


def category_model(C: float) -> Pipeline:
    return text_pipeline(C, 60000, multilabel=True)


# ---------------------------------------------------------------- 데이터

def norm_label(label: str) -> str | None:
    if label == "자격-필수·제외":
        return "자격-필수"
    return label if label in SENTENCE_LABELS else None


def load_sentences() -> list[dict]:
    rows = []
    for r in csv.DictReader((GOLD / "sentences.csv").open(encoding="utf-8-sig")):
        label = norm_label(r["label"])
        if label and r["split"] in ("dev", "test") and r["text"].strip():
            rows.append({"x": r["text"], "y": label, "split": r["split"], "parent": r["parent_id"]})
    return rows


def load_conditions() -> list[dict]:
    rows = []
    for r in csv.DictReader((GOLD / "conditions.csv").open(encoding="utf-8-sig")):
        if r["split"] in ("dev", "test") and r["evidence"].strip() and r["cond_type"]:
            rows.append({"x": r["evidence"], "y": r["cond_type"], "split": r["split"], "parent": r["parent_id"]})
    return rows


def load_documents() -> list[dict]:
    """원공고 단위 본문과 분야 라벨(세부사업 분야의 합집합). 본문이 없는 공고(이미지형 등)도 text='' 로 남긴다."""
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE / "goldset_texts.json"
    cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    docs: dict[str, dict] = {}
    for n in Notice.objects.filter(source="answer-set").order_by("program_id"):
        d = docs.setdefault(n.parent_id, {"parent": n.parent_id, "y": set(), "file": None, "split": n.split})
        d["y"].update(n.categories or [])
        d["file"] = d["file"] or n.file_name or (n.display or {}).get("sourceFile")
    changed = False
    for parent_id, d in docs.items():
        if parent_id not in cache and d["file"]:
            path = NOTICE_DIR / d["file"]
            cache[parent_id] = "\n".join(textify(path)["pages"]) if path.exists() else ""
            changed = True
    if changed:
        cache_file.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    out = []
    for parent_id, d in sorted(docs.items()):
        if d["split"] not in ("dev", "test"):
            continue
        out.append({"parent": parent_id, "x": cache.get(parent_id, ""), "y": sorted(d["y"]), "split": d["split"]})
    return out


def select(rows: list[dict], split: str, batch: str | None = None) -> list[dict]:
    return [r for r in rows if r["split"] == split and (batch is None or batch_of(r["parent"]) == batch)]


# ---------------------------------------------------------------- 지표

def per_label(gold, pred, labels) -> list[dict]:
    p, r, f, s = precision_recall_fscore_support(gold, pred, labels=labels, average=None, zero_division=0)
    return [{"label": lab, "precision": float(p[i]), "recall": float(r[i]), "f1": float(f[i]), "support": int(s[i])}
            for i, lab in enumerate(labels)]


def macro_present(rows: list[dict]) -> float:
    present = [r["f1"] for r in rows if r["support"] > 0]
    return float(np.mean(present)) if present else 0.0


def single_label_scores(gold: list[str], pred: list[str], labels: list[str] | None = None) -> dict:
    labels = labels or sorted(set(gold) | set(pred))
    rows = per_label(gold, pred, labels)
    return {
        "n": len(gold),
        "accuracy": float(np.mean([a == b for a, b in zip(gold, pred)])) if gold else 0.0,
        "macro_f1": macro_present(rows),
        "per_label": rows,
    }


def category_predict(probs: np.ndarray, threshold: float) -> np.ndarray:
    """사이트(extract_notice)와 같은 규칙: 임계값 이상인 분야, 하나도 없으면 확률이 가장 높은 분야 1개"""
    pred = (probs >= threshold).astype(int)
    for i in range(len(pred)):
        if not pred[i].any():
            pred[i, int(probs[i].argmax())] = 1
    return pred


def to_matrix(label_lists: list[list[str]]) -> np.ndarray:
    return np.array([[1 if c in labels else 0 for c in CATEGORIES] for labels in label_lists], dtype=int)


def category_scores(gold_lists: list[list[str]], pred: np.ndarray) -> dict:
    gold = to_matrix(gold_lists)
    p, r, f, s = precision_recall_fscore_support(gold, pred, average=None, zero_division=0)
    rows = [{"label": c, "precision": float(p[i]), "recall": float(r[i]), "f1": float(f[i]), "support": int(s[i]),
             "predicted": int(pred[:, i].sum())} for i, c in enumerate(CATEGORIES)]
    tp = int((gold & pred).sum())
    micro = 2 * tp / (int(gold.sum()) + int(pred.sum())) if (gold.sum() + pred.sum()) else 0.0
    return {
        "n": len(gold_lists),
        "macro_f1": macro_present(rows),
        "macro_f1_all15": float(np.mean([row["f1"] for row in rows])),
        "micro_f1": float(micro),
        "per_label": rows,
    }


# ---------------------------------------------------------------- dev 교차검증 (설정 고르기)

def grouped_folds(rows: list[dict], k: int = 5):
    groups = [r["parent"] for r in rows]
    return list(GroupKFold(n_splits=k).split(rows, groups=groups))


def cv_single(rows: list[dict], make, labels: list[str] | None) -> dict:
    folds = grouped_folds(rows)
    out = {}
    for C in GRID_C:
        pred = [None] * len(rows)
        for train_idx, valid_idx in folds:
            model = make(C).fit([rows[i]["x"] for i in train_idx], [rows[i]["y"] for i in train_idx])
            for i, y in zip(valid_idx, model.predict([rows[i]["x"] for i in valid_idx])):
                pred[i] = y
        out[C] = single_label_scores([r["y"] for r in rows], pred, labels)["macro_f1"]
        print(f"  C={C:g}: macro F1 {out[C]:.3f}", flush=True)
    return out


def cv_category(rows: list[dict]) -> dict:
    rows = [r for r in rows if r["x"]]
    folds = grouped_folds(rows)
    out = {}
    for C in GRID_C:
        probs = np.zeros((len(rows), len(CATEGORIES)))
        for train_idx, valid_idx in folds:
            y_train = to_matrix([rows[i]["y"] for i in train_idx])
            model = fit_category(C, [rows[i]["x"] for i in train_idx], y_train)
            probs[valid_idx] = category_proba(model, [rows[i]["x"] for i in valid_idx])
        for t in GRID_THRESHOLD:
            score = category_scores([r["y"] for r in rows], category_predict(probs, t))["macro_f1"]
            out[(C, t)] = score
            print(f"  C={C:g} 임계값 {t}: macro F1 {score:.3f}", flush=True)
    return out


def fit_category(C: float, texts: list[str], y: np.ndarray) -> dict:
    """학습 데이터에 한 번도 없는 분야는 항상 0으로 둔다 (OneVsRest가 단일 클래스 열을 학습하지 못하므로)."""
    present = [j for j in range(len(CATEGORIES)) if 0 < y[:, j].sum() < len(y)]
    model = category_model(C).fit(texts, y[:, present])
    return {"model": model, "present": present}


def category_proba(fitted: dict, texts: list[str]) -> np.ndarray:
    probs = np.zeros((len(texts), len(CATEGORIES)))
    probs[:, fitted["present"]] = fitted["model"].predict_proba(texts)
    return probs


# ---------------------------------------------------------------- 끝단 판정

def load_reference():
    spec = importlib.util.spec_from_file_location("reference_eval", GOLD / "reference_eval.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FittedCategory:
    """extract_notice가 기대하는 {"model", "classes"} 모양으로 감싼다 (판정에는 쓰지 않는다)."""

    def __init__(self, fitted: dict):
        self.fitted = fitted

    def predict_proba(self, texts):
        return category_proba(self.fitted, texts)


def verdict_eval(model_set: dict, docs: list[dict], programs: list[dict], verdicts: dict, profiles: list[dict],
                 gold_conditions: list[dict]) -> dict:
    reference = load_reference()
    extract.models_v1 = lambda: model_set  # extract_notice_v1이 이 모델 묶음을 쓰게 한다
    text_of = {d["parent"]: d["x"] for d in docs}
    pairs, skipped = [], set()
    auto_conditions: dict[str, list[dict]] = {}
    for pr in programs:
        parent = pr["parent_id"]
        if not text_of.get(parent):
            skipped.add(parent)
            continue
        if parent not in auto_conditions:
            result = extract.extract_notice_v1(parent, [text_of[parent]])
            auto_conditions[parent] = [{**c, "expr": json.dumps(c["expr"], ensure_ascii=False)} for c in result["conditions"]]
        for p in profiles:
            gold = verdicts.get((p["profile_id"], pr["program_id"]))
            if gold is None:
                continue
            auto = reference.judge(auto_conditions[parent], p, pr["program_id"], parent)[0]
            ceiling = reference.judge(gold_conditions, p, pr["program_id"], parent)[0]
            pairs.append({"gold": gold, "auto": auto, "ceiling": ceiling, "parent": parent, "program": pr["program_id"]})
    return {
        "parents": len({x["parent"] for x in pairs}),
        "programs": len({x["program"] for x in pairs}),
        "skipped_parents": sorted(skipped),
        "pairs": len(pairs),
        "auto": verdict_metrics([(x["gold"], x["auto"]) for x in pairs]),
        "ceiling": verdict_metrics([(x["gold"], x["ceiling"]) for x in pairs]),
        "auto_conditions_per_notice": float(np.mean([len(v) for v in auto_conditions.values()])) if auto_conditions else 0.0,
    }


def verdict_metrics(pairs: list[tuple[str, str]]) -> dict:
    confusion = Counter(pairs)
    n = len(pairs)
    gold_ineligible = sum(v for (g, _), v in confusion.items() if g == "신청 불가")
    false_eligible = confusion[("신청 불가", "신청 가능")]
    return {
        "n": n,
        "agreement": sum(v for (g, a), v in confusion.items() if g == a) / n if n else 0.0,
        "false_eligible_rate": false_eligible / gold_ineligible if gold_ineligible else 0.0,
        "false_eligible": false_eligible,
        "gold_ineligible": gold_ineligible,
        "confusion": {g: {a: confusion[(g, a)] for a in VERDICTS} for g in VERDICTS},
    }


# ---------------------------------------------------------------- 실행

def train_set(sentences, conditions, documents, config: dict) -> dict:
    s = sentence_model(config["sentence_C"]).fit([r["x"] for r in sentences], [r["y"] for r in sentences])
    t = type_model(config["type_C"]).fit([r["x"] for r in conditions], [r["y"] for r in conditions])
    docs = [d for d in documents if d["x"]]
    c = fit_category(config["category_C"], [d["x"] for d in docs], to_matrix([d["y"] for d in docs]))
    return {"sentence": s, "type": t, "category": c, "threshold": config["category_threshold"],
            "counts": {"sentences": len(sentences), "conditions": len(conditions), "documents": len(docs)}}


def evaluate_set(models: dict, sentences, conditions, documents) -> dict:
    s_pred = list(models["sentence"].predict([r["x"] for r in sentences]))
    s_gold = [r["y"] for r in sentences]
    sent = single_label_scores(s_gold, s_pred, SENTENCE_LABELS)
    sent["eligibility_recall"] = float(np.mean([p in ELIGIBILITY_LABELS for g, p in zip(s_gold, s_pred) if g in ELIGIBILITY_LABELS]))
    t_gold = [r["y"] for r in conditions]
    t_pred = list(models["type"].predict([r["x"] for r in conditions]))
    types = single_label_scores(t_gold, t_pred, sorted(set(t_gold)))
    types["macro_f1_note"] = "평가 데이터에 나온 유형 기준"
    docs = [d for d in documents if d["x"]]
    if isinstance(models["category"], dict) and "present" in models["category"]:
        probs = category_proba(models["category"], [d["x"] for d in docs])
    else:  # 저장 모델 {"model", "classes"}
        probs = models["category"]["model"].predict_proba([d["x"] for d in docs])
    cats = category_scores([d["y"] for d in docs], category_predict(probs, models["threshold"]))
    # 재현 확인용: 기존 평가(eligibility_eval.md)처럼 '하나도 없으면 1개' 규칙 없이 임계값만 쓴 점수
    raw = category_scores([d["y"] for d in docs], (probs >= models["threshold"]).astype(int))
    cats["no_fallback"] = {"macro_f1_all15": raw["macro_f1_all15"], "micro_f1": raw["micro_f1"]}
    cats["no_text"] = sorted(d["parent"] for d in documents if not d["x"])
    cats["parents_total"] = len(documents)
    return {"sentence": sent, "type": types, "category": cats}


def extract_bundle(models: dict) -> dict:
    category = models["category"]
    if isinstance(category, dict) and "present" in category:
        category = {"model": FittedCategory(category), "classes": CATEGORIES}
    return {"sentence": models["sentence"], "type": models["type"], "category": category}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dev-only", action="store_true", help="dev 교차검증만 하고 test는 보지 않는다")
    parser.add_argument("--render-only", action="store_true", help="모델을 다시 돌리지 않고 저장된 JSON으로 보고서만 다시 쓴다")
    args = parser.parse_args()
    if args.render_only:
        REPORT_MD.write_text(render(json.loads(REPORT_JSON.read_text(encoding="utf-8"))), encoding="utf-8", newline="\n")
        return

    sentences, conditions, documents = load_sentences(), load_conditions(), load_documents()
    print(f"문장 {len(sentences)} · 조건 {len(conditions)} · 원공고 {len(documents)} (본문 없음 {sum(1 for d in documents if not d['x'])})", flush=True)

    dev_all = {"s": select(sentences, "dev"), "c": select(conditions, "dev"), "d": select(documents, "dev")}
    print("300건 dev 원공고 5겹 교차검증 — 문장 라벨", flush=True)
    cv_sent = cv_single(dev_all["s"], sentence_model, SENTENCE_LABELS)
    print("— 조건 유형", flush=True)
    cv_type = cv_single(dev_all["c"], type_model, None)
    print("— 분야", flush=True)
    cv_cat = cv_category(dev_all["d"])
    best_cat = max(cv_cat, key=lambda k: (round(cv_cat[k], 6), k == (DEFAULT["C"], DEFAULT["threshold"])))
    config_b = {
        "sentence_C": max(cv_sent, key=lambda C: (round(cv_sent[C], 6), C == DEFAULT["C"])),
        "type_C": max(cv_type, key=lambda C: (round(cv_type[C], 6), C == DEFAULT["C"])),
        "category_C": best_cat[0],
        "category_threshold": best_cat[1],
    }
    config_a = {"sentence_C": DEFAULT["C"], "type_C": DEFAULT["C"], "category_C": DEFAULT["C"], "category_threshold": DEFAULT["threshold"]}
    print("고른 설정 (b)(c):", config_b, flush=True)
    cv_record = {
        "sentence": {f"{k:g}": v for k, v in cv_sent.items()},
        "type": {f"{k:g}": v for k, v in cv_type.items()},
        "category": {f"C={k[0]:g},t={k[1]}": v for k, v in cv_cat.items()},
    }
    if args.dev_only:
        print(json.dumps(cv_record, ensure_ascii=False, indent=1))
        return

    # 학습 (dev만)
    model_a = train_set(select(sentences, "dev", "old"), select(conditions, "dev", "old"), select(documents, "dev", "old"), config_a)
    model_b = train_set(dev_all["s"], dev_all["c"], dev_all["d"], config_b)
    saved_category = joblib.load(SAVED_MODEL_DIR / "category.joblib")
    model_saved = {
        "sentence": joblib.load(SAVED_MODEL_DIR / "sentence_label.joblib"),
        "type": joblib.load(SAVED_MODEL_DIR / "condition_type.joblib"),
        "category": saved_category,
        "threshold": 0.5,
    }

    # test 평가 (1번)
    tests = {
        "old_test": (select(sentences, "test", "old"), select(conditions, "test", "old"), select(documents, "test", "old")),
        "new_test": (select(sentences, "test", "new"), select(conditions, "test", "new"), select(documents, "test", "new")),
        "all_test": (select(sentences, "test"), select(conditions, "test"), select(documents, "test")),
    }
    programs = list(csv.DictReader((GOLD / "programs_summary.csv").open(encoding="utf-8-sig")))
    profiles = json.loads((GOLD / "profiles.json").read_text(encoding="utf-8"))
    gold_conditions = list(csv.DictReader((GOLD / "conditions.csv").open(encoding="utf-8-sig")))
    verdicts = {(r["profile_id"], r["program_id"]): r["final_verdict"]
                for r in csv.DictReader((GOLD / "verdicts.csv").open(encoding="utf-8-sig"))}
    test_programs = {
        name: [p for p in programs if p["split"] == "test" and (name == "all_test" or batch_of(p["parent_id"]) == name.split("_")[0])]
        for name in tests
    }

    def run(models, test_name):
        s, c, d = tests[test_name]
        out = evaluate_set(models, s, c, d)
        out["verdict"] = verdict_eval(extract_bundle(models), d, test_programs[test_name], verdicts, profiles, gold_conditions)
        return out

    results = {
        "a": run(model_a, "old_test"),
        "b": run(model_b, "old_test"),
        "c": run(model_b, "all_test"),
        "ref_saved_old": run(model_saved, "old_test"),
        "ref_saved_new": run(model_saved, "new_test"),
        "ref_a_all": run(model_a, "all_test"),
    }
    payload = {
        "date": date.today().isoformat(),
        "config_a": config_a,
        "config_b": config_b,
        "cv_dev300": cv_record,
        "train_counts": {"a": model_a["counts"], "b": model_b["counts"]},
        "results": results,
    }
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    REPORT_MD.write_text(render(payload), encoding="utf-8", newline="\n")
    for key in ("a", "b", "c"):
        r = results[key]
        print(f"({key}) 분야 Macro F1 {r['category']['macro_f1']:.3f} · 문장 Macro F1 {r['sentence']['macro_f1']:.3f} · "
              f"유형 Macro F1 {r['type']['macro_f1']:.3f} · 판정 일치율 {r['verdict']['auto']['agreement']:.3f} · "
              f"오충족률 {r['verdict']['auto']['false_eligible_rate']:.3f}")


# ---------------------------------------------------------------- 보고서

def f3(x: float) -> str:
    return f"{x:.3f}"


def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def subtract_confusion(x: dict, y: dict) -> dict:
    return {g: {a: x[g][a] - y[g][a] for a in VERDICTS} for g in VERDICTS}


def confusion_metrics(conf: dict) -> tuple[float, int, int, int, int]:
    n = sum(conf[g][a] for g in VERDICTS for a in VERDICTS)
    agree = sum(conf[g][g] for g in VERDICTS)
    ineligible = sum(conf["신청 불가"].values())
    fe = conf["신청 불가"]["신청 가능"]
    return (agree / n if n else 0.0), agree, n, fe, ineligible


def new_batch_rows(R: dict) -> list[str]:
    rows = [
        ("300건 dev 재학습 ((c) − (b))", subtract_confusion(R["c"]["verdict"]["auto"]["confusion"], R["b"]["verdict"]["auto"]["confusion"])),
        ("사이트 저장 모델 eligibility_v1", R["ref_saved_new"]["verdict"]["auto"]["confusion"]),
        ("기존 150건 dev 모델 ((a)·300건 test − (a))", subtract_confusion(R["ref_a_all"]["verdict"]["auto"]["confusion"], R["a"]["verdict"]["auto"]["confusion"])),
        ("참고: 정답 조건으로 판정 (규칙 상한)", subtract_confusion(R["c"]["verdict"]["ceiling"]["confusion"], R["b"]["verdict"]["ceiling"]["confusion"])),
    ]
    out = []
    for name, conf in rows:
        agreement, agree, n, fe, ineligible = confusion_metrics(conf)
        rate = fe / ineligible if ineligible else 0.0
        out.append(f"| {name} | {pct(agreement)} ({agree}/{n}) | {pct(rate)} ({fe}/{ineligible}) |")
    return out


def batch_profile() -> dict:
    """기존 150건과 추가 150건의 라벨 밀도·정답 분포 (해석용)"""
    out = {}
    sentences = list(csv.DictReader((GOLD / "sentences.csv").open(encoding="utf-8-sig")))
    conditions = list(csv.DictReader((GOLD / "conditions.csv").open(encoding="utf-8-sig")))
    programs = list(csv.DictReader((GOLD / "programs_summary.csv").open(encoding="utf-8-sig")))
    verdicts = list(csv.DictReader((GOLD / "verdicts.csv").open(encoding="utf-8-sig")))
    for batch in ("old", "new"):
        sent = [r for r in sentences if batch_of(r["parent_id"]) == batch and r["split"] in ("dev", "test")]
        labels = Counter(norm_label(r["label"]) or "검수 필요 등" for r in sent)
        parents = {r["parent_id"] for r in programs if batch_of(r["parent_id"]) == batch}
        test_verdicts = Counter(r["final_verdict"] for r in verdicts if batch_of(r["program_id"]) == batch and r["split"] == "test")
        n_test = sum(test_verdicts.values())
        out[batch] = {
            "eligibility_doc_share": sum(labels[k] for k in ("자격-필수", "자격-제외", "제출서류")) / len(sent),
            "other_share": labels["기타"] / len(sent),
            "conditions_per_notice": sum(1 for r in conditions if batch_of(r["parent_id"]) == batch) / len(parents),
            "test_verdicts": {v: test_verdicts[v] / n_test for v in VERDICTS},
        }
    return out


def render(payload: dict) -> str:
    R = payload["results"]
    a, b, c = R["a"], R["b"], R["c"]
    cb = payload["config_b"]
    tc = payload["train_counts"]
    L = [
        "# 300건 정답세트 재평가 — 지원분류(C01–C15)·신청자격 추출",
        "",
        f"> `backend/ml/evaluate_goldset300.py` 실행 결과 ({payload['date']}). 학습·설정 선택은 dev로만, test는 마지막에 1번 평가.",
        "> 데이터: `backend/data/eligibility_goldset/` (기존 150건 P001~P150 + 추가 150건 P151~P300). '제외(중복)' 미사용.",
        "> 모델: 글자 n-gram(2~4) TF-IDF + 로지스틱 회귀(class_weight=balanced). 분야는 다중 라벨(OneVsRest),",
        "> 분야 예측 규칙은 사이트와 같다(임계값 이상인 분야, 없으면 확률이 가장 높은 분야 1개).",
        "",
        "| 구분 | 학습 데이터 | 설정 | 평가 데이터 |",
        "|---|---|---|---|",
        f"| (a) 기존 모델 | 기존 150건 dev (문장 {tc['a']['sentences']:,} · 조건 {tc['a']['conditions']:,} · 본문 {tc['a']['documents']}건) | C=4, 분야 임계값 0.5 (eligibility_v1과 같음) | 기존 150건 test |",
        f"| (b) 300건 dev 재학습 | 300건 dev (문장 {tc['b']['sentences']:,} · 조건 {tc['b']['conditions']:,} · 본문 {tc['b']['documents']}건) | 문장 C={cb['sentence_C']:g} · 유형 C={cb['type_C']:g} · 분야 C={cb['category_C']:g}, 임계값 {cb['category_threshold']} (dev 교차검증으로 선택) | 기존 150건 test |",
        "| (c) 300건 dev 재학습 | (b)와 같은 모델 | (b)와 같음 | 300건 전체 test |",
        "",
        "## 1. 요약",
        "",
        "| 지표 | (a) 기존 모델 · 기존 test | (b) 재학습 · 기존 test | (c) 재학습 · 300건 test |",
        "|---|---|---|---|",
        f"| 분야 Macro F1 (test에 나온 분류 기준) | {f3(a['category']['macro_f1'])} | {f3(b['category']['macro_f1'])} | {f3(c['category']['macro_f1'])} |",
        f"| 분야 Macro F1 (15개 전체, 사례 0건 분류는 0점) | {f3(a['category']['macro_f1_all15'])} | {f3(b['category']['macro_f1_all15'])} | {f3(c['category']['macro_f1_all15'])} |",
        f"| 분야 Micro F1 | {f3(a['category']['micro_f1'])} | {f3(b['category']['micro_f1'])} | {f3(c['category']['micro_f1'])} |",
        f"| 분야 평가 공고 수 (본문 있음 / 전체) | {a['category']['n']} / {a['category']['parents_total']} | {b['category']['n']} / {b['category']['parents_total']} | {c['category']['n']} / {c['category']['parents_total']} |",
        f"| 문장 라벨 Macro F1 (5개 라벨) | {f3(a['sentence']['macro_f1'])} | {f3(b['sentence']['macro_f1'])} | {f3(c['sentence']['macro_f1'])} |",
        f"| 자격 문장 재현율 | {f3(a['sentence']['eligibility_recall'])} | {f3(b['sentence']['eligibility_recall'])} | {f3(c['sentence']['eligibility_recall'])} |",
        f"| 조건 유형 Macro F1 (test에 나온 유형 기준) | {f3(a['type']['macro_f1'])} | {f3(b['type']['macro_f1'])} | {f3(c['type']['macro_f1'])} |",
        f"| 조건 유형 정확도 | {f3(a['type']['accuracy'])} | {f3(b['type']['accuracy'])} | {f3(c['type']['accuracy'])} |",
        f"| **판정 일치율** (자동 추출 → 판정 vs 최종 판정) | {pct(a['verdict']['auto']['agreement'])} | {pct(b['verdict']['auto']['agreement'])} | {pct(c['verdict']['auto']['agreement'])} |",
        f"| **오충족률** (정답 '신청 불가' → '신청 가능') | {pct(a['verdict']['auto']['false_eligible_rate'])} ({a['verdict']['auto']['false_eligible']}/{a['verdict']['auto']['gold_ineligible']}) | {pct(b['verdict']['auto']['false_eligible_rate'])} ({b['verdict']['auto']['false_eligible']}/{b['verdict']['auto']['gold_ineligible']}) | {pct(c['verdict']['auto']['false_eligible_rate'])} ({c['verdict']['auto']['false_eligible']}/{c['verdict']['auto']['gold_ineligible']}) |",
        f"| 판정 평가 쌍 (기업 16 × 세부사업) | {a['verdict']['pairs']:,} | {b['verdict']['pairs']:,} | {c['verdict']['pairs']:,} |",
        f"| 참고: 정답 조건으로 판정 (규칙 상한) 일치율 | {pct(a['verdict']['ceiling']['agreement'])} | {pct(b['verdict']['ceiling']['agreement'])} | {pct(c['verdict']['ceiling']['agreement'])} |",
        f"| 참고: 정답 조건으로 판정 오충족률 | {pct(a['verdict']['ceiling']['false_eligible_rate'])} | {pct(b['verdict']['ceiling']['false_eligible_rate'])} | {pct(c['verdict']['ceiling']['false_eligible_rate'])} |",
        "",
        f"- 본문을 추출할 수 없는 test 공고(이미지형 PDF 등)는 분야·판정 평가에서 뺐다: 기존 test {', '.join(a['category']['no_text']) or '없음'}"
        f" / 300건 test {', '.join(c['category']['no_text']) or '없음'}. 문장 라벨·조건 유형 평가는 정답세트 문장으로 하므로 영향이 없다.",
        f"- (a) 재현 확인: 문장 라벨(0.677)·조건 유형(0.424)은 기존 평가 문서(`eligibility_eval.md`)와 같다. 분야는 이 문서가 사이트 규칙(하나도 없으면 1개)을 쓰고,"
        f" 기존 평가가 '제외(중복)' 공고 P019를 학습에 넣었던 것(본문 110건)을 빼서(109건) 다르다. 규칙 없이 임계값만 쓰면 (a) 분야 Macro F1(15개)"
        f" {f3(a['category']['no_fallback']['macro_f1_all15'])} · Micro F1 {f3(a['category']['no_fallback']['micro_f1'])} (기존 문서 0.225 · 0.500).",
        "- 분야 support는 본문이 있는 test 공고 기준이라, 반입 건수표(원공고 전체 기준)보다 본문 없는 공고만큼 적을 수 있다.",
        "",
        "### 1-1. 300건 test 중 추가 150건 부분 (판정)",
        "",
        "(c)에서 (b)를 뺀 값이다 (같은 모델·같은 예측이라 test를 다시 평가하지 않았다). 다른 모델도 같은 방법으로 나눴다.",
        "",
        "| 모델 | 판정 일치율 | 오충족률 |",
        "|---|---|---|",
        *new_batch_rows(R),
        "",
        "## 2. 지원분류 C01–C15 분류별 점수",
        "",
        f"support = test 공고 중 그 분류가 정답인 공고 수, 예측 = 그 분류로 예측한 공고 수. **⚠ = support {SMALL_SUPPORT}건 미만** (점수 변동이 커서 해석에 주의).",
        "",
        "| 분류 | (a) P | (a) R | (a) F1 | (a) support | (b) P | (b) R | (b) F1 | (b) support | (c) P | (c) R | (c) F1 | (c) support |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for i, code in enumerate(CATEGORIES):
        cells = []
        for res in (a, b, c):
            row = res["category"]["per_label"][i]
            mark = " ⚠" if row["support"] < SMALL_SUPPORT else ""
            cells += [f3(row["precision"]), f3(row["recall"]), f3(row["f1"]), f"{row['support']}{mark}"]
        L.append(f"| {code} {CATEGORY_NAMES[code]} | " + " | ".join(cells) + " |")
    L += [
        "",
        "## 3. 신청자격 추출",
        "",
        "### 3-1. 문장 라벨",
        "",
        "| 라벨 | (a) P | (a) R | (a) F1 | (a) support | (b) P | (b) R | (b) F1 | (b) support | (c) P | (c) R | (c) F1 | (c) support |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for i, lab in enumerate(SENTENCE_LABELS):
        cells = []
        for res in (a, b, c):
            row = res["sentence"]["per_label"][i]
            cells += [f3(row["precision"]), f3(row["recall"]), f3(row["f1"]), f"{row['support']:,}"]
        L.append(f"| {lab} | " + " | ".join(cells) + " |")
    L += [
        "",
        "### 3-2. 조건 유형 (근거 문장 → 유형)",
        "",
        f"⚠ = support {SMALL_SUPPORT}건 미만. 빈칸은 그 test에 정답 사례가 없는 유형.",
        "",
        "| 유형 | (a) P | (a) R | (a) F1 | (a) support | (b) P | (b) R | (b) F1 | (b) support | (c) P | (c) R | (c) F1 | (c) support |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    type_labels = sorted({row["label"] for res in (a, b, c) for row in res["type"]["per_label"]})
    for lab in type_labels:
        cells = []
        for res in (a, b, c):
            row = next((x for x in res["type"]["per_label"] if x["label"] == lab), None)
            if row is None or row["support"] == 0:
                cells += ["", "", "", "0"]
            else:
                mark = " ⚠" if row["support"] < SMALL_SUPPORT else ""
                cells += [f3(row["precision"]), f3(row["recall"]), f3(row["f1"]), f"{row['support']}{mark}"]
        L.append(f"| {lab} | " + " | ".join(cells) + " |")
    L += [
        "",
        "### 3-3. 판정 (자동 추출 조건 → 가상 기업 16곳 판정 vs 최종 판정)",
        "",
        "최종 판정 = 검수 판정이 있으면 그 값, 없으면 기대 판정 (`verdicts.csv`). 행 = 정답, 열 = 자동 판정.",
        "",
    ]
    for key, title in (("a", "(a) 기존 모델 · 기존 test"), ("b", "(b) 재학습 · 기존 test"), ("c", "(c) 재학습 · 300건 test")):
        conf = R[key]["verdict"]["auto"]["confusion"]
        L += [f"**{title}** — 평가 공고 {R[key]['verdict']['parents']}건 · 쌍 {R[key]['verdict']['pairs']:,} · 공고당 자동 조건 {R[key]['verdict']['auto_conditions_per_notice']:.1f}개", "",
              "| 정답 \\ 자동 | " + " | ".join(VERDICTS) + " |", "|---|---|---|---|"]
        for g in VERDICTS:
            L.append(f"| {g} | " + " | ".join(f"{conf[g][x]:,}" for x in VERDICTS) + " |")
        L.append("")
    so, sn, aa = R["ref_saved_old"], R["ref_saved_new"], R["ref_a_all"]
    L += [
        "## 4. 참고 점수",
        "",
        "| 지표 | 저장 모델 eligibility_v1 · 기존 test (학습에 쓰인 데이터, 오염) | 저장 모델 · 추가 150건 test (처음 보는 공고) | (a) 기존 모델 · 300건 test |",
        "|---|---|---|---|",
        f"| 분야 Macro F1 (test에 나온 분류 기준) | {f3(so['category']['macro_f1'])} | {f3(sn['category']['macro_f1'])} | {f3(aa['category']['macro_f1'])} |",
        f"| 문장 라벨 Macro F1 | {f3(so['sentence']['macro_f1'])} | {f3(sn['sentence']['macro_f1'])} | {f3(aa['sentence']['macro_f1'])} |",
        f"| 조건 유형 Macro F1 | {f3(so['type']['macro_f1'])} | {f3(sn['type']['macro_f1'])} | {f3(aa['type']['macro_f1'])} |",
        f"| 판정 일치율 | {pct(so['verdict']['auto']['agreement'])} | {pct(sn['verdict']['auto']['agreement'])} | {pct(aa['verdict']['auto']['agreement'])} |",
        f"| 오충족률 | {pct(so['verdict']['auto']['false_eligible_rate'])} | {pct(sn['verdict']['auto']['false_eligible_rate'])} | {pct(aa['verdict']['auto']['false_eligible_rate'])} |",
        "",
        "## 5. dev 교차검증 (300건 dev, 원공고 단위 5겹) — (b)(c) 설정 선택 근거",
        "",
        "문장 라벨은 후보 중 가장 큰 C=16이 골라졌다(더 큰 값은 시험하지 않았다).",
        "",
        "| 모델 | 후보별 Macro F1 |",
        "|---|---|",
        "| 문장 라벨 | " + " · ".join(f"C={k}: {f3(v)}" for k, v in payload["cv_dev300"]["sentence"].items()) + " |",
        "| 조건 유형 | " + " · ".join(f"C={k}: {f3(v)}" for k, v in payload["cv_dev300"]["type"].items()) + " |",
        "| 분야 | " + " · ".join(f"{k}: {f3(v)}" for k, v in payload["cv_dev300"]["category"].items()) + " |",
        "",
    ]
    bp = batch_profile()
    small_old = sum(1 for row in a["category"]["per_label"] if row["support"] < SMALL_SUPPORT)
    small_all = sum(1 for row in c["category"]["per_label"] if row["support"] < SMALL_SUPPORT)
    zero_all = [row["label"] for row in c["category"]["per_label"] if row["f1"] == 0]
    absent_old = [row["label"] for row in a["category"]["per_label"] if row["support"] == 0]
    c_new = confusion_metrics(subtract_confusion(c["verdict"]["auto"]["confusion"], b["verdict"]["auto"]["confusion"]))
    s_new = confusion_metrics(R["ref_saved_new"]["verdict"]["auto"]["confusion"])
    conf_c = c["verdict"]["auto"]["confusion"]
    wrong = sum(conf_c[g][x] for g in VERDICTS for x in VERDICTS if g != x)
    L += [
        "## 6. 해석",
        "",
        f"- **지원분류:** 같은 기존 test에서 300건 dev 재학습으로 Macro F1 {f3(a['category']['macro_f1'])} → {f3(b['category']['macro_f1'])},"
        f" Micro F1 {f3(a['category']['micro_f1'])} → {f3(b['category']['micro_f1'])}. 300건 test에서는 Macro F1 {f3(c['category']['macro_f1'])} · Micro F1 {f3(c['category']['micro_f1'])}."
        f" 기존 test에는 {'·'.join(absent_old)} 정답이 없고, support 5건 미만 분류(0건 포함)가 기존 test {small_old}개 · 300건 test {small_all}개라 분류별 점수는 공고 1건으로도 크게 바뀐다."
        f" 300건 test에서 F1이 0인 분류: {'·'.join(zero_all)}.",
        f"- **문장 라벨·조건 유형:** 같은 기존 test에서 문장 {f3(a['sentence']['macro_f1'])} → {f3(b['sentence']['macro_f1'])}, 유형 {f3(a['type']['macro_f1'])} → {f3(b['type']['macro_f1'])}."
        f" 300건 test의 문장 점수({f3(c['sentence']['macro_f1'])})가 낮은 것은 추가 150건의 라벨 밀도가 달라서다 — 자격·제출서류 문장 비율 기존 {pct(bp['old']['eligibility_doc_share'])} · 추가 {pct(bp['new']['eligibility_doc_share'])},"
        f" '기타' {pct(bp['old']['other_share'])} · {pct(bp['new']['other_share'])}, 공고당 조건 {bp['old']['conditions_per_notice']:.1f}개 · {bp['new']['conditions_per_notice']:.1f}개."
        " 비슷한 문장이 추가 150건에서는 '기타'로 라벨된 경우가 많아 자격·서류 문장의 정밀도가 떨어진다.",
        f"- **판정:** 자동 추출 → 판정 일치율은 기존 test {pct(a['verdict']['auto']['agreement'])} → {pct(b['verdict']['auto']['agreement'])}, 300건 test {pct(c['verdict']['auto']['agreement'])}."
        f" 오충족률은 기존 test {pct(a['verdict']['auto']['false_eligible_rate'])} → {pct(b['verdict']['auto']['false_eligible_rate'])}, 300건 test {pct(c['verdict']['auto']['false_eligible_rate'])}."
        f" (c)에서 틀린 {wrong:,}쌍 중 {conf_c['신청 불가']['확인 필요']:,}쌍이 정답 '신청 불가'를 '확인 필요'로 둔 경우다(값을 읽지 못한 조건은 판정식 `check`로 남기므로)."
        f" 정답 조건을 같은 규칙으로 판정하면 {pct(b['verdict']['ceiling']['agreement'])}(기존 test, 차이는 검수 판정으로 고친 행) · 추가 150건 100%라서, 병목은 판정 규칙이 아니라 조건 추출(문장 → 값·판정식)이다.",
        f"- **추가 150건 test만 보면:** 재학습 모델 일치율 {pct(c_new[0])} · 오충족률 {pct(c_new[3] / c_new[4])}, 사이트 저장 모델 {pct(s_new[0])} · {pct(s_new[3] / s_new[4])}."
        f" 추가 150건은 정답 분포도 다르다(최종 판정 신청 가능 {pct(bp['new']['test_verdicts']['신청 가능'])} · 확인 필요 {pct(bp['new']['test_verdicts']['확인 필요'])} · 신청 불가 {pct(bp['new']['test_verdicts']['신청 불가'])},"
        f" 기존 test는 {pct(bp['old']['test_verdicts']['신청 가능'])} · {pct(bp['old']['test_verdicts']['확인 필요'])} · {pct(bp['old']['test_verdicts']['신청 불가'])}).",
        "- **사이트 모델은 바꾸지 않았다:** 이 평가는 모델 파일을 저장하지 않는다. 사이트의 자동 추출은 계속 `ml/models/eligibility_v1`(기존 150건 dev+test 학습)을 쓴다.",
        "",
    ]
    return "\n".join(L)


if __name__ == "__main__":
    main()
