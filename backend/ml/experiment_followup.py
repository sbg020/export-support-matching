"""후속 실험 (2026-12-02): 저장한 후보 모델 재채점 · 공고 단위 부트스트랩 신뢰구간 · V2 OR 결합 수정(dev 교차검증만).

    cd backend && python ml/experiment_followup.py               # 1) 2) 3) 모두
    cd backend && python ml/experiment_followup.py --part saved  # 1) 2)만
    cd backend && python ml/experiment_followup.py --part dev    # 3)만
    cd backend && python ml/experiment_followup.py --render-only

1) ml/models/eligibility_v2_candidate/ 의 저장 파일을 그대로 불러 300건 test를 다시 채점한다(다시 학습하지 않음, 설정 변경 없음).
   유형 규칙의 우선순위(정밀도)는 저장할 때와 같은 방식으로 dev 조건에서 다시 계산한다. 불러온 모델의 test 점수가
   goldset300_macro.json에 적힌 값과 같은지 먼저 확인한다.
2) test 원공고를 기존·추가 묶음 안에서 복원추출(1,000회)해 Macro F1·판정 일치율·오충족률의 95% 백분위 구간을 낸다.
   비교용 기존 설정(S0·T0·V0) 모델은 같은 방식으로 다시 학습해(결정적) 저장 점수와 같은지 확인한 뒤 차이의 구간도 낸다.
3) V2의 '새로 뽑은 값'(문장 유형과 다른 지역·기업 유형·업종 값)이 정답과 같은 그룹(OR)에 들어가는 문제를 dev 교차검증에서만 고친다.
   V2o  V2 + 문장 유형 자체의 값을 못 뽑았으면 V1 값을 넣음 (아래 두 안의 공통 바탕, 참고)
   V2a  V2o + 새로 뽑은 값은 각각 별도 AND 그룹
   V2b  V2o + 새로 뽑은 값은 그 공고에 해당 유형(같은 필수/제외)의 조건이 없을 때만 넣음
   문장 S0·S1·S2 × 유형 T0·T2와 조합한다. 채택 기준: 추가 150건 dev 오충족률이 기존 설정(S0·T0·V0)보다 높지 않을 것,
   그중 dev 판정 일치율(수정 후 정답)이 가장 높은 조합. test는 재지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import ml.experiment_macro as X  # noqa: E402  (django.setup 포함)

import joblib  # noqa: E402
import numpy as np  # noqa: E402

from ml import value_dict as VD  # noqa: E402
from ml.extract import build_expr  # noqa: E402
from ml.textify import split_sentences  # noqa: E402

E = X.E
OUT_JSON = X.ROOT / "docs" / "ml" / "goldset300_followup.json"
MARK_BEGIN = "<!-- 2026-12-02 후속: 저장 후보 재채점·신뢰구간·OR 결합 수정 (ml/experiment_followup.py) -->"
MARK_END = "<!-- /2026-12-02 후속 -->"
N_BOOT = 1000
SEED = 20261116
BASES = ("original", "fixed")
FACET = {"A01": "company", "A02": "region", "A03": "region", "A04": "industry"}
GROUP_FACET = {"REGION": "region", "A01": "company", "A04": "industry"}
OR_VARIANTS = {"V0": "기존 정규식", "V2": "현재 후보 (새 값이 같은 그룹 OR)", "V2o": "(참고) V2 + 자기 유형 값 없으면 V1 값",
               "V2a": "새 값은 별도 AND 그룹", "V2b": "해당 유형 조건이 없을 때만 새 값"}
DEV_SENTENCE = ("S0", "S1", "S2")
DEV_TYPE = ("T0", "T2")
log = X.log


# ---------------------------------------------------------------- 1) 저장 후보 불러오기

def load_saved(data: dict) -> dict:
    d = X.CANDIDATE_DIR
    rules = json.loads((d / "rules.json").read_text(encoding="utf-8"))
    cat = joblib.load(d / "category.joblib")
    type_rules = {}
    for t, words in rules["type_rules"].items():  # 저장할 때(select_type_rules)와 같은 dev 조건 정밀도
        ws = []
        for w in words:
            hits = [r for r in data["cond_dev"] if VD.keyword_hit(w, r["x"])]
            ws.append((w, sum(1 for r in hits if r["y"] == t) / len(hits)))
        type_rules[t] = ws
    return {"sentence": joblib.load(d / "sentence_label.joblib"), "type": joblib.load(d / "condition_type.joblib"),
            "type_rules": type_rules,
            "category": {"model": cat["model"], "present": cat["present"], "thresholds": cat["thresholds"], "input": cat["input"],
                         "rules": {c: [(w, k, 0.0) for w, k in ws] for c, ws in rules["category_rules"].items()},
                         "rule_mode": rules["category_rule_mode"]},
            "value": rules["value_variant"]}


def predictions(models: dict, data: dict) -> dict:
    """test 원공고별로 묶을 수 있는 예측."""
    st, ct = data["sent_test"], data["cond_test"]
    s_pred = list(models["sentence"].predict([r["x"] for r in st]))
    t_model = list(models["type"].predict([r["x"] for r in ct]))
    t_pred = [X.apply_type_rules(r["x"], models["type_rules"]) or m for r, m in zip(ct, t_model)]
    docs = [d for d in data["docs_test"] if d["x"]]
    c_pred = X.predict_category(models, [d["x"] for d in docs])
    pairs = X.stage_pairs(models, data, data["programs_test"], "a")
    return {"sentence": s_pred, "type": t_pred, "category": c_pred, "docs": docs, "pairs": pairs}


# ---------------------------------------------------------------- 2) 부트스트랩

def single_counts(rows: list[dict], pred: list[str], labels: list[str], parents: list[str]) -> np.ndarray:
    """(원공고, 라벨, [tp, fp, fn])"""
    pi = {p: i for i, p in enumerate(parents)}
    li = {lab: j for j, lab in enumerate(labels)}
    out = np.zeros((len(parents), len(labels), 3))
    for r, p in zip(rows, pred):
        i = pi[r["parent"]]
        g = r["y"]
        if g == p:
            if g in li:
                out[i, li[g], 0] += 1
        else:
            if p in li:
                out[i, li[p], 1] += 1
            if g in li:
                out[i, li[g], 2] += 1
    return out


def category_counts(docs: list[dict], pred: np.ndarray, parents: list[str]) -> np.ndarray:
    pi = {p: i for i, p in enumerate(parents)}
    gold = E.to_matrix([d["y"] for d in docs])
    out = np.zeros((len(parents), len(E.CATEGORIES), 3))
    for row, (d, g, p) in enumerate(zip(docs, gold, pred)):
        out[pi[d["parent"]], :, 0] += g & p
        out[pi[d["parent"]], :, 1] += p & (1 - g)
        out[pi[d["parent"]], :, 2] += g & (1 - p)
    return out


def verdict_counts(pairs: list[dict], parents: list[str]) -> dict[str, np.ndarray]:
    """기준별 (원공고, [쌍, 일치, 오충족, 정답 불가])"""
    pi = {p: i for i, p in enumerate(parents)}
    out = {b: np.zeros((len(parents), 4)) for b in BASES}
    for x in pairs:
        for b in BASES:
            g = x.get(b)
            if not g:
                continue
            row = out[b][pi[x["parent"]]]
            row[0] += 1
            row[1] += g == x["auto"]
            row[2] += g == "신청 불가" and x["auto"] == "신청 가능"
            row[3] += g == "신청 불가"
    return out


def macro_from(counts: np.ndarray) -> float:
    tp, fp, fn = counts[:, 0], counts[:, 1], counts[:, 2]
    present = (tp + fn) > 0
    f1 = np.where(present, 2 * tp / np.maximum(2 * tp + fp + fn, 1), 0)
    return float(f1[present].mean()) if present.any() else 0.0


def metrics_from(c: dict, idx: np.ndarray, old_idx: np.ndarray, new_idx: np.ndarray) -> dict:
    out = {k: macro_from(c[k][idx].sum(0)) for k in ("sentence", "type", "category")}
    for b in BASES:
        v = c["verdict"][b][idx].sum(0)
        out[f"agreement|{b}"] = v[1] / v[0]
        out[f"fe|{b}"] = v[2] / v[3]
        for name, sub in (("old", old_idx), ("new", new_idx)):
            w = c["verdict"][b][sub].sum(0)
            out[f"fe_{name}|{b}"] = w[2] / w[3] if w[3] else 0.0
    return out


def bootstrap(counts: dict[str, dict], parents: list[str]) -> dict:
    rng = np.random.default_rng(SEED)
    old = np.array([i for i, p in enumerate(parents) if E.batch_of(p) == "old"])
    new = np.array([i for i, p in enumerate(parents) if E.batch_of(p) == "new"])
    full = np.arange(len(parents))
    point = {name: metrics_from(c, full, old, new) for name, c in counts.items()}
    draws = {name: defaultdict(list) for name in counts}
    for _ in range(N_BOOT):
        o, n = rng.choice(old, len(old)), rng.choice(new, len(new))
        idx = np.concatenate([o, n])
        for name, c in counts.items():
            for k, v in metrics_from(c, idx, o, n).items():
                draws[name][k].append(v)
    out = {}
    for name in counts:
        out[name] = {k: {"point": point[name][k], "lo": float(np.percentile(v, 2.5)), "hi": float(np.percentile(v, 97.5))}
                     for k, v in draws[name].items()}
    if "final" in counts and "baseline" in counts:
        out["diff"] = {}
        for k in draws["final"]:
            d = np.array(draws["final"][k]) - np.array(draws["baseline"][k])
            out["diff"][k] = {"point": point["final"][k] - point["baseline"][k], "lo": float(np.percentile(d, 2.5)),
                              "hi": float(np.percentile(d, 97.5)), "share_above_0": float((d > 0).mean())}
    return {"n_boot": N_BOOT, "seed": SEED, "parents": {"old": len(old), "new": len(new)}, "metrics": out}


def part_saved(data: dict, stored: dict) -> dict:
    log("저장 후보 불러오기 (다시 학습하지 않음)")
    saved = load_saved(data)
    check = X.evaluate_test(saved, data)
    for task in ("sentence", "type", "category"):
        a, b = stored["test"]["final"][task]["macro_f1"], check[task]["macro_f1"]
        if abs(a - b) > 1e-9:
            raise SystemExit(f"저장 후보의 test {task} Macro F1이 기록과 다르다: {a} ≠ {b}")
    log("비교용 기존 설정 다시 학습 (결정적)")
    base = X.baseline_models(data)
    check_b = X.evaluate_test(base, data)
    for task in ("sentence", "type", "category"):
        if abs(stored["test"]["baseline"][task]["macro_f1"] - check_b[task]["macro_f1"]) > 1e-9:
            raise SystemExit(f"기존 설정 재학습이 기록과 다르다: {task}")
    parents = sorted({r["parent"] for r in data["sent_test"]} | {r["parent"] for r in data["cond_test"]}
                     | {d["parent"] for d in data["docs_test"]} | {p["parent_id"] for p in data["programs_test"]})
    type_labels = sorted({r["y"] for r in data["cond_test"]})
    counts, rescored = {}, {}
    for name, models in (("final", saved), ("baseline", base)):
        P = predictions(models, data)
        ref = stored["stages"][name]["a"]["original"]
        now = X.verdict_scores(P["pairs"])
        if (ref["agreement"], ref["false_eligible"]) != (now["original"]["agreement"], now["original"]["false_eligible"]):
            raise SystemExit(f"{name} 판정(수정 전 기준)이 기록과 다르다")
        rescored[name] = {"a": now, "a_by_batch": {b: X.verdict_scores([x for x in P["pairs"] if E.batch_of(x["parent"]) == b])
                                                   for b in ("old", "new")}}
        counts[name] = {"sentence": single_counts(data["sent_test"], P["sentence"], E.SENTENCE_LABELS, parents),
                        "type": single_counts(data["cond_test"], P["type"], type_labels, parents),
                        "category": category_counts(P["docs"], P["category"], parents),
                        "verdict": verdict_counts(P["pairs"], parents)}
        log(f"{name}: 일치율 수정 전 {now['original']['agreement']:.4f} · 수정 후 {now['fixed']['agreement']:.4f} · "
            f"오충족 {now['fixed']['false_eligible']}/{now['fixed']['gold_ineligible']}")
    log(f"부트스트랩 {N_BOOT}회")
    boot = bootstrap(counts, parents)
    for task in ("sentence", "type", "category"):  # 점추정이 기록과 같은지
        if abs(boot["metrics"]["final"][task]["point"] - stored["test"]["final"][task]["macro_f1"]) > 1e-9:
            raise SystemExit(f"부트스트랩 점추정이 기록과 다르다: {task}")
    return {"verified": "저장 파일로 낸 test Macro F1 3종과 판정(수정 전 기준)이 goldset300_macro.json 기록과 같음",
            "rescored": rescored, "bootstrap": boot}


# ---------------------------------------------------------------- 3) OR 결합 수정 (dev만)

def or_fix_conditions(parent: str, items: list[tuple[str, str, str, str]], variant: str) -> list[dict]:
    if variant in ("V0", "V1", "V2"):
        return X.make_conditions(parent, items, variant)
    present = {(kind, FACET[ct]) for _, kind, ct, _ in items if ct in FACET}
    out: list[dict] = []

    def add(program_id, kind, ct, expr, group):
        out.append({"cond_id": f"{parent}-X{len(out) + 1:02d}", "program_id": program_id, "parent_id": parent, "kind": kind,
                    "group": group if kind == "필수" else "", "cond_type": ct,
                    "affects_verdict": "N" if ct in ("C06", "C07", "C08") else "Y", "expr": json.dumps(expr, ensure_ascii=False)})

    for program_id, kind, ct, text in items:
        found = X.value_conditions(ct, kind, text, "V2")
        if ct not in FACET:
            for c, e, g in found:
                add(program_id, kind, c, e, g)
            continue
        own = FACET[ct]
        facets = [(GROUP_FACET[g], c, e, g) for c, e, g in found]
        if own not in {f for f, *_ in facets}:
            facets.append((own, ct, X.dict_expr(ct, kind, text) or build_expr(ct, kind, text), "REGION" if own == "region" else ct))
        for f, c, e, g in facets:
            if f == own or variant == "V2o":
                add(program_id, kind, c, e, g)
            elif variant == "V2a":
                add(program_id, kind, c, e, f"{parent}-AND{len(out) + 1:02d}")
            elif variant == "V2b" and (kind, f) not in present:
                add(program_id, kind, c, e, g)
    return out


def part_dev(data: dict, stored: dict) -> dict:
    sent_dev, cond_dev, docs_dev, fold_of = data["sent_dev"], data["cond_dev"], data["docs_dev"], data["fold_of"]
    sentence_models = {s: [] for s in DEV_SENTENCE}
    for s in DEV_SENTENCE:
        keep = X.sentence_train_filter(s)
        for k in range(X.K):
            train = [r for r in sent_dev if fold_of[r["parent"]] != k and keep(r)]
            sentence_models[s].append(X.pipeline(X.BASE["sentence_C"], 60000).fit([r["x"] for r in train], [r["y"] for r in train]))
        log(f"문장 {s} fold 모델 5개")
    rule_types = {"T0": [], "T2": sorted(VD.TYPE_KEYWORDS)}
    type_models, type_rules = [], {t: [] for t in DEV_TYPE}
    for k in range(X.K):
        train = [r for r in cond_dev if fold_of[r["parent"]] != k]
        type_models.append(X.pipeline(X.BASE["type_C"], 30000).fit([r["x"] for r in train], [r["y"] for r in train]))
        for t in DEV_TYPE:
            type_rules[t].append(X.select_type_rules(train, rule_types[t]))
    reference = E.load_reference()
    programs_by_parent = defaultdict(list)
    for p in data["programs_dev"]:
        programs_by_parent[p["parent_id"]].append(p)
    text_of = {d["parent"]: d["x"] for d in docs_dev}
    pairs = {(s, t, v): [] for s in DEV_SENTENCE for t in DEV_TYPE for v in OR_VARIANTS}
    for k in range(X.K):
        for parent in sorted(p for p in programs_by_parent if fold_of.get(p) == k and text_of.get(p)):
            texts = [t for _, t in split_sentences([text_of[parent]])]
            if not texts:
                continue
            for s in DEV_SENTENCE:
                labels = sentence_models[s][k].predict(texts)
                elig = [(lab, t) for lab, t in zip(labels, texts) if lab in X.ELIG]
                model_types = list(type_models[k].predict([t for _, t in elig])) if elig else []
                for tv in DEV_TYPE:
                    types = [X.apply_type_rules(t, type_rules[tv][k]) or mt for (_, t), mt in zip(elig, model_types)]
                    items = [(parent, "제외" if lab == "자격-제외" else "필수", ct, t) for (lab, t), ct in zip(elig, types)]
                    for v in OR_VARIANTS:
                        conds = or_fix_conditions(parent, items, v)
                        for pr in programs_by_parent[parent]:
                            for prof in data["profiles"]:
                                key = (prof["profile_id"], pr["program_id"])
                                if key not in data["verdicts"]:
                                    continue
                                auto = reference.judge(conds, prof, pr["program_id"], parent)[0]
                                pairs[(s, tv, v)].append({"original": data["verdicts"][key], "fixed": data["fixed"].get(key),
                                                          "auto": auto, "batch": E.batch_of(parent)})
        log(f"판정 fold {k} 완료")
    result = {}
    for (s, t, v), x in pairs.items():
        result[f"{s}|{t}|{v}"] = {"all": X.verdict_scores(x),
                                  **{b: X.verdict_scores([y for y in x if y["batch"] == b]) for b in ("old", "new")}}
    for key in ("S0|T0|V0", "S2|T2|V2", "S1|T0|V2"):  # 앞 실험 dev 교차검증과 같은 모델인지
        a, b = stored["cv"]["verdict"][key]["original"], result[key]["all"]["original"]
        if (a["agreement"], a["false_eligible"]) != (b["agreement"], b["false_eligible"]):
            raise SystemExit(f"dev 교차검증 재현 실패: {key}")
    base_new_fe = result["S0|T0|V0"]["new"]["fixed"]["false_eligible_rate"]
    current_new_fe = result["S2|T2|V2"]["new"]["fixed"]["false_eligible_rate"]
    adoptable = [k for k in result if k.split("|")[2] in ("V0", "V2", "V2a", "V2b")
                 and result[k]["new"]["fixed"]["false_eligible_rate"] <= base_new_fe + 1e-12]
    pick = max(adoptable, key=lambda k: (round(result[k]["all"]["fixed"]["agreement"], 6),
                                         -result[k]["all"]["fixed"]["false_eligible_rate"], k))
    same_sentence = [k for k in adoptable if k.startswith("S2|T2|")]
    pick_s2t2 = max(same_sentence, key=lambda k: round(result[k]["all"]["fixed"]["agreement"], 6)) if same_sentence else None
    log(f"채택 기준(추가 150건 dev 오충족률 ≤ {base_new_fe:.4f}) 통과 {len(adoptable)}개 · 고른 조합 {pick}")
    return {"verdict": result, "criterion": {"base_key": "S0|T0|V0", "base_new_fe": base_new_fe,
                                              "current_key": "S2|T2|V2", "current_new_fe": current_new_fe},
            "adoptable": sorted(adoptable), "pick": pick, "pick_with_saved_s2t2": pick_s2t2,
            "sentence_macro": {s: stored["cv"]["sentence"][s]["macro_f1"] for s in DEV_SENTENCE},
            "type_macro": {t: stored["cv"]["type"][t]["macro_f1"] for t in DEV_TYPE}}


# ---------------------------------------------------------------- 실행·보고서

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=("all", "saved", "dev"), default="all")
    ap.add_argument("--render-only", action="store_true")
    args = ap.parse_args()
    payload = json.loads(OUT_JSON.read_text(encoding="utf-8")) if OUT_JSON.exists() else {}
    if not args.render_only:
        stored = json.loads(X.OUT_JSON.read_text(encoding="utf-8"))
        data = X.load_all()
        payload["date"] = date.today().isoformat()
        if args.part in ("all", "saved"):
            payload["saved"] = part_saved(data, stored)
            OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8", newline="\n")
        if args.part in ("all", "dev"):
            payload["dev"] = part_dev(data, stored)
            OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8", newline="\n")
    write_report(payload)
    log("끝")


def write_report(payload: dict) -> None:
    from ml.experiment_followup_report import render
    md = X.REPORT_MD.read_text(encoding="utf-8")
    if MARK_BEGIN in md:
        head, rest = md.split(MARK_BEGIN, 1)
        md = head.rstrip() + "\n" + (rest.split(MARK_END, 1)[1].lstrip("\n") if MARK_END in rest else "")
    md = md.rstrip() + "\n\n" + MARK_BEGIN + "\n" + render(payload) + "\n" + MARK_END + "\n"
    X.REPORT_MD.write_text(md, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
