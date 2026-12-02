"""experiment_followup.py 결과(JSON)로 보고서(md) 8장을 쓴다."""
from __future__ import annotations

from ml.experiment_macro_report import f3, pct

ORDER = ("V0", "V2", "V2o", "V2a", "V2b")
NAMES = {"V0": "V0 기존 정규식", "V2": "V2 현재 후보 (새 값이 같은 그룹 → OR)", "V2o": "V2o (참고) V2 + 자기 유형 값 보충",
         "V2a": "V2a 새 값은 별도 AND 그룹", "V2b": "V2b 해당 유형 조건이 없을 때만 새 값"}


def ci(m: dict, as_pct: bool) -> str:
    f = pct if as_pct else f3
    return f"{f(m['point'])} [{f(m['lo'])}, {f(m['hi'])}]"


def dci(m: dict, as_pct: bool) -> str:
    if as_pct:
        return f"{m['point'] * 100:+.1f}%p [{m['lo'] * 100:+.1f}, {m['hi'] * 100:+.1f}]"
    return f"{m['point']:+.3f} [{m['lo']:+.3f}, {m['hi']:+.3f}]"


def fe_cell(v: dict) -> str:
    return f"{pct(v['false_eligible_rate'])} ({v['false_eligible']}/{v['gold_ineligible']})"


def render(payload: dict) -> str:
    L: list[str] = []
    w = L.append
    w("## 8. 후속: 저장 후보 재채점 · 신뢰구간 · OR 결합 수정 (2026-12-02)")
    w("")
    w("- 1)·2)는 7-6의 저장 후보 모델 파일(`ml/models/eligibility_v2_candidate/`)을 그대로 불러 채점만 다시 했다.")
    w("  - 다시 학습하지 않았고, 설정도 바꾸지 않았다.")
    w("  - 바뀐 것은 정답(R1 수정)뿐이다.")
    w("- 3)은 dev 교차검증에서만 비교했다. 고른 설정은 test에 재지 않았다.")
    w("  - test 평가는 사용자 확인 뒤 한 번만 한다.")
    w("")
    S = payload.get("saved")
    if S:
        R = S["rescored"]["final"]
        B = S["bootstrap"]
        M = B["metrics"]
        w("### 8-1. 저장 후보 재채점 (300건 test, 바뀐 정답)")
        w("")
        w(f"- 확인: {S['verified']}.")
        w("  - 그래서 7-5의 test 숫자와 같은 모델이다.")
        w("- Macro F1(분야·조건 유형·문장 라벨)은 판정 정답과 관계없어 값이 그대로다.")
        w("")
        w("| 판정 (end-to-end) | 쌍 | 일치율 | 오충족률 | 기존 150건 오충족률 | 추가 150건 오충족률 |")
        w("|---|---|---|---|---|---|")
        for basis, label in (("original", "수정 전 정답"), ("fixed", "수정 후 정답")):
            a, ob, nb = R["a"][basis], R["a_by_batch"]["old"][basis], R["a_by_batch"]["new"][basis]
            w(f"| {label} | {a['n']} | {pct(a['agreement'])} | {fe_cell(a)} | {fe_cell(ob)} | {fe_cell(nb)} |")
        w("")
        w("- 수정 후에도 일치율·오충족률이 같다.")
        w("  - R1으로 바뀐 test 11행(P058, 정답 '신청 가능' → '확인 필요')을 후보 모델은 모두 '신청 불가'로 판정한다.")
        w("  - 그래서 수정 전에도 수정 후에도 틀린 행이다.")
        w("")
        w(f"### 8-2. 공고 단위 부트스트랩 95% 신뢰구간 (test 원공고 복원추출 {B['n_boot']}회)")
        w("")
        w(f"- test 원공고 {B['parents']['old'] + B['parents']['new']}개를 묶음 안에서 복원추출했다(기존 {B['parents']['old']}개 · 추가 {B['parents']['new']}개).")
        w("  - 한 공고의 문장·조건·판정 쌍은 함께 뽑힌다.")
        w(f"  - 구간은 2.5~97.5 백분위다. 시드는 {B['seed']}.")
        w("- Macro F1은 매 회차에 정답 사례가 1건 이상인 라벨의 F1 평균이다(점추정과 같은 정의).")
        w("- 비교용 기존 설정(S0·T0·V0)은 같은 dev로 다시 학습해 7-5 숫자와 같음을 확인했다.")
        w("  - 차이 구간은 같은 추출 회차끼리 뺀 값이다.")
        w("")
        w("| 지표 | 저장 후보 | 기존 설정 | 차이 (후보 − 기존) | 차이 > 0 비율 |")
        w("|---|---|---|---|---|")
        rows = [("분야 Macro F1", "category", False), ("조건 유형 Macro F1", "type", False), ("문장 라벨 Macro F1", "sentence", False),
                ("판정 일치율 (수정 전)", "agreement|original", True), ("판정 일치율 (수정 후)", "agreement|fixed", True),
                ("오충족률 (수정 후)", "fe|fixed", True), ("오충족률 · 기존 150건", "fe_old|fixed", True),
                ("오충족률 · 추가 150건", "fe_new|fixed", True)]
        for label, key, as_pct in rows:
            d = M["diff"][key]
            w(f"| {label} | {ci(M['final'][key], as_pct)} | {ci(M['baseline'][key], as_pct)} | {dci(d, as_pct)} | {pct(d['share_above_0'])} |")
        w("")
        w("- 오충족률은 수정 전·후가 같다(정답 '신청 불가' 행은 R1에서 바뀌지 않았다).")
        if M["final"]["fe_old|fixed"]["hi"] == 0:
            w("- 기존 150건 오충족률은 저장 후보가 모든 회차에서 0이다. 구간 [0, 0]은 '0이 확실하다'는 뜻이 아니다.")
            w("  - 이 test 묶음에서 한 번도 나오지 않았다는 뜻이다.")
        w("- 오충족은 소수 공고에 몰려 있다. 그래서 공고 단위로 뽑으면 오충족률 구간이 넓다.")
        w("")
    D = payload.get("dev")
    if D:
        V = D["verdict"]
        C = D["criterion"]
        w("### 8-3. V2 OR 결합 수정 비교 (300건 dev 교차검증만, test 미평가)")
        w("")
        w("V2는 A01~A04 문장 하나에서 지역·기업 유형·업종 값을 모두 뽑는다.")
        w("- 문장 유형과 다른 '새로 뽑은 값'이 정답의 같은 유형 조건과 같은 그룹에 들어간다.")
        w("  - 같은 그룹은 OR로 묶인다.")
        w("  - 그래서 확인이 필요한 조건이 다른 값 하나로 충족 처리되는 일이 생긴다(7-2 (c) 해석).")
        w("")
        w("비교안:")
        w("- **V2a**: 새로 뽑은 값을 값마다 별도 그룹에 넣는다(AND).")
        w("- **V2b**: 같은 공고에 그 유형(지역·기업 유형·업종, 필수/제외 구분)으로 분류된 문장이 없을 때만 새 값을 넣는다.")
        w("- 두 안 모두 문장 유형 자체의 값을 못 뽑았으면 V1 값을 넣는다(V2는 이때 그 문장 유형 조건이 빠진다).")
        w("  - 이 보충만 한 것을 V2o로 참고 표시했다.")
        w("")
        w(f"채택 기준:")
        w(f"- 추가 150건 dev 오충족률(수정 후 정답)이 기존 설정 S0·T0·V0의 {pct(C['base_new_fe'])}보다 높지 않을 것.")
        w(f"  - 현재 후보 S2·T2·V2는 {pct(C['current_new_fe'])}이다.")
        w("- 통과한 조합 중 dev 판정 일치율(수정 후 정답)이 가장 높은 것을 고른다.")
        w("- 추가 150건은 R1 수정 대상이 아니어서 그 오충족률은 수정 전·후 정답에서 같다.")
        w("- 문장 S0·S1·S2 × 유형 T0·T2 조합을 모두 쟀다.")
        w("  - 문장·유형 모델은 7-4와 같은 fold로 다시 학습했다.")
        w("  - S0·T0·V0, S2·T2·V2, S1·T0·V2의 수정 전 기준 판정이 7-4와 같음을 확인했다.")
        w("")
        w("| 문장 | 유형 | 값 | 일치율 (수정 후) | 오충족률 전체 | 기존 150건 | 추가 150건 | 기준 통과 |")
        w("|---|---|---|---|---|---|---|---|")
        for s in ("S0", "S1", "S2"):
            for t in ("T0", "T2"):
                for v in ORDER:
                    k = f"{s}|{t}|{v}"
                    x = V[k]
                    ok = "참고" if v == "V2o" else ("통과" if k in D["adoptable"] else "×")
                    mark = " **(고름)**" if k == D["pick"] else ""
                    w(f"| {s} | {t} | {v}{mark} | {pct(x['all']['fixed']['agreement'])} | {fe_cell(x['all']['fixed'])} | "
                      f"{fe_cell(x['old']['fixed'])} | {fe_cell(x['new']['fixed'])} | {ok} |")
        w("")
        pk = D["pick"]
        s, t, v = pk.split("|")
        x = V[pk]
        cur = V["S2|T2|V2"]
        w("**dev 결과로 고른 설정 (test 미평가)**")
        w("")
        w(f"- 조합: 문장 {s} · 유형 {t} · 값 {NAMES[v]}")
        w(f"  - 일치율: {pct(x['all']['fixed']['agreement'])}. 현재 후보 S2·T2·V2는 {pct(cur['all']['fixed']['agreement'])}.")
        w(f"  - 추가 150건 오충족률: {fe_cell(x['new']['fixed'])}. 현재 후보는 {fe_cell(cur['new']['fixed'])}.")
        w(f"  - 수정 전 정답 기준 일치율: {pct(x['all']['original']['agreement'])}")
        if D.get("pick_with_saved_s2t2") and D["pick_with_saved_s2t2"] != pk:
            k2 = D["pick_with_saved_s2t2"]
            y = V[k2]
            passing = [k.split("|")[2] for k in D["adoptable"] if k.startswith("S2|T2|")]
            w(f"- 저장 후보의 문장·유형(S2·T2)을 그대로 두면 기준을 통과하는 값 변환은 {', '.join(passing)}뿐이다.")
            w(f"  - {k2.split('|')[2]}: 일치율 {pct(y['all']['fixed']['agreement'])}, 추가 150건 오충족률 {fe_cell(y['new']['fixed'])}.")
        # 해석: 같은 문장·유형에서 V2 계열의 오충족 수가 같은지
        same_fe = all(len({V[f"{s_}|{t_}|{v_}"]["all"]["fixed"]["false_eligible"] for v_ in ("V2", "V2o", "V2a", "V2b")}) == 1
                      for s_ in ("S0", "S1", "S2") for t_ in ("T0", "T2"))
        if same_fe:
            g = V["S2|T2|V2"]["new"]["fixed"]["false_eligible"] - V["S2|T2|V0"]["new"]["fixed"]["false_eligible"]
            w("")
            w("**해석**")
            w("")
            w("- 문장·유형이 같으면 V2·V2o·V2a·V2b의 오충족 수가 모든 조합에서 같다.")
            w("  - 즉 dev end-to-end에서는 OR 결합이 오충족의 원인이 아니었다.")
            w("  - V2a가 바꾼 것은 '확인 필요' ↔ '신청 불가' 쪽이다. 그래서 일치율만 오른다.")
            w(f"- S2·T2에서 V2 계열이 V0보다 추가 150건 오충족이 {g}쌍 많은 것은 값 결합 방식과 무관하다.")
            w("  - 값사전 정규화·여러 값 추출 자체에서 생긴다.")
            w("- 7-2 (c)의 오충족률 10.6%는 정답 조건의 그룹을 그대로 쓰는 단계에서 새 값이 정답 그룹에 들어가 생긴 것이다.")
            w("  - end-to-end(모델이 그룹을 정하는 경우)와는 구조가 다르다.")
            w("- 추가 150건 오충족률을 크게 낮춘 것은 값 변환이 아니라 문장 S1이다.")
            w("  - S1은 추가 150건 '기타' 문장을 학습에서 뺀다. 그래서 자격 문장을 더 많이 잡고, 조건이 늘어 '신청 가능'이 줄어든다.")
        if s != "S2":
            sm = D["sentence_macro"]
            w(f"- 주의: 문장 {s}는 문장 라벨 dev Macro F1이 {f3(sm[s])}이다(S2 {f3(sm['S2'])}).")
            w("  - 판정에는 낫지만 문장 라벨 점수는 낮아진다.")
            w("  - 문장 모델을 판정 기준으로 바꿀지는 사용자 결정 사항이다.")
        w("- 이 설정은 test에 재지 않았고, 후보 모델 파일도 바꾸지 않았다.")
        w("")
    w("- 결과 JSON: `docs/ml/goldset300_followup.json`")
    return "\n".join(L)
