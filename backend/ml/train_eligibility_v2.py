"""eligibility_v2 최종 학습 (2026-12-03). docs/ml/embedding_comparison.json의 과제별 선정 결과로 300건 전체(dev+test)를 1번 학습한다.

    cd backend && python ml/train_eligibility_v2.py

- 문장 라벨: S2 학습 필터(추가 150건 자격 구간 '기타' 제외), 문맥(앞뒤 2문장·자격 구간 표시)은 선정 설정에 따른다.
- 조건 유형: 선정 모델 + T2 키워드 규칙(300건 조건에서 다시 고름).
- 사업 분류: 선정 모델. §7 설정이면 '지원내용' 구간 입력 · 분류별 임계값(dev 교차검증으로 고른 값) · 희귀 분류 키워드 규칙(300건에서 다시 고름).
- 저장: ml/models/eligibility_v2/ (eligibility_v1은 그대로 둔다). 임베딩을 쓰면 모델 이름·접두어·가중치를 meta.json에 남긴다.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import ml.experiment_embedding as EE  # noqa: E402  (django.setup 포함)

import joblib  # noqa: E402
import numpy as np  # noqa: E402

from ml import model_v2 as M  # noqa: E402
from ml import value_dict as VD  # noqa: E402

X, E = EE.X, EE.E
OUT = BACKEND / "ml" / "models" / "eligibility_v2"
CURRENT = "TF-IDF (§7 현재)"


def main() -> None:
    payload = EE.load_payload()
    sel, res = payload["selection"], payload["results"]
    data = EE.load()
    embedders = {k: EE.cached_embedder(k) for k in M.EMBEDDING_MODELS}

    # ---- 문장 라벨
    keep = X.sentence_train_filter("S2")
    sent_rows = [r for r in data["sent_dev"] + data["sent_test"] if keep(r)]
    pick = sel["sentence"]["pick"]
    arm = {"tfidf": True, "emb": None, "context": False} if pick == CURRENT else res["sentence"][pick]["arm"]
    cfg = {"C": X.BASE["sentence_C"]} if pick == CURRENT else res["sentence"][pick]["config"]
    sentence = M.TextModel(tfidf=arm["tfidf"], emb=arm["emb"], weight=cfg.get("w", 1.0), context=arm["context"], C=cfg["C"])
    if arm["emb"]:
        sentence.set_embedder(embedders[arm["emb"]])
    sentence.fit(sent_rows, [r["y"] for r in sent_rows])

    # ---- 조건 유형
    conds = data["cond_dev"] + data["cond_test"]
    pick_t = sel["type"]["pick"]
    arm_t = {"tfidf": True, "emb": None, "context": False} if pick_t == CURRENT else res["type"][pick_t]["arm"]
    cfg_t = {"C": X.BASE["type_C"]} if pick_t == CURRENT else res["type"][pick_t]["config"]
    type_model = M.TextModel(tfidf=arm_t["tfidf"], emb=arm_t["emb"], weight=cfg_t.get("w", 1.0), context=False, C=cfg_t["C"],
                             max_features=30000)
    if arm_t["emb"]:
        type_model.set_embedder(embedders[arm_t["emb"]])
    type_model.fit(conds, [r["y"] for r in conds])
    type_rules = M.select_type_rules(conds, sorted(VD.TYPE_KEYWORDS))

    # ---- 사업 분류
    docs = [d for d in data["docs_dev"] + data["docs_test"] if d["x"]]
    Y = E.to_matrix([d["y"] for d in docs])
    pick_c = sel["category"]["pick"]
    if pick_c == CURRENT:
        data["cv"] = EE.STORED["cv"]
        input_variant, cw, c_text, th_mode, mode = EE.STORED["chosen"]["category"].split("|")
        category = M.CategoryModel(kind="tfidf", C=float(c_text.split("=")[1]), input=input_variant)
        category.fit(docs, Y)
        category.thresholds = np.array(dev_thresholds(data))
        texts = [category._text(d) for d in docs]
        category.rules = {c: [(w, k) for w, k, _ in ws] for c, ws in X.select_category_rules(texts, Y).items()}
        category.rule_mode = mode
    else:
        r = res["category"][pick_c]
        a, cfg_c = r["arm"], r["config"]
        if a["kind"] == "proto":
            category = M.PrototypeCategoryModel(a["emb"], threshold=cfg_c["th"])
        else:
            category = M.CategoryModel(kind=a["kind"], emb=a["emb"], weight=cfg_c.get("w", 1.0), C=cfg_c.get("C", 16.0),
                                       input="full", threshold=cfg_c["th"])
        if a.get("emb"):
            category.set_embedder(embedders[a["emb"]])
        category.fit(docs, Y)

    OUT.mkdir(parents=True, exist_ok=True)
    for name, model in (("sentence_label", sentence), ("condition_type", type_model), ("category", category)):
        model.set_embedder(None)
        joblib.dump(model, OUT / f"{name}.joblib", compress=3)
    (OUT / "type_rules.json").write_text(json.dumps({t: [[w, p] for w, p in ws] for t, ws in type_rules.items()}, ensure_ascii=False, indent=1),
                                         encoding="utf-8", newline="\n")
    meta = {
        "date": date.today().isoformat(), "trained_on": "300건 정답세트 dev+test", "source": "자동추출(eligibility_v2)",
        "selection": {t: sel[t]["pick"] for t in ("sentence", "type", "category")},
        "sentence": {**sentence.describe(), "train_filter": "S2"}, "type": {**type_model.describe(), "rules": "T2"},
        "category": category.describe(), "value_variant": "V2",
        "counts": {"sentences": len(sent_rows), "conditions": len(conds), "documents": len(docs)},
        "report": "docs/ml/embedding_comparison.md",
    }
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    EE.log(f"저장: {sorted(p.name for p in OUT.iterdir())} · {json.dumps(meta['selection'], ensure_ascii=False)}")


def dev_thresholds(data: dict) -> list[float]:
    """§7 사업 분류 임계값: experiment_macro.train_final과 같이 dev 교차검증 확률로 고른 분류별 값."""
    final7 = X.train_final(data, EE.STORED["chosen"])
    return list(final7["category"]["thresholds"])


if __name__ == "__main__":
    main()
