"""experiment_embedding.py run 단계: dev 교차검증 → test 평가·부트스트랩 → 판정 → 과제별 선정."""
from __future__ import annotations

import json
import time
from collections import Counter

import numpy as np
from joblib import Parallel, delayed
from scipy import sparse
from sklearn.linear_model import LogisticRegression
from sklearn.multiclass import OneVsRestClassifier

import ml.experiment_embedding as EE
import ml.experiment_followup as F
from ml import model_v2 as M
from ml import value_dict as VD

X, E, log = EE.X, EE.E, EE.log
GRID_C = (1.0, 4.0, 16.0)
GRID_THRESHOLD = (0.2, 0.3, 0.4, 0.5)
GRID_WEIGHT = (0.5, 1.0, 2.0)
GRID_COSINE = tuple(round(x, 2) for x in np.arange(0.30, 0.99, 0.02))  # 코사인 유사도가 높은 쪽에 몰리는 모델(e5)이 있어 0.98까지
KEYS = tuple(M.EMBEDDING_MODELS)
FE_LIMIT = (40, 754)  # 현재(§7) 300건 test 오충족 40/754 = 5.3%
MARGIN = 0.005
ABC = ("A", "B", "C")


# ---------------------------------------------------------------- 비교군 정의

def sentence_arms() -> list[dict]:
    arms = [{"name": "TF-IDF", "tfidf": True, "emb": None, "context": False},
            {"name": "TF-IDF+문맥", "tfidf": True, "emb": None, "context": True}]
    for k in KEYS:
        arms.append({"name": f"임베딩({k})+문맥", "tfidf": False, "emb": k, "context": True})
    for k in KEYS:
        arms.append({"name": f"TF-IDF+임베딩({k}) 결합+문맥", "tfidf": True, "emb": k, "context": True})
    return arms


def type_arms() -> list[dict]:
    arms = [{"name": "TF-IDF", "tfidf": True, "emb": None, "context": False}]
    arms += [{"name": f"임베딩({k})", "tfidf": False, "emb": k, "context": False} for k in KEYS]
    arms += [{"name": f"TF-IDF+임베딩({k}) 결합", "tfidf": True, "emb": k, "context": False} for k in KEYS]
    return arms


def category_arms() -> list[dict]:
    arms = [{"name": "TF-IDF", "kind": "tfidf", "emb": None}]
    arms += [{"name": f"임베딩({k}) 문장 평균", "kind": "emb", "emb": k} for k in KEYS]
    arms += [{"name": f"TF-IDF+임베딩({k}) 결합", "kind": "both", "emb": k} for k in KEYS]
    arms += [{"name": f"대표 벡터 유사도({k})", "kind": "proto", "emb": k} for k in KEYS]
    return arms


def is_tfidf_only(arm: dict) -> bool:
    return not arm.get("emb")


# ---------------------------------------------------------------- 특징 블록 (model_v2.TextModel.features와 같은 순서·값)

def text_blocks(arm: dict, train: list[dict], evals: list[list[dict]], embedders: dict, max_features: int):
    out_tr, out_ev = {"tf": [], "em": [], "fl": []}, [{"tf": [], "em": [], "fl": []} for _ in evals]
    if arm["tfidf"]:
        tv = M._tfidf(max_features).fit([r["x"] for r in train])
        out_tr["tf"].append(tv.transform([r["x"] for r in train]))
        for o, ev in zip(out_ev, evals):
            o["tf"].append(tv.transform([r["x"] for r in ev]))
        if arm["context"]:
            tc = M._tfidf(max_features).fit([" ".join(r["ctx"]) for r in train])
            out_tr["tf"].append(tc.transform([" ".join(r["ctx"]) for r in train]))
            for o, ev in zip(out_ev, evals):
                o["tf"].append(tc.transform([" ".join(r["ctx"]) for r in ev]))
    if arm["emb"]:
        emb = embedders[arm["emb"]]
        for o, rows in [(out_tr, train)] + list(zip(out_ev, evals)):
            o["em"].append(emb([r["x"] for r in rows]))
            if arm["context"]:
                o["em"].append(M.mean_embedding(emb, [r["ctx"] for r in rows]))
    if arm["context"]:
        for o, rows in [(out_tr, train)] + list(zip(out_ev, evals)):
            o["fl"].append(np.array([[float(r["flag"])] for r in rows], dtype=np.float32))
    return out_tr, out_ev


def assemble(blocks: dict, weight: float):
    em = [b * weight for b in blocks["em"]]
    if blocks["tf"]:
        return sparse.hstack(blocks["tf"] + [sparse.csr_matrix(b) for b in em] + [sparse.csr_matrix(b) for b in blocks["fl"]], format="csr")
    return np.hstack(em + blocks["fl"])


def lr(C: float) -> LogisticRegression:
    return LogisticRegression(max_iter=2000, class_weight="balanced", C=C, random_state=M.RANDOM_STATE)


def fit_predict(C: float, Xtr, ytr: list, Xev):
    return lr(C).fit(Xtr, ytr).predict(Xev)


def weights_for(arm: dict) -> tuple:
    return GRID_WEIGHT if (arm.get("emb") and arm.get("tfidf", arm.get("kind") == "both")) else (1.0,)


# ---------------------------------------------------------------- 점수

def macro_single(gold, pred, labels=None) -> float:
    return X.single_scores(list(gold), list(pred), labels or sorted(set(gold)))["macro_f1"]


def summarize_cv(fold_scores: dict) -> dict:
    out = {}
    for cfg, scores in fold_scores.items():
        out[cfg] = {"mean": float(np.mean(scores)), "sd": float(np.std(scores)), "folds": [round(s, 4) for s in scores]}
    best = max(out, key=lambda c: (round(out[c]["mean"], 6), c))
    return {"configs": out, "best": best, "mean": out[best]["mean"], "sd": out[best]["sd"]}


def cfg_key(**kw) -> str:
    return "|".join(f"{k}={v:g}" if isinstance(v, float) else f"{k}={v}" for k, v in kw.items())


def parse_cfg(key: str) -> dict:
    return {k: float(v) for k, v in (p.split("=") for p in key.split("|"))}


# ---------------------------------------------------------------- dev 교차검증

def cv_sentence(arm, data, embedders) -> dict:
    dev, fold_of = data["sent_dev"], data["fold_of"]
    keep = X.sentence_train_filter("S2")
    scores = {}
    for k in range(X.K):
        train = [r for r in dev if fold_of[r["parent"]] != k and keep(r)]
        ev = [r for r in dev if fold_of[r["parent"]] == k]
        tr_b, (ev_b,) = text_blocks(arm, train, [ev], embedders, 60000)
        for w in weights_for(arm):
            Xtr, Xev = assemble(tr_b, w), assemble(ev_b, w)
            # C 후보 3개를 별도 프로세스에서 동시에 학습한다 (각각 처음부터 학습하므로 결과는 순서대로 할 때와 같다)
            preds = Parallel(n_jobs=len(GRID_C), backend="loky", max_nbytes="1M")(
                delayed(fit_predict)(C, Xtr, [r["y"] for r in train], Xev) for C in GRID_C)
            for C, pred in zip(GRID_C, preds):
                scores.setdefault(cfg_key(C=C, w=w), []).append(macro_single([r["y"] for r in ev], pred, E.SENTENCE_LABELS))
        log(f"  문장 {arm['name']} fold {k}")
    return summarize_cv(scores)


def cv_type(arm, data, embedders) -> dict:
    dev, fold_of = data["cond_dev"], data["fold_of"]
    rule_types = sorted(VD.TYPE_KEYWORDS)
    scores = {}
    for k in range(X.K):
        train = [r for r in dev if fold_of[r["parent"]] != k]
        ev = [r for r in dev if fold_of[r["parent"]] == k]
        rules = M.select_type_rules(train, rule_types)
        tr_b, (ev_b,) = text_blocks(arm, train, [ev], embedders, 30000)
        for w in weights_for(arm):
            Xtr, Xev = assemble(tr_b, w), assemble(ev_b, w)
            for C in GRID_C:
                model_pred = lr(C).fit(Xtr, [r["y"] for r in train]).predict(Xev)
                pred = [M.apply_type_rules(r["x"], rules) or p for r, p in zip(ev, model_pred)]
                scores.setdefault(cfg_key(C=C, w=w), []).append(macro_single([r["y"] for r in ev], pred))
    return summarize_cv(scores)


def category_model(arm: dict, C=16.0, w=1.0, th=0.3, embedders=None):
    if arm["kind"] == "proto":
        m = M.PrototypeCategoryModel(arm["emb"], threshold=th)
    else:
        m = M.CategoryModel(kind=arm["kind"], emb=arm["emb"], weight=w, C=C, input="full", threshold=th)
    if arm.get("emb") and embedders:
        m.set_embedder(embedders[arm["emb"]])
    return m


def cv_category(arm, data, embedders) -> dict:
    docs = [d for d in data["docs_dev"] if d["x"]]
    Y = E.to_matrix([d["y"] for d in docs])
    fold = np.array([data["fold_of"][d["parent"]] for d in docs])
    scores = {}
    grid_c = (None,) if arm["kind"] == "proto" else GRID_C
    grid_t = GRID_COSINE if arm["kind"] == "proto" else GRID_THRESHOLD
    for k in range(X.K):
        tr, va = np.where(fold != k)[0], np.where(fold == k)[0]
        for w in weights_for(arm):
            for C in grid_c:
                m = category_model(arm, C=C or 16.0, w=w, embedders=embedders).fit([docs[i] for i in tr], Y[tr])
                s = m.scores([docs[i] for i in va])
                for th in grid_t:
                    pred = M.finalize_categories((s >= th).astype(int), s)
                    key = cfg_key(C=C, w=w, th=th) if C else cfg_key(th=th)
                    scores.setdefault(key, []).append(E.category_scores([docs[i]["y"] for i in va], pred)["macro_f1"])
    return summarize_cv(scores)


# ---------------------------------------------------------------- dev 전체 학습 → test

def fit_text(arm, cfg, rows, y, embedders, max_features) -> M.TextModel:
    m = M.TextModel(tfidf=arm["tfidf"], emb=arm["emb"], weight=cfg.get("w", 1.0), context=arm["context"], C=cfg["C"],
                    max_features=max_features)
    if arm["emb"]:
        m.set_embedder(embedders[arm["emb"]])
    return m.fit(rows, y)


class PipelineAdapter:
    """§7 TF-IDF 파이프라인(문자열 입력)을 rows 입력으로 감싼다."""

    def __init__(self, pipe):
        self.pipe = pipe

    def predict(self, rows):
        return self.pipe.predict([r["x"] for r in rows])


def top_confusions(gold, pred, n=5) -> list:
    return [[g, p, c] for (g, p), c in Counter((g, p) for g, p in zip(gold, pred) if g != p).most_common(n)]


def category_confusions(gold_lists, pred: np.ndarray, n=5) -> list:
    c = Counter()
    for g, row in zip(gold_lists, pred):
        p = {E.CATEGORIES[j] for j in np.where(row)[0]}
        for miss in set(g) - p:
            for extra in p - set(g):
                c[(miss, extra)] += 1
    return [[a, b, k] for (a, b), k in c.most_common(n)]


class Boot:
    """test 원공고 층화 복원추출 (기존·추가 묶음 안에서). 모든 비교군이 같은 추출 회차를 쓴다."""

    def __init__(self, parents: list[str]):
        rng = np.random.default_rng(F.SEED)
        self.parents = parents
        old = np.array([i for i, p in enumerate(parents) if E.batch_of(p) == "old"])
        new = np.array([i for i, p in enumerate(parents) if E.batch_of(p) == "new"])
        self.draws = [np.concatenate([rng.choice(old, len(old)), rng.choice(new, len(new))]) for _ in range(F.N_BOOT)]

    def macro_ci(self, counts: np.ndarray) -> dict:
        vals = [F.macro_from(counts[idx].sum(0)) for idx in self.draws]
        return {"lo": float(np.percentile(vals, 2.5)), "hi": float(np.percentile(vals, 97.5))}

    def rate_ci(self, counts: np.ndarray, num: int, den: int) -> dict:
        vals = []
        for idx in self.draws:
            s = counts[idx].sum(0)
            vals.append(s[num] / s[den] if s[den] else 0.0)
        return {"lo": float(np.percentile(vals, 2.5)), "hi": float(np.percentile(vals, 97.5))}


def test_sentence(model, data, boot, seconds_fit) -> dict:
    rows = data["sent_test"]
    t0 = time.time()
    pred = list(model.predict(rows))
    infer = time.time() - t0
    gold = [r["y"] for r in rows]
    s = X.single_scores(gold, pred, E.SENTENCE_LABELS)
    counts = F.single_counts(rows, pred, E.SENTENCE_LABELS, boot.parents)
    assert abs(F.macro_from(counts.sum(0)) - s["macro_f1"]) < 1e-9
    return {"macro_f1": s["macro_f1"], "ci": boot.macro_ci(counts), "micro_f1": s["accuracy"],
            "eligibility_recall": float(np.mean([p in X.ELIG for g, p in zip(gold, pred) if g in X.ELIG])),
            "per_label": s["per_label"], "confusions": top_confusions(gold, pred), "fit_seconds": round(seconds_fit, 1),
            "infer_seconds": round(infer, 1)}


def test_type(model, rules, data, boot, seconds_fit) -> dict:
    rows = data["cond_test"]
    t0 = time.time()
    model_pred = list(model.predict(rows))
    pred = [M.apply_type_rules(r["x"], rules) or p for r, p in zip(rows, model_pred)]
    infer = time.time() - t0
    gold = [r["y"] for r in rows]
    labels = sorted(set(gold))
    s = X.single_scores(gold, pred, labels)
    counts = F.single_counts(rows, pred, labels, boot.parents)
    abc = X.single_scores([g[0] for g in gold], [p[0] for p in pred], list(ABC))
    return {"macro_f1": s["macro_f1"], "ci": boot.macro_ci(counts), "micro_f1": s["accuracy"], "abc_macro_f1": abc["macro_f1"],
            "confusions": top_confusions(gold, pred), "fit_seconds": round(seconds_fit, 1), "infer_seconds": round(infer, 1)}


def test_category(model, data, boot, seconds_fit) -> dict:
    docs = [d for d in data["docs_test"] if d["x"]]
    t0 = time.time()
    pred = model.predict(docs)
    infer = time.time() - t0
    gold = [d["y"] for d in docs]
    s = E.category_scores(gold, pred)
    counts = F.category_counts(docs, pred, boot.parents)
    recalls = [r["recall"] for r in s["per_label"] if r["support"] > 0]
    return {"macro_f1": s["macro_f1"], "ci": boot.macro_ci(counts), "micro_f1": s["micro_f1"], "macro_recall": float(np.mean(recalls)),
            "per_label": s["per_label"], "confusions": category_confusions(gold, pred), "fit_seconds": round(seconds_fit, 1),
            "infer_seconds": round(infer, 1)}


# ---------------------------------------------------------------- 판정 (자동 추출 → 300건 test)

def verdict_pairs(sentence_model, type_model, type_rules, data) -> list[dict]:
    reference = E.load_reference()
    text_of = {d["parent"]: d for d in data["docs_test"] if d["x"]}
    cache, out = {}, []
    for pr in data["programs_test"]:
        parent = pr["parent_id"]
        if parent not in text_of:
            continue
        if parent not in cache:
            rows = M.context_rows(text_of[parent]["lines"])
            labels = sentence_model.predict(rows) if rows else []
            elig = [(lab, r) for lab, r in zip(labels, rows) if lab in X.ELIG]
            mtypes = list(type_model.predict([{"x": r["x"]} for _, r in elig])) if elig else []
            items = [(parent, "제외" if lab == "자격-제외" else "필수", M.apply_type_rules(r["x"], type_rules) or mt, r["x"])
                     for (lab, r), mt in zip(elig, mtypes)]
            for _, kind, ct, text in items:  # 사이트용 V2 값 변환이 실험 V2와 같은지
                assert M.value_conditions_v2(ct, kind, text) == X.value_conditions(ct, kind, text, "V2")
            cache[parent] = X.make_conditions(parent, items, "V2")
        for prof in data["profiles"]:
            key = (prof["profile_id"], pr["program_id"])
            if key in data["verdicts"]:
                out.append({"original": data["verdicts"][key], "fixed": data["fixed"].get(key), "parent": parent,
                            "auto": reference.judge(cache[parent], prof, pr["program_id"], parent)[0]})
    return out


def verdict_summary(pairs, boot) -> dict:
    s = X.verdict_scores(pairs)["fixed"]
    vc = F.verdict_counts(pairs, boot.parents)["fixed"]
    old = [x for x in pairs if E.batch_of(x["parent"]) == "old"]
    new = [x for x in pairs if E.batch_of(x["parent"]) == "new"]
    return {"agreement": s["agreement"], "agreement_ci": boot.rate_ci(vc, 1, 0), "fe": s["false_eligible_rate"],
            "fe_ci": boot.rate_ci(vc, 2, 3), "false_eligible": s["false_eligible"], "gold_ineligible": s["gold_ineligible"],
            "fe_old": X.verdict_scores(old)["fixed"]["false_eligible_rate"], "fe_new": X.verdict_scores(new)["fixed"]["false_eligible_rate"],
            "agreement_original": X.verdict_scores(pairs)["original"]["agreement"]}


# ---------------------------------------------------------------- 선정

def select(task: str, results: dict, verdicts: dict | None) -> dict:
    """1) test Macro F1 순위 2) (문장·유형) 오충족률이 현재보다 높으면 다음 순위 3) TF-IDF와 0.005 미만 차이면 TF-IDF 유지."""
    ranked = sorted(results, key=lambda n: -results[n]["test"]["macro_f1"])
    current = "TF-IDF (§7 현재)"
    steps, pick = [], None
    for name in ranked:
        if verdicts is not None:
            if name not in verdicts:
                steps.append(f"{name}: 판정 미계산(상위 2개 밖) → 현재 설정 유지")
                pick = current
                break
            v = verdicts[name]
            if v["false_eligible"] * FE_LIMIT[1] > FE_LIMIT[0] * v["gold_ineligible"]:
                steps.append(f"{name}: 오충족률 {v['fe'] * 100:.1f}% > 현재 5.3% → 다음 순위")
                continue
        pick = name
        steps.append(f"{name}: test Macro F1 1위(조건 통과)")
        break
    pick = pick or current
    tfidf_names = [n for n in results if results[n]["tfidf_only"]]
    best_tfidf = max(tfidf_names, key=lambda n: results[n]["test"]["macro_f1"])
    if not results[pick]["tfidf_only"]:
        gap = results[pick]["test"]["macro_f1"] - results[current]["test"]["macro_f1"]
        if gap < MARGIN:
            steps.append(f"{pick}와 현재 TF-IDF 차이 {gap:+.4f} < {MARGIN} → TF-IDF 유지")
            pick = current
    dev_rank = sorted(results, key=lambda n: -results[n]["cv"]["mean"])
    return {"pick": pick, "steps": steps, "test_rank": ranked, "dev_rank": dev_rank, "best_tfidf": best_tfidf,
            "rank_differs": dev_rank[0] != ranked[0]}


# ---------------------------------------------------------------- 실행

def run(payload: dict, data: dict) -> None:
    avail = [k for k in KEYS if (EE.CACHE / k / "category.npy").exists()]
    embedders = {k: EE.cached_embedder(k) for k in avail}
    parents = sorted({r["parent"] for r in data["sent_test"]} | {r["parent"] for r in data["cond_test"]}
                     | {d["parent"] for d in data["docs_test"]} | {p["parent_id"] for p in data["programs_test"]})
    boot = Boot(parents)
    res = payload.setdefault("results", {})
    # ---- §7 현재 설정 (기준선)
    final7 = X.train_final(data, STORED_CHOSEN(data))
    type_rules = M.select_type_rules(data["cond_dev"], sorted(VD.TYPE_KEYWORDS))
    assert {t: [w for w, _ in ws] for t, ws in type_rules.items()} == {t: [w for w, _ in ws] for t, ws in final7["type_rules"].items()}
    sent7, type7 = PipelineAdapter(final7["sentence"]), PipelineAdapter(final7["type"])

    class Cat7:
        def predict(self, docs):
            return X.predict_category(final7, [d["x"] for d in docs])

    # ---- 문장 라벨
    tasks = {"sentence": sentence_arms(), "type": type_arms(), "category": category_arms()}
    for task, arms in tasks.items():
        res.setdefault(task, {})
        for arm in arms:
            if arm.get("emb") and arm["emb"] not in avail:
                continue  # 임베딩 캐시가 아직 없는 모델은 다음 실행에서
            if arm["name"] in res[task]:
                log(f"{task} {arm['name']}: 이미 있음 (다시 실행하지 않음)")
                continue
            t0 = time.time()
            cv = {"sentence": cv_sentence, "type": cv_type, "category": cv_category}[task](arm, data, embedders)
            cfg = parse_cfg(cv["best"])
            t1 = time.time()
            if task == "sentence":
                keep = X.sentence_train_filter("S2")
                train = [r for r in data["sent_dev"] if keep(r)]
                model = fit_text(arm, cfg, train, [r["y"] for r in train], embedders, 60000)
                test = test_sentence(model, data, boot, time.time() - t1)
            elif task == "type":
                model = fit_text(arm, cfg, data["cond_dev"], [r["y"] for r in data["cond_dev"]], embedders, 30000)
                test = test_type(model, type_rules, data, boot, time.time() - t1)
            else:
                docs = [d for d in data["docs_dev"] if d["x"]]
                model = category_model(arm, C=cfg.get("C", 16.0), w=cfg.get("w", 1.0), th=cfg["th"], embedders=embedders)
                model.fit(docs, E.to_matrix([d["y"] for d in docs]))
                test = test_category(model, data, boot, time.time() - t1)
            res[task][arm["name"]] = {"arm": arm, "cv": cv, "config": cfg, "test": test, "tfidf_only": is_tfidf_only(arm),
                                      "cv_seconds": round(t1 - t0, 1)}
            log(f"{task} {arm['name']}: dev {cv['mean']:.3f}±{cv['sd']:.3f} ({cv['best']}) · test {test['macro_f1']:.3f} "
                f"[{test['ci']['lo']:.3f}, {test['ci']['hi']:.3f}]")
            EE.save(payload)
        # §7 현재 설정 행
        if task == "sentence":
            ref_cv = res[task]["TF-IDF"]["cv"]["configs"]["C=16|w=1"]
            test = test_sentence(sent7, data, boot, 0.0)
        elif task == "type":
            ref_cv = res[task]["TF-IDF"]["cv"]["configs"]["C=4|w=1"]
            test = test_type(type7, type_rules, data, boot, 0.0)
        else:
            ref_cv = {"mean": STORED["cv"]["category"][STORED["chosen"]["category"]]["macro_f1"], "sd": None, "pooled_only": True}
            test = test_category(Cat7(), data, boot, 0.0)
        res[task]["TF-IDF (§7 현재)"] = {"arm": {"name": "TF-IDF (§7 현재)"}, "cv": {**ref_cv, "best": "§7"}, "config": {},
                                         "test": test, "tfidf_only": True}
        EE.save(payload)

    if len(avail) < len(KEYS):
        log(f"임베딩 캐시가 아직 없는 모델 {sorted(set(KEYS) - set(avail))}: 비교군만 저장하고 판정·선정은 모두 끝난 뒤에 한다")
        return

    # ---- 판정: 문장·유형 상위 2개
    verdicts = payload.setdefault("verdicts", {})
    verdicts.setdefault("현재(§7)", verdict_summary(verdict_pairs(sent7, type7, type_rules, data), boot))
    base_v = verdicts["현재(§7)"]
    assert (base_v["false_eligible"], base_v["gold_ineligible"]) == FE_LIMIT, base_v
    vt = {"sentence": {}, "type": {}}
    for task in ("sentence", "type"):
        ranked = sorted(res[task], key=lambda n: -res[task][n]["test"]["macro_f1"])[:2]
        for name in ranked:
            key = f"{task}:{name}"
            if key not in verdicts:
                if name == "TF-IDF (§7 현재)":
                    verdicts[key] = base_v
                else:
                    r = res[task][name]
                    if task == "sentence":
                        keep = X.sentence_train_filter("S2")
                        train = [x for x in data["sent_dev"] if keep(x)]
                        m = fit_text(r["arm"], r["config"], train, [x["y"] for x in train], embedders, 60000)
                        verdicts[key] = verdict_summary(verdict_pairs(m, type7, type_rules, data), boot)
                    else:
                        m = fit_text(r["arm"], r["config"], data["cond_dev"], [x["y"] for x in data["cond_dev"]], embedders, 30000)
                        verdicts[key] = verdict_summary(verdict_pairs(sent7, m, type_rules, data), boot)
                log(f"판정 {key}: 일치율 {verdicts[key]['agreement']:.3f} 오충족률 {verdicts[key]['fe']:.3f}")
                EE.save(payload)
            vt[task][name] = verdicts[key]
    selection = {"sentence": select("sentence", res["sentence"], vt["sentence"]),
                 "type": select("type", res["type"], vt["type"]),
                 "category": select("category", res["category"], None)}
    payload["selection"] = selection
    # ---- 고른 문장·유형을 함께 넣은 판정 (전후 비교)
    picks = {t: selection[t]["pick"] for t in ("sentence", "type")}
    key = f"선정:{picks['sentence']}+{picks['type']}"
    if key not in verdicts:
        def build(task):
            name = picks[task]
            if name == "TF-IDF (§7 현재)":
                return sent7 if task == "sentence" else type7
            r = res[task][name]
            if task == "sentence":
                keep = X.sentence_train_filter("S2")
                train = [x for x in data["sent_dev"] if keep(x)]
                return fit_text(r["arm"], r["config"], train, [x["y"] for x in train], embedders, 60000)
            return fit_text(r["arm"], r["config"], data["cond_dev"], [x["y"] for x in data["cond_dev"]], embedders, 30000)
        verdicts[key] = verdict_summary(verdict_pairs(build("sentence"), build("type"), type_rules, data), boot)
    payload["selected_verdict_key"] = key
    log(f"선정: {json.dumps({t: s['pick'] for t, s in selection.items()}, ensure_ascii=False)} · 판정 {verdicts[key]['agreement']:.3f}/{verdicts[key]['fe']:.3f}")
    EE.save(payload)
    from ml.experiment_embedding_report import write
    write(payload)


def STORED_CHOSEN(data):
    data["cv"] = EE.STORED["cv"]
    return EE.STORED["chosen"]


STORED = EE.STORED
