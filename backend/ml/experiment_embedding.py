"""TF-IDF vs 로컬 임베딩 비교 (2026-12-03). experiment_macro.py의 분할·fold·평가 함수를 그대로 쓴다.

    cd backend && python ml/experiment_embedding.py check    # A3: §7 최종 설정(TF-IDF) 재실행 → 기록과 같은지
    cd backend && python ml/experiment_embedding.py embed    # 임베딩 3종을 한 번만 계산해 ml/cache/<모델>/*.npy 로 저장
    cd backend && python ml/experiment_embedding.py run      # dev 교차검증 → test → 판정 → 선정 → JSON·보고서
    cd backend && python ml/experiment_embedding.py render

- 분할: 300건 정답 세트의 dev/test. dev 안은 '공고 그룹' 단위 5겹 (experiment_macro.make_folds).
- 분류기: 모두 로지스틱 회귀(class_weight=balanced). 하이퍼파라미터는 모든 비교군이 같은 후보에서 dev 교차검증 평균 Macro F1로 고른다.
  C ∈ {1, 4, 16}, 사업 분류 임계값 ∈ {0.2, 0.3, 0.4, 0.5}, 결합 시 임베딩 가중치 ∈ {0.5, 1, 2}.
  (분야 대표 벡터 유사도는 점수가 코사인 유사도라 임계값 후보를 0.30~0.98로 둔다.)
- §7 최종 설정과 맞추기 위해 문장 라벨 학습에는 모든 비교군에 S2(추가 150건 자격 구간 '기타' 제외)를,
  조건 유형에는 모든 비교군에 T2 키워드 규칙(먼저 적용)을 똑같이 쓴다. 판정 값 변환은 V2.
- 최종 선정은 사용자 규칙(300건 test Macro F1 순위 · 오충족률 · TF-IDF와 0.005 미만 차이면 TF-IDF)을 따른다.
"""
from __future__ import annotations

import csv
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import ml.experiment_macro as X  # noqa: E402  (django.setup 포함)

import numpy as np  # noqa: E402

from ml import model_v2 as M  # noqa: E402
from ml import value_dict as VD  # noqa: E402
from ml.textify import split_sentences  # noqa: E402

E = X.E
CACHE = BACKEND / "ml" / "cache"
OUT_JSON = X.ROOT / "docs" / "ml" / "embedding_comparison.json"
OUT_MD = X.ROOT / "docs" / "ml" / "embedding_comparison.md"
STORED = json.loads(X.OUT_JSON.read_text(encoding="utf-8"))
BASELINE = {"sentence": 0.557, "type": 0.508, "category": 0.445, "agreement": 0.566, "fe": 0.053}
log = X.log


def save(payload: dict) -> None:
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8", newline="\n")


def load_payload() -> dict:
    return json.loads(OUT_JSON.read_text(encoding="utf-8")) if OUT_JSON.exists() else {}


# ---------------------------------------------------------------- A3 기준선

def check() -> dict:
    data = X.load_all()
    data["cv"] = STORED["cv"]
    final = X.train_final(data, STORED["chosen"])
    t = X.evaluate_test(final, data)
    a = X.verdict_scores(X.stage_pairs(final, data, data["programs_test"], "a"))
    got = {"sentence": t["sentence"]["macro_f1"], "type": t["type"]["macro_f1"], "category": t["category"]["macro_f1"],
           "agreement": a["fixed"]["agreement"], "fe": a["fixed"]["false_eligible_rate"]}
    same = all(round(got[k], 3) == BASELINE[k] for k in BASELINE)
    log(f"기준선 재실행: {json.dumps({k: round(v, 4) for k, v in got.items()})} · 기록과 같음 {same}")
    if not same:
        raise SystemExit(f"기준선이 기록과 다르다: {got} vs {BASELINE}")
    return {"setting": STORED["chosen"], "recorded": BASELINE, "rerun": got, "same": same,
            "false_eligible": [a["fixed"]["false_eligible"], a["fixed"]["gold_ineligible"]]}


# ---------------------------------------------------------------- 데이터 (문맥 포함)

def sentence_rows_with_context() -> list[dict]:
    """experiment_macro.load_sentence_rows와 같은 행 + 문맥(앞뒤 2줄)·자격 구간 표시(소제목 규칙)."""
    base = X.load_sentence_rows()
    by_parent = defaultdict(list)
    raw = list(csv.DictReader((X.GOLD / "sentences.csv").open(encoding="utf-8-sig")))
    for r in raw:
        by_parent[r["parent_id"]].append(r)
    ctx_of = {}
    for parent, rows in by_parent.items():
        lines = [r["text"] for r in rows]
        for r, c in zip(rows, M.context_rows(lines)):
            ctx_of[r["sent_id"]] = c
    labeled = [r for r in raw if E.norm_label(r["label"]) and r["split"] in ("dev", "test") and r["text"].strip()]
    assert len(labeled) == len(base)
    out = []
    for r, b in zip(labeled, base):
        assert r["text"] == b["x"] and r["parent_id"] == b["parent"]
        c = ctx_of[r["sent_id"]]
        out.append({**b, "ctx": c["ctx"], "flag": c["flag"]})
    return out


def doc_lines(text: str) -> list[str]:
    return [t for _, t in split_sentences([text])] if text else []


def load() -> dict:
    data = X.load_all()
    rows = sentence_rows_with_context()
    data["sent_dev"] = [r for r in rows if r["split"] == "dev"]
    data["sent_test"] = [r for r in rows if r["split"] == "test"]
    for d in data["docs_dev"] + data["docs_test"]:
        d["lines"] = doc_lines(d["x"])
    return data


# ---------------------------------------------------------------- 임베딩 캐시

def needed_texts(data: dict) -> dict[str, list[str]]:
    sent = set()
    for r in csv.DictReader((X.GOLD / "sentences.csv").open(encoding="utf-8-sig")):
        if r["split"] in ("dev", "test") and r["text"].strip():
            sent.add(r["text"])
    for d in data["docs_dev"] + data["docs_test"]:
        sent.update(d["lines"])
    cond = {r["x"] for r in data["cond_dev"] + data["cond_test"]}
    return {"sentence": sorted(sent), "condition": sorted(cond), "category": [M.CATEGORY_DESCRIPTIONS[c] for c in M.CATEGORIES]}


def embed_all(data: dict) -> dict:
    texts = needed_texts(data)
    info = {}
    for key in M.EMBEDDING_MODELS:
        folder = CACHE / key
        folder.mkdir(parents=True, exist_ok=True)
        info[key] = {}
        embedder = M.Embedder(key)
        for task, items in texts.items():
            npy, idx = folder / f"{task}.npy", folder / f"{task}.texts.json"
            if npy.exists() and idx.exists() and json.loads(idx.read_text(encoding="utf-8")) == items:
                log(f"{key} {task}: 캐시 있음 ({len(items)}건), 다시 계산하지 않음")
                info[key][task] = {"n": len(items), "seconds": None}
                continue
            t0 = time.time()
            vec = encode_resumable(embedder, items, folder / f"{task}.parts")
            np.save(npy, vec)
            idx.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
            info[key][task] = {"n": len(items), "dim": int(vec.shape[1]), "seconds": round(time.time() - t0, 1)}
            log(f"{key} {task}: {len(items)}건 {vec.shape[1]}차원 {time.time() - t0:.0f}초")
    return info


CHUNK = 2000


def encode_resumable(embedder: M.Embedder, items: list[str], parts: Path) -> np.ndarray:
    """CHUNK건씩 계산해 부분 파일로 저장한다. 중간에 끊겨도 다시 실행하면 저장된 부분은 다시 계산하지 않는다."""
    parts.mkdir(parents=True, exist_ok=True)
    out = []
    for start in range(0, len(items), CHUNK):
        f = parts / f"{start:06d}_{len(items)}.npy"
        if f.exists():
            out.append(np.load(f))
            continue
        t0 = time.time()
        v = embedder.encode(items[start:start + CHUNK])
        np.save(f, v)
        out.append(v)
        log(f"  {embedder.key} {start + len(v)}/{len(items)} ({len(v) / (time.time() - t0):.1f}건/초)")
    vec = np.concatenate(out) if out else np.zeros((0, 1), dtype=np.float32)
    for f in parts.iterdir():
        f.unlink()
    parts.rmdir()
    return vec


def cached_embedder(key: str) -> M.Embedder:
    cache = {}
    for task in ("sentence", "condition", "category"):
        items = json.loads((CACHE / key / f"{task}.texts.json").read_text(encoding="utf-8"))
        vec = np.load(CACHE / key / f"{task}.npy")
        cache.update(zip(items, vec))
    return M.Embedder(key, cache)


# ---------------------------------------------------------------- 실행

def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "run"
    payload = load_payload()
    payload["date"] = date.today().isoformat()
    # check·embed는 오래 걸리므로 끝난 시점에 JSON을 다시 읽어 자기 키만 바꾼다
    # (동시에 돈 run의 결과를 시작 시점 사본으로 덮어쓰지 않도록. 2026-12-03 실제로 한 번 덮어써 run을 다시 돌렸다.)
    if mode == "check":
        result = check()
        payload = load_payload()
        payload["baseline_check"] = result
        save(payload)
    elif mode == "embed":
        result = embed_all(load())
        payload = load_payload()
        for key, tasks in result.items():  # 캐시에서 읽은 항목(seconds=None)은 이전 기록을 남긴다
            old = payload.setdefault("embedding", {}).setdefault(key, {})
            for task, info in tasks.items():
                if info.get("seconds") is not None or task not in old:
                    old[task] = info
        save(payload)
    elif mode == "run":
        from ml.experiment_embedding_run import run
        run(payload, load())
    elif mode == "render":
        from ml.experiment_embedding_report import write
        write(payload)


if __name__ == "__main__":
    main()
