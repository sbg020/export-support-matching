"""experiment_embedding.py 결과(JSON) → docs/ml/embedding_comparison.md"""
from __future__ import annotations

import ml.experiment_embedding as EE

TASK_NAMES = {"sentence": "문장 라벨 (5종)", "type": "조건 유형 (29종)", "category": "사업 분류 (15개, 다중 라벨)"}


def f3(x) -> str:
    return "-" if x is None else f"{x:.3f}"


def pct(x) -> str:
    return "-" if x is None else f"{x * 100:.1f}%"


def cfg_text(cfg: dict) -> str:
    if not cfg:
        return "§7 설정"
    parts = []
    if "C" in cfg:
        parts.append(f"C={cfg['C']:g}")
    if cfg.get("w", 1.0) != 1.0 or "w" in cfg and False:
        parts.append(f"가중치 {cfg['w']:g}")
    elif "w" in cfg:
        parts.append(f"가중치 {cfg['w']:g}")
    if "th" in cfg:
        parts.append(f"임계값 {cfg['th']:g}")
    return ", ".join(parts)


def render(p: dict) -> str:
    L: list[str] = []
    w = L.append
    w("# TF-IDF vs 로컬 임베딩 비교와 최종 선정 (2026-12-03)")
    w("")
    w("> `backend/ml/experiment_embedding.py` · 결과 JSON `docs/ml/embedding_comparison.json`")
    w("")
    w("## 1. 방법")
    w("")
    w("- 분할: 300건 정답 세트의 dev/test 그대로. dev 안은 '공고 그룹' 단위 5겹 교차검증(experiment_macro와 같은 fold).")
    w("- 분류기: 모두 로지스틱 회귀(class_weight=balanced).")
    w("  - 하이퍼파라미터는 모든 비교군이 같은 후보에서 dev 교차검증 평균 Macro F1로 골랐다.")
    w("  - C ∈ {1, 4, 16}, 사업 분류 임계값 ∈ {0.2, 0.3, 0.4, 0.5}, 결합 시 임베딩 가중치 ∈ {0.5, 1, 2}.")
    w("  - 분야 대표 벡터 유사도는 점수가 코사인 유사도라 임계값 후보를 0.30~0.98(0.02 간격)으로 두었다.")
    w("- 임베딩(로컬, sentence-transformers, 정규화): multilingual-e5-small(입력 앞 \"query: \"), KURE-v1, bge-m3.")
    w("  - 모델·과제별로 `backend/ml/cache/<모델>/*.npy`에 한 번만 계산해 두고 재사용했다(Git 제외).")
    w("- §7 최종 설정과 조건을 맞추었다.")
    w("  - 문장 라벨 학습에는 모든 비교군에 S2(추가 150건 자격 구간 '기타' 제외)를 썼다.")
    w("  - 조건 유형에는 모든 비교군에 T2 키워드 규칙(먼저 적용)을 썼다.")
    w("  - 판정 값 변환은 V2다.")
    w("- 문맥 = 앞뒤 2문장 + 자격 구간 표시.")
    w("  - 자격 구간 표시는 40자 이하 소제목 줄에 '신청 자격·지원 대상·제외' 등이 나오면 시작하고, 다른 소제목('지원 내용·신청 방법·제출 서류' 등)에서 끝나는 규칙이다.")
    w("  - 학습과 사이트 추출이 같은 규칙을 쓴다.")
    w("- test 95% 구간: test 원공고 72개를 기존·추가 묶음 안에서 복원추출(1,000회, 시드 20261116). 모든 비교군이 같은 회차를 쓴다.")
    w("- 학습 시간 = dev 전체 학습, 추론 시간 = test 예측.")
    w("  - 임베딩은 캐시에서 읽으므로 임베딩 계산 시간은 2장 표에 따로 적었다.")
    w("- **주의:** 이번 선정은 사용자 규칙에 따라 test Macro F1 순위로 했다. test가 선정에 쓰였으므로 선정된 모델의 test 점수는 낙관적으로 보아야 한다.")
    w("")
    bc = p.get("baseline_check")
    if bc:
        r = bc["rerun"]
        w("### 기준선 확인 (A3)")
        w("")
        w(f"- §7 최종 설정을 같은 분할로 다시 실행했다. 문장 라벨 {f3(r['sentence'])} · 조건 유형 {f3(r['type'])} · 사업 분류 {f3(r['category'])}.")
        w(f"- 판정 일치율 {pct(r['agreement'])} · 오충족률 {pct(r['fe'])} ({bc['false_eligible'][0]}/{bc['false_eligible'][1]}).")
        w(f"- 기록과 같음: {'예' if bc['same'] else '아니오'}")
        w("")
    emb = p.get("embedding")
    if emb:
        w("## 2. 임베딩 계산 (한 번만)")
        w("")
        w("| 모델 | 문장 수 | 차원 | 문장 계산 시간 | 1,000문장당 |")
        w("|---|---|---|---|---|")
        for k, info in emb.items():
            s = info["sentence"]
            per = f"{s['seconds'] / s['n'] * 1000:.0f}초" if s.get("seconds") else "-"
            w(f"| {EE.M.EMBEDDING_MODELS[k][0]} | {s['n']:,} | {s.get('dim', '-')} | {s.get('seconds') or '-'}초 | {per} |")
        w("")
    res = p.get("results", {})
    sel = p.get("selection", {})
    n = 3
    for task in ("sentence", "type", "category"):
        if task not in res:
            continue
        R = res[task]
        w(f"## {n}. {TASK_NAMES[task]}")
        n += 1
        w("")
        aux = {"sentence": ("자격 재현율", "eligibility_recall"), "type": ("A/B/C Macro F1", "abc_macro_f1"),
               "category": ("Macro 재현율", "macro_recall")}[task]
        w(f"| 비교군 | 고른 설정 | dev CV Macro F1 (평균±표준편차) | test Macro F1 [95% 구간] | Micro F1 | {aux[0]} | 학습·추론 초 |")
        w("|---|---|---|---|---|---|---|")
        for name in sorted(R, key=lambda x: -R[x]["test"]["macro_f1"]):
            r = R[name]
            cv = r["cv"]
            sd = f"±{cv['sd']:.3f}" if cv.get("sd") is not None else " (fold 통합)"
            t = r["test"]
            mark = " **(선정)**" if sel.get(task, {}).get("pick") == name else ""
            w(f"| {name}{mark} | {cfg_text(r['config'])} | {cv['mean']:.3f}{sd} | {t['macro_f1']:.3f} [{t['ci']['lo']:.3f}, {t['ci']['hi']:.3f}] | "
              f"{f3(t['micro_f1'])} | {f3(t.get(aux[1]))} | {t['fit_seconds']} · {t['infer_seconds']} |")
        w("")
        if task in sel:
            s = sel[task]
            w(f"- test 순위: {' > '.join(s['test_rank'][:4])} …")
            w(f"- dev CV 순위: {' > '.join(s['dev_rank'][:4])} …")
            if s["rank_differs"]:
                w(f"  - dev CV 1위({s['dev_rank'][0]})와 test 1위({s['test_rank'][0]})가 다르다.")
            w("- 선정 과정:")
            for step in s["steps"]:
                w(f"  - {step}")
            w(f"- **선정: {s['pick']}**")
            w("")
        w("가장 많이 헷갈린 쌍 (test, 정답 → 예측, 건수). 사업 분류는 한 공고에서 놓친 분류 → 잘못 넣은 분류.")
        w("")
        w("| 비교군 | 상위 5쌍 |")
        w("|---|---|")
        for name in sorted(R, key=lambda x: -R[x]["test"]["macro_f1"])[:4]:
            pairs = ", ".join(f"{a}→{b} {c}" for a, b, c in R[name]["test"]["confusions"])
            w(f"| {name} | {pairs} |")
        w("")
    V = p.get("verdicts")
    if V:
        w(f"## {n}. 판정 (자동 추출 → 300건 test, 수정 후 정답)")
        n += 1
        w("")
        w("- 문장 라벨·조건 유형 test 상위 2개 후보를 하나씩 §7 파이프라인에 넣었다(나머지 요소는 §7 그대로).")
        w("- 오충족률은 정답 '신청 불가' 중 '신청 가능'으로 판정한 비율이다.")
        w("")
        w("| 구성 | 일치율 [95% 구간] | 오충족률 [95% 구간] | 기존 150건 | 추가 150건 |")
        w("|---|---|---|---|---|")
        for k, v in V.items():
            label = k.replace("sentence:", "문장 ").replace("type:", "유형 ").replace("선정:", "**선정** ")
            w(f"| {label} | {pct(v['agreement'])} [{pct(v['agreement_ci']['lo'])}, {pct(v['agreement_ci']['hi'])}] | "
              f"{pct(v['fe'])} ({v['false_eligible']}/{v['gold_ineligible']}) [{pct(v['fe_ci']['lo'])}, {pct(v['fe_ci']['hi'])}] | "
              f"{pct(v['fe_old'])} | {pct(v['fe_new'])} |")
        w("")
    if sel:
        w(f"## {n}. 최종 선정 요약")
        n += 1
        w("")
        w("| 과제 | 선정 | test Macro F1 | 현재(§7) | 이유 |")
        w("|---|---|---|---|---|")
        for task in ("sentence", "type", "category"):
            s = sel[task]
            R = res[task]
            w(f"| {TASK_NAMES[task]} | {s['pick']} | {f3(R[s['pick']]['test']['macro_f1'])} | {f3(R['TF-IDF (§7 현재)']['test']['macro_f1'])} | "
              f"{s['steps'][-1]} |")
        w("")
        k = p.get("selected_verdict_key")
        if k and V and k in V:
            b, a = V["현재(§7)"], V[k]
            w(f"- 판정 전후 (300건 test): 일치율 {pct(b['agreement'])} → {pct(a['agreement'])}, 오충족률 {pct(b['fe'])} → {pct(a['fe'])}")
        w("")
    for extra in p.get("notes", []):
        w(extra)
    return "\n".join(L) + "\n"


def write(p: dict) -> None:
    EE.OUT_MD.write_text(render(p), encoding="utf-8", newline="\n")
