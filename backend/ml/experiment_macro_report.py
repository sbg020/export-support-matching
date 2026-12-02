"""experiment_macro.py 결과(JSON)와 goldset_audit.py 결과로 보고서(md) 구간을 쓴다."""
from __future__ import annotations

PREV_C = {"category_macro": 0.364, "category_micro": 0.654, "sentence_macro": 0.567, "type_macro": 0.473,
          "agreement": 0.382, "false_eligible_rate": 0.053}  # 이전 보고서 (c): 300건 dev 재학습 → 300건 test


def f3(x) -> str:
    return "-" if x is None else f"{x:.3f}"


def pct(x) -> str:
    return "-" if x is None else f"{x * 100:.1f}%"


def dpt(x, y) -> str:
    """두 비율의 차이를 %p로"""
    if x is None or y is None:
        return "-"
    return f"{(x - y) * 100:+.1f}%p"


def d3(x, y) -> str:
    if x is None or y is None:
        return "-"
    return f"{x - y:+.3f}"


def vm(v: dict) -> str:
    return f"{pct(v['agreement'])} · {pct(v['false_eligible_rate'])} ({v['false_eligible']}/{v['gold_ineligible']})"


def vmx(x: dict, basis: str) -> str:
    return vm(x[basis]) if basis in x else "-"


def per_label_table(rows: list[dict], names: dict | None = None, predicted: bool = False) -> list[str]:
    head = "| 분류 | 정밀도 | 재현율 | F1 | support |" + (" 예측 수 |" if predicted else "")
    out = [head, "|---|---|---|---|---|" + ("---|" if predicted else "")]
    for r in rows:
        name = f"{r['label']} {names[r['label']]}" if names and r["label"] in names else r["label"]
        out.append(f"| {name} | {f3(r['precision'])} | {f3(r['recall'])} | {f3(r['f1'])} | {r['support']} |"
                   + (f" {r.get('predicted', '-')} |" if predicted else ""))
    return out


def render(payload: dict, audit: dict) -> str:
    from ml.evaluate_goldset300 import CATEGORY_NAMES
    from ml.experiment_macro import RULE_MODES, SENTENCE_VARIANTS, TYPE_VARIANTS, VALUE_VARIANTS

    cv, chosen = payload["cv"], payload["chosen"]
    L: list[str] = []
    w = L.append
    w("## 7. 판정 일치율 원인 분석과 매크로 점수 개선 실험 (2026-12-02)")
    w("")
    w("사람 검수 없이 진행했다. 공통 규칙은 다음과 같다.")
    w("")
    w("- 설정·임계값·규칙은 모두 300건 dev 교차검증으로만 골랐다. fold는 '공고 그룹' 단위 5겹이다(지원분류 inventory_150의 group:"
      f" 같은 서식·시리즈·재공고는 한 fold). dev 공고 그룹은 {payload['dev_counts']['groups']}개다.")
    w("- test는 마지막에 한 번만 평가했고, test 결과를 본 뒤 설정을 바꾸지 않았다.")
    w("- 정답 파일(엑셀)의 기존 값은 그대로 두었다. 자동 보정 판정은 새 파일 `backend/data/eligibility_goldset/verdicts_autofix.csv`에"
      " 열을 더해 남겼다.")
    w("- 사용자가 승인한 정답 수정 R1(2026-12-02)은 `verdict_corrections.csv`에 따로 적었다(경북 밖 기업 84행 '신청 가능' → '확인 필요').")
    w("  - `verdicts.csv`에 적용했고, 고치기 전 판정은 `final_verdict_before_fix` 열에 남겼다.")
    w("  - 판정 점수는 수정 전(원래 정답)과 수정 후 두 기준으로 적고, 자동 보정 정답(AF1)도 참고로 적었다.")
    w("- 사이트 데이터와 사이트 모델(eligibility_v1)은 바꾸지 않았다.")
    w("")
    if payload.get("test"):
        T, B, S = payload["test"]["final"], payload["test"]["baseline"], payload["stages"]
        w("**요약 (300건 test, 기존 설정 → 최종 설정)**")
        w("")
        w(f"- 분야 Macro F1: {f3(B['category']['macro_f1'])} → {f3(T['category']['macro_f1'])}")
        w(f"- 조건 유형 Macro F1: {f3(B['type']['macro_f1'])} → {f3(T['type']['macro_f1'])}")
        w(f"- 문장 라벨 Macro F1: {f3(B['sentence']['macro_f1'])} → {f3(T['sentence']['macro_f1'])}")
        w(f"- 판정 일치율: {pct(S['baseline']['a']['original']['agreement'])} → {pct(S['final']['a']['original']['agreement'])}")
        w(f"  - 오충족률: {pct(S['baseline']['a']['original']['false_eligible_rate'])} → {pct(S['final']['a']['original']['false_eligible_rate'])}")
        if "fixed" in S["final"]["a"]:
            w(f"- 수정 후 정답 기준 판정 일치율: {pct(S['baseline']['a']['fixed']['agreement'])} → {pct(S['final']['a']['fixed']['agreement'])}")
            w(f"  - 오충족률: {pct(S['baseline']['a']['fixed']['false_eligible_rate'])} → {pct(S['final']['a']['fixed']['false_eligible_rate'])}")
        w("- 일치율이 가장 크게 오른 원인은 A4 값사전 정규화(V2)다.")
        w("- 정답에서는 경북 소재 7개 공고에 검수 판정이 메모와 어긋난 84행이 있어서, 사용자 결정에 따라 '확인 필요'로 고쳤다(7-1).")
        w("")

    # ---------------- A1
    rc = audit["review_changes"]
    w("### 7-1. A1 정답 일관성 점검 (정답 파일만 사용, 모델 예측은 보지 않음)")
    w("")
    w("**다시 계산한 판정과 저장된 판정의 비교**")
    w("")
    w(f"- 자격조건(삭제 제외·추가 포함)으로 다시 계산했다. 다시 계산한 판정은 판정정답의 '기대 판정'과 {audit['rows']:,}행 모두 같았다"
      f"(다른 행 {audit['recompute_vs_expected']}개).")
    w(f"- 저장된 최종 판정(검수 판정이 있으면 검수 판정)과 다른 행은 {audit['recompute_vs_final']['n']}개다. 모두 검수자가 판정을 직접 바꾼 행이다.")
    bs = audit["recompute_vs_final"]["by_batch_split"]
    w(f"  - 기존 dev {bs['기존·dev']} · 기존 test {bs['기존·test']} · 추가 dev {bs['추가·dev']} · 추가 test {bs['추가·test']}")
    w("  - 추가 150건은 검수자가 2,560행 모두에 검수 판정을 적었지만, 기대 판정과 다른 행은 없다.")
    st = audit["condition_status"]
    rv = audit["reviewed_only_vs_final"]["by_batch_split"]
    w(f"- 참고로, '검수대기' 조건까지 빼고 다시 계산하면 {audit['reviewed_only_vs_final']['n']:,}행이 달라진다"
      f"(기존 dev {rv['기존·dev']} · 기존 test {rv['기존·test']} · 추가 dev {rv['추가·dev']} · 추가 test {rv['추가·test']}).")
    w(f"  - 기존 150건 조건 {st.get('기존·검수대기', 0) + st.get('기존·확인', 0) + st.get('기존·수정', 0) + st.get('기존·추가', 0):,}개 중"
      f" {st.get('기존·검수대기', 0)}개가 아직 '검수대기'라서 생기는 차이다. 정답 오류로 보지 않았다.")
    w(f"  - 추가 150건의 '검수대기' 조건은 {st.get('추가·검수대기', 0)}개뿐이다.")
    w("")
    w("**공고별로 본 다른 행 (원인 조건: 조건ID(유형·주제))**")
    w("")
    w("| 공고 | 행 | 기대 → 검수 | 프로필 | 원인 조건 | 검수 메모 |")
    w("|---|---|---|---|---|---|")
    by_prog: dict[str, list] = {}
    for r in audit["recompute_vs_final"]["rows"]:
        by_prog.setdefault(r["program"], []).append(r)
    for prog, rows in sorted(by_prog.items()):
        trans = sorted({f"{r['expected']} → {r['final']}" for r in rows})
        causes = sorted({c for r in rows for c in r["cause"]})
        notes = sorted({r["note"].split("\n")[0][:40] for r in rows if r["note"]})
        w(f"| {prog} | {len(rows)} | {', '.join(trans)} | {', '.join(r['profile'] for r in rows)} | {', '.join(causes)} | {' / '.join(notes) or '-'} |")
    w("")
    w("**검수자가 바꾼 104행의 패턴**")
    w("")
    w("확인 필요 사유 조건을 내용으로 나눴다. 지역은 '수출신고필증상 … 경북 소재', '수행 가능 지역(구미·경산…)'이다."
      " 수출 증빙은 수출신고필증·물류비 발생·EMS 실적 증빙이고, 제품은 'B2C 판매 가능 제품'·원산지·수입 유통 제외다."
      " 기타는 회원·R&D 이력·역량진단처럼 기업 정보로 알 수 없는 조건이다. '지역 일치'는 기업 본사·사업장이 그 지역인지를 뜻한다.")
    w("")
    w("| 기대 → 검수 | 원인 조건 유형 | 주제 | 지역 일치 | 행 |")
    w("|---|---|---|---|---|")
    agg: dict[tuple, int] = {}
    for p in rc["patterns"]:
        key = (f"{p['expected']} → {p['final']}", p["cause_types"], p["cause_themes"], p["region"])
        agg[key] = agg.get(key, 0) + p["n"]
    for key, n in sorted(agg.items(), key=lambda x: -x[1]):
        w(f"| {key[0]} | {key[1]} | {key[2]} | {key[3]} | {n} |")
    region_mismatch = sum(n for k, n in agg.items() if "지역" in k[2] and k[3] == "불일치")
    region_match = sum(n for k, n in agg.items() if "지역" in k[2] and k[3] == "일치")
    w("")
    w(f"- 104행 중 {sum(n for k, n in agg.items() if '지역' in k[2])}행이 경북 소재 조건 7개 공고(P053·P054·P055·P058·P060·P061·P063)다.")
    w(f"  - 기업 지역이 경북인 행은 {region_match}행뿐이다.")
    w(f"  - 나머지 **{region_mismatch}행은 부산·서울·제주 등 경북 밖 기업인데 '신청 가능'으로 바뀌었다.**")
    w("  - 이 공고들은 '사업장 경북 소재' 또는 '수출신고필증상 경북 소재'를 같은 그룹(OR)으로 요구한다.")
    w("  - 검수 메모는 '기업 정보에 입력한 지역과 일치하면 신청 가능'인데, 경북 밖 기업에도 그대로 '신청 가능'을 적어 메모와 어긋난다.")
    w("- 나머지 행은 두 가지다.")
    w("  - 수출 증빙·제품 조건을 기업 정보로 판단한 행 (메모: 수출액이 있으면, 주력 제품으로 확인 가능하면 신청 가능)")
    w("  - 테스트 기업(T01) 한 행씩 개별로 바꾼 행 (C01 회원·C02 진단·C03 인증 등)")
    w("")
    w("**자동 보정 규칙 AF1과 적용 결과** (검수 메모를 글자 그대로 옮김, 기존·추가, dev·test에 같은 규칙)")
    w("")
    w("- 지역 주제 필수 확인 조건: 기업 본사·사업장이 그 지역이면 충족, 아니면 그대로 '확인 필요'.")
    w("- 수출 증빙 주제 필수 확인 조건: 입력 수출액이 0보다 크면 충족.")
    w("- 제품 주제 확인 조건: 제조 기업이면 충족. 수입·유통 제외 조건이면 '해당 없음'으로 본다.")
    w("- 그 밖의 조건은 바꾸지 않는다. 특정 업종 품목, 특정 국가 수출실적, 지원·선정 실적, '이외 지역' 조건이 여기에 들어간다.")
    w("")
    av = rc["autofix_vs_review"]
    w(f"- 검수자가 바꾼 104행 중 AF1이 같은 판정을 낸 행: {av.get('신청 가능 / 신청 가능', 0) + av.get('신청 불가 / 신청 불가', 0)}행.")
    w("  - 다른 행은 대부분 경북 밖 기업 행이다. AF1은 이 행들을 '확인 필요'로 둔다.")
    w("  - 검수 판정 / AF1 판정 분포: " + ", ".join(f"{k} {v}" for k, v in av.items()))
    tc = audit["theme_conditions"]
    w(f"- AF1이 다루는 주제의 확인 조건 수: 기존 150건 {sum(v for k, v in tc.items() if k.startswith('기존'))}개,"
      f" 추가 150건 {sum(v for k, v in tc.items() if k.startswith('추가'))}개.")
    us = audit["unchanged_same_pattern"]
    w(f"- **같은 패턴인데 바뀌지 않은 행: 추가 150건 {us['by_batch_split']['추가·dev'] + us['by_batch_split']['추가·test']}행,"
      f" 기존 150건 {us['by_batch_split']['기존·dev'] + us['by_batch_split']['기존·test']}행.**")
    w("  - 추가 150건 조건은 이런 경우를 처음부터 판정식(지역·수출액 조건)이나 다른 표현으로 적어서, 같은 확인 조건이 없다.")
    w("  - 키워드를 넓게 잡으면 추가 150건 85행(dev 76 · test 9)이 걸린다.")
    w("  - 그러나 걸리는 조건은 '수소 산업 품목 보유', '전력기자재 보유', '중동 22개국 수출실적', '舊 aT 물류비 지원 실적'이다.")
    w("  - 이런 조건은 기업 정보로 판단할 수 없어 같은 패턴으로 세지 않았다.")
    af = audit["autofix_vs_final"]
    w(f"- 자동 보정 판정(AF1)과 원래 정답이 다른 행: {af['n_diff']}행"
      f" (기존 dev {af['by_batch_split']['기존·dev']} · 기존 test {af['by_batch_split']['기존·test']} · 추가 {af['by_batch_split']['추가·dev'] + af['by_batch_split']['추가·test']}).")
    w("  - " + ", ".join(f"{k} {v}" for k, v in af["transition"].items()))
    cr = audit.get("corrections_r1")
    if cr:
        cb = cr["by_batch_split"]
        w(f"- **정답 수정 R1 (2026-12-02 사용자 결정): 경북 밖 기업 {cr['n']}행을 '신청 가능' → '확인 필요'로 되돌렸다.**")
        w(f"  - 기존 dev {cb['기존·dev']} · 기존 test {cb['기존·test']} · 추가 {cb['추가·dev'] + cb['추가·test']}")
        w("  - 규칙: 지역 주제 확인 조건 때문에 기대 판정이 '확인 필요'였는데 검수에서 '신청 가능'으로 바뀐 행 중, 기업 본사·사업장이 그 지역과 맞지 않는 행.")
        w("  - 같은 규칙을 기존·추가, dev·test 모두에 적용했다. 추가 150건에는 해당 행이 없다.")
        w("  - 수정표는 `backend/data/eligibility_goldset/verdict_corrections.csv`다.")
        w("  - `manage.py apply_verdict_corrections`로 `verdicts.csv`에 적용했고, `import_eligibility_goldset`도 다시 내보낼 때 같은 수정을 적용한다.")
        w("  - 고치기 전 값은 `final_verdict_before_fix`, 규칙 ID는 `fix_rule` 열에 있다. 엑셀 원본은 바꾸지 않았다.")
        w("  - 이 점검(위 표)은 수정 전 판정으로 계산한 것이다.")
        w("  - 검수자가 바꾼 나머지 20행은 그대로 두었다. 경북 기업 3행, 수출 증빙·제품 판단, T01 개별 결정이 여기에 들어간다.")
    w("")

    # ---------------- test stages A2/A3
    stages = payload.get("stages")
    if stages:
        w("### 7-2. A2 단계별 판정 (300건 test, 정답 문장·유형을 넣어 본 비교)")
        w("")
        w("각 칸은 판정 일치율 · 오충족률(정답 불가 중 가능으로 판정한 쌍)이다. (b)(c)는 정답 조건의 근거 문장·필수/제외·세부사업을 그대로 쓴다.")
        w("")
        w("| 조건 | 기존 설정 (수정 전) | 기존 설정 (수정 후) | 기존 설정 (자동 보정) | 최종 설정 (수정 전) | 최종 설정 (수정 후) | 최종 설정 (자동 보정) |")
        w("|---|---|---|---|---|---|---|")
        labels = {"a": "(a) 모델 전체", "b": "(b) 정답 문장 + 모델 유형·값", "c": "(c) 정답 문장·유형 + 모델 값", "ceiling": "(참고) 정답 판정식 그대로"}
        for s in ("a", "b", "c", "ceiling"):
            b, f = stages["baseline"][s], stages["final"][s]
            w(f"| {labels[s]} | {vm(b['original'])} | {vmx(b, 'fixed')} | {vm(b['autofix'])} | {vm(f['original'])} | {vmx(f, 'fixed')} | {vm(f['autofix'])} |")
        w("")
        b = stages["baseline"]
        if "fixed" in b["a"]:
            w("- 정답 수정 R1로 test에서 바뀐 행은 11행(P058)이다.")
            w("  - (a)(b)에서는 두 모델 모두 이 행들을 '신청 불가'로 판정해서, 수정 전후 일치율이 같다.")
            w("  - 정답 조건을 쓰는 (c)와 정답 판정식에서는 일치율이 1.0%p 오른다. 수정 후 정답이 정답 조건과 더 잘 맞는다는 뜻이다.")
        w("- 원인 나누기 (기존 설정 모델, 원래 정답 기준):")
        w(f"  - 문장 찾기를 정답으로 바꾸면 (a) → (b)에서 {dpt(b['b']['original']['agreement'], b['a']['original']['agreement'])}.")
        w(f"  - 유형까지 정답으로 바꾸면 (b) → (c)에서 {dpt(b['c']['original']['agreement'], b['b']['original']['agreement'])}.")
        w(f"  - 값 변환까지 정답 판정식으로 바꾸면 (c) → 정답 판정식에서 {dpt(b['ceiling']['original']['agreement'], b['c']['original']['agreement'])}.")
        conf = b["a"]["original"]["confusion"]
        w("- (a)의 정답 × 예측 표 (원래 정답):")
        w("")
        w("| 정답 \\ 예측 | 신청 가능 | 확인 필요 | 신청 불가 |")
        w("|---|---|---|---|")
        for g in ("신청 가능", "확인 필요", "신청 불가"):
            w(f"| {g} | " + " | ".join(str(conf[g][a]) for a in ("신청 가능", "확인 필요", "신청 불가")) + " |")
        w("")
        w("### 7-3. A3 '정답 불가 → 예측 확인 필요' 쌍의 원인 조건 유형 (300건 test)")
        w("")
        a3 = b["a3"]
        w(f"- 기존 설정 모델: {a3['n_pairs']}쌍. 세부사업 기준 {a3['n_programs']}개, 원공고 기준 {a3['n_parents']}건이다"
          f"(16개 프로필 중복을 빼고 공고 단위로 셌다). 정답의 불가 사유 조건 유형별로 세었고, 한 쌍에 유형이 여러 개면 각각 센다.")
        a3f = stages["final"]["a3"]
        w(f"- 최종 설정 모델: {a3f['n_pairs']}쌍 (세부사업 {a3f['n_programs']}개 · 원공고 {a3f['n_parents']}건).")
        w("")
        w("| 불가 사유 유형 | 쌍 (기존) | 세부사업 (기존) | 쌍 (최종) | 세부사업 (최종) |")
        w("|---|---|---|---|---|")
        types = list(a3["by_type"]) + [t for t in a3f["by_type"] if t not in a3["by_type"]]
        for t in types:
            x, y = a3["by_type"].get(t, {"pairs": 0, "programs": 0}), a3f["by_type"].get(t, {"pairs": 0, "programs": 0})
            w(f"| {t} | {x['pairs']} | {x['programs']} | {y['pairs']} | {y['programs']} |")
        w("")
        w("- 사유 유형 조합 상위 (기존): " + ", ".join(f"{k} {v}" for k, v in list(a3["by_combo"].items())[:8]))
        w("")

    # ---------------- dev CV tables
    w("### 7-4. dev 교차검증 결과 (설정 고르기)")
    w("")
    w(f"dev 문장 {payload['dev_counts']['sentences']:,} · 조건 {payload['dev_counts']['conditions']:,} · 원공고 {payload['dev_counts']['documents']}.")
    w("기준은 S0·T0·V0이고, 분야 기준은 '공고 전체·balanced·C=16·공통 임계값·규칙 없음'이다(이전 보고서 (c)와 같은 설정, 단 fold는 공고 그룹 단위).")
    w("")
    w("**A4 값사전 정규화 — 끝단 판정 (dev 교차검증, 원래 정답 / 자동 보정 정답)** — 설정은 정답 수정 R1 전에 수정 전 정답으로 골랐다")
    w("")
    w("| 값 변환 | 문장·유형 기준(S0·T0) 일치율 · 오충족률 | 자동 보정 정답 | 고른 문장·유형(" + f"{chosen['sentence']}·{chosen['type']}) 일치율 · 오충족률 |")
    w("|---|---|---|---|")
    for v, name in VALUE_VARIANTS.items():
        b0 = cv["verdict"][f"S0|T0|{v}"]
        bc = cv["verdict"][f"{chosen['sentence']}|{chosen['type']}|{v}"]
        w(f"| {v} {name} | {vm(b0['original'])} | {vm(b0['autofix'])} | {vm(bc['original'])} |")
    v0, v1 = cv["verdict"]["S0|T0|V0"]["original"], cv["verdict"]["S0|T0|V1"]["original"]
    v2 = cv["verdict"]["S0|T0|V2"]["original"]
    w("")
    w(f"- V1은 기준 대비 일치율 {dpt(v1['agreement'], v0['agreement'])} · 오충족률 {dpt(v1['false_eligible_rate'], v0['false_eligible_rate'])}.")
    w(f"- V2는 일치율 {dpt(v2['agreement'], v0['agreement'])} · 오충족률 {dpt(v2['false_eligible_rate'], v0['false_eligible_rate'])}.")
    w("- V3은 요청 범위 밖이라 채택 후보에서 뺐다. 원인 확인용으로만 쟀다.")
    w("  - V3은 사전으로도 값을 못 만든 A01~A04 문장을 빼는 설정이다. 예: '3. 지원대상 및 규모 :' 같은 머리 줄.")
    w("  - 이런 문장은 같은 그룹을 '확인 필요'로 붙잡아 '불가'를 '확인 필요'로 만드는 원인이다.")
    w("")
    w("**B5 문장 라벨 ('검수 필요' 행은 모든 설정에서 학습·평가에서 뺌)**")
    w("")
    w("| 설정 | Macro F1 | Micro F1(정확도) | 기존 150건 문장만 Macro F1 | 자격 문장 재현율 | 판정 일치율 · 오충족률 (·T0·V0) |")
    w("|---|---|---|---|---|---|")
    for s, name in SENTENCE_VARIANTS.items():
        x = cv["sentence"][s]
        w(f"| {s} {name} | {f3(x['macro_f1'])} | {f3(x['micro_f1'])} | {f3(x['old_only_macro_f1'])} | {f3(x['eligibility_recall'])} | {vm(cv['verdict'][f'{s}|T0|V0']['original'])} |")
    w("")
    w("평가 문장은 세 설정이 같다(추가 150건의 '기타' 문장도 평가에는 넣었다). S1·S2는 학습에서만 뺐다.")
    w("")
    w("S1의 결과:")
    w("")
    w("| 설정 | 판정 일치율 · 오충족률 (·T2·V2) |")
    w("|---|---|")
    for s in SENTENCE_VARIANTS:
        w(f"| {s} | {vm(cv['verdict'][f'{s}|T2|V2']['original'])} |")
    w("")
    w("- S1은 자격 문장을 더 많이 찾는다(자격 문장 재현율이 오른다). 그래서 끝단 판정은 가장 좋고, 오충족률도 크게 내려간다.")
    w("- 그러나 문장 라벨 Macro F1이 내려가서, 미리 정한 기준(과제 Macro F1)으로는 채택하지 않았다.")
    w("  - 평가 문장에 들어 있는 추가 150건의 '기타'는 라벨이 성겨서 실제로는 자격 문장이 섞여 있을 수 있다.")
    w("  - 이 경우 S1의 문장 점수가 낮게 나오는 것은 정답 쪽 문제일 수 있다.")
    w("- 판정을 우선하려면 다음 실험에서 S1을 쓰는 것을 권한다.")
    w("")
    w("**B7 조건 유형 (근거 문장 키워드 규칙 먼저 → 나머지 모델)**")
    w("")
    w(f"희귀 유형(dev 40건 미만, 키워드 후보 있음): {', '.join(cv['type']['rare_types'])}. 키워드는 학습 fold의 조건에서 정밀도 0.8 이상·맞힌 사례 2건 이상만 남겼다.")
    w("")
    w("| 설정 | Macro F1 | Micro F1 | 규칙이 쓰인 유형 | 판정 일치율 · 오충족률 (S0·T·V0) |")
    w("|---|---|---|---|---|")
    for t, name in TYPE_VARIANTS.items():
        x = cv["type"][t]
        w(f"| {t} {name} | {f3(x['macro_f1'])} | {f3(x['micro_f1'])} | {', '.join(x['rules_used']) or '-'} | {vm(cv['verdict'][f'S0|{t}|V0']['original'])} |")
    w("")
    w("**B6 분야 (다중 라벨 one-vs-rest, 공고마다 최소 1개 분류)**")
    w("")
    w("임계값은 평가 fold 밖의 교차검증 확률로 골랐다. '공통'은 한 값이고, '분류별'은 분류마다 F1이 최대인 값이다."
      " 규칙 키워드도 평가 fold 밖 공고로만 골랐다(정밀도 0.5 이상·맞힌 공고 2건 이상).")
    w("")
    w("| 입력 | class_weight | C | 임계값 | 규칙 | Macro F1 | Micro F1 | support 5+ Macro | 희귀 분류 Macro |")
    w("|---|---|---|---|---|---|---|---|---|")
    cat_keys = [k for k in cv["category"] if not k.startswith("rules_alone")]
    cat_keys.sort(key=lambda k: -cv["category"][k]["macro_f1"])
    names_in = {"full": "공고 전체", "section": "지원내용 구간"}
    names_th = {"global": "공통", "class": "분류별"}
    for k in cat_keys:
        inp, cw, c, th, mode = k.split("|")
        x = cv["category"][k]
        mark = " **(채택)**" if k == chosen["category"] else ""
        w(f"| {names_in[inp]} | {cw} | {c.split('=')[1]} | {names_th[th]} | {RULE_MODES[mode]}{mark} | {f3(x['macro_f1'])} | {f3(x['micro_f1'])} | {f3(x['macro_f1_support5'])} | {f3(x['rare_macro_f1'])} |")
    w("")
    w("규칙만 따로 쓴 희귀 분류 성능 (dev 교차검증):")
    w("")
    w("| 분류 | 공고 전체 정밀도 / 재현율 (예측·support) | 지원내용 구간 정밀도 / 재현율 (예측·support) |")
    w("|---|---|---|")
    ra, rb = cv["category"]["rules_alone|full"], cv["category"]["rules_alone|section"]
    for c in ra:
        w(f"| {c} {CATEGORY_NAMES[c]} | {f3(ra[c]['precision'])} / {f3(ra[c]['recall'])} ({ra[c]['predicted']}·{ra[c]['support']}) |"
          f" {f3(rb[c]['precision'])} / {f3(rb[c]['recall'])} ({rb[c]['predicted']}·{rb[c]['support']}) |")
    w("")
    w("class_weight='balanced'는 이전 모델부터 이미 쓰고 있었다. 위 표의 'none'은 비교용이다.")
    w("")

    # ---------------- chosen + test
    w("### 7-5. 고른 설정과 test 1회 평가")
    w("")
    inp, cw, c, th, mode = chosen["category"].split("|")
    w(f"- 문장 라벨: {chosen['sentence']} {SENTENCE_VARIANTS[chosen['sentence']]}")
    w(f"- 조건 유형: {chosen['type']} {TYPE_VARIANTS[chosen['type']]}")
    w(f"- 값 변환: {chosen['value']} {VALUE_VARIANTS[chosen['value']]}")
    w(f"- 분야: {names_in[inp]} · {cw} · C={c.split('=')[1]} · 임계값 {names_th[th]} · {RULE_MODES[mode]}")
    w(f"- 채택하지 않고 표시한 설정 (dev 판정 오충족률이 기준 {pct(chosen['base_false_eligible_rate'])}보다 높아짐): {', '.join(chosen['flagged']) or '없음'}")
    w("")
    if not payload.get("test"):
        w("(test 평가 전)")
        return "\n".join(L)
    T, B = payload["test"]["final"], payload["test"]["baseline"]
    tc = payload["test_counts"]
    w(f"300건 test: 문장 {tc['sentences']:,} · 조건 {tc['conditions']} · 본문 있는 원공고 {tc['documents']} · 세부사업 {tc['programs']}.")
    w("'기존 설정'은 같은 dev로 이전 보고서 (c) 설정을 다시 학습한 것이다(S0·T0·V0, 분야 공고 전체·C=16·임계값 0.3·규칙 없음).")
    w("")
    w("| 지표 | 기존 설정 | 최종 설정 | 차이 | 이전 보고서 (c) |")
    w("|---|---|---|---|---|")
    rows = [
        ("분야 Macro F1", B["category"]["macro_f1"], T["category"]["macro_f1"], PREV_C["category_macro"]),
        ("분야 Micro F1", B["category"]["micro_f1"], T["category"]["micro_f1"], PREV_C["category_micro"]),
        ("분야 Macro F1 (support 5건 이상, 참고)", B["category"]["macro_f1_support5"], T["category"]["macro_f1_support5"], None),
        ("문장 라벨 Macro F1", B["sentence"]["macro_f1"], T["sentence"]["macro_f1"], PREV_C["sentence_macro"]),
        ("문장 라벨 Micro F1", B["sentence"]["micro_f1"], T["sentence"]["micro_f1"], None),
        ("문장 라벨 Macro F1 (support 5건 이상, 참고)", B["sentence"]["macro_f1_support5"], T["sentence"]["macro_f1_support5"], None),
        ("조건 유형 Macro F1", B["type"]["macro_f1"], T["type"]["macro_f1"], PREV_C["type_macro"]),
        ("조건 유형 Micro F1", B["type"]["micro_f1"], T["type"]["micro_f1"], None),
        ("조건 유형 Macro F1 (support 5건 이상, 참고)", B["type"]["macro_f1_support5"], T["type"]["macro_f1_support5"], None),
    ]
    for name, b, t, prev in rows:
        w(f"| {name} | {f3(b)} | {f3(t)} | {d3(t, b)} | {f3(prev)} |")
    sb, sf = stages["baseline"]["a"], stages["final"]["a"]
    for basis, label in (("original", "수정 전 정답"), ("fixed", "수정 후 정답"), ("autofix", "자동 보정 정답")):
        if basis not in sb:
            continue
        w(f"| 판정 일치율 ({label}) | {pct(sb[basis]['agreement'])} | {pct(sf[basis]['agreement'])} | {dpt(sf[basis]['agreement'], sb[basis]['agreement'])} |"
          f" {pct(PREV_C['agreement']) if basis == 'original' else '-'} |")
        w(f"| 오충족률 ({label}) | {pct(sb[basis]['false_eligible_rate'])} ({sb[basis]['false_eligible']}/{sb[basis]['gold_ineligible']}) |"
          f" {pct(sf[basis]['false_eligible_rate'])} ({sf[basis]['false_eligible']}/{sf[basis]['gold_ineligible']}) |"
          f" {dpt(sf[basis]['false_eligible_rate'], sb[basis]['false_eligible_rate'])} | {pct(PREV_C['false_eligible_rate']) if basis == 'original' else '-'} |")
    w("")
    w("A2 (a)(b)(c)와의 차이 (수정 전 정답 기준, 일치율 / 오충족률. 수정 후 기준은 7-2 표):")
    w("")
    for s, label in (("a", "(a) 모델 전체"), ("b", "(b) 정답 문장"), ("c", "(c) 정답 문장·유형")):
        x, y = stages["baseline"][s]["original"], stages["final"][s]["original"]
        w(f"- {label}: 기존 {pct(x['agreement'])} / {pct(x['false_eligible_rate'])} → 최종 {pct(y['agreement'])} / {pct(y['false_eligible_rate'])}"
          f" ({dpt(y['agreement'], x['agreement'])} / {dpt(y['false_eligible_rate'], x['false_eligible_rate'])})")
    for b_ in ("old", "new"):
        x, y = stages["baseline"]["a_by_batch"][b_]["original"], stages["final"]["a_by_batch"][b_]["original"]
        w(f"- (a) {'기존' if b_ == 'old' else '추가'} 150건 test만: 기존 {pct(x['agreement'])} / {pct(x['false_eligible_rate'])} → 최종 {pct(y['agreement'])} / {pct(y['false_eligible_rate'])}")
    w("")
    nb, nf = stages["baseline"]["a_by_batch"]["new"]["original"], stages["final"]["a_by_batch"]["new"]["original"]
    cb, cf = stages["baseline"]["c"]["original"], stages["final"]["c"]["original"]
    w("**해석과 주의할 점**")
    w("")
    w(f"- 판정 일치율은 {dpt(sf['original']['agreement'], sb['original']['agreement'])} 올랐고, 전체 오충족률은 그대로다"
      f"({sf['original']['false_eligible']}/{sf['original']['gold_ineligible']}).")
    w(f"  - 하지만 추가 150건 test만 보면 오충족률이 {pct(nb['false_eligible_rate'])} → {pct(nf['false_eligible_rate'])}로 올랐다.")
    w("  - 기존 150건 쪽이 내려가 전체가 같아졌다.")
    w("  - dev 교차검증에서는 전체 오충족률이 내려가서 채택했지만, 추가 공고 쪽 오충족은 따로 봐야 한다.")
    w(f"- A2 (c)에서는 최종 설정의 오충족률이 {pct(cb['false_eligible_rate'])} → {pct(cf['false_eligible_rate'])}로 올랐다. 코드로 본 원인은 다음과 같다.")
    w("  - V2는 문장 속 지역·기업 유형·업종을 모두 뽑는다.")
    w("  - (c)는 정답 조건의 그룹을 그대로 쓰므로, 덧붙은 값이 정답 조건과 같은 그룹(OR)에 들어간다.")
    w("  - 예: 지역 조건 문장에 '중소기업'이 함께 있으면, 지역이 맞지 않아도 그룹이 충족된다.")
    w("  - (a)(b)에서는 덧붙은 값이 값마다 따로 그룹을 가져서 이 문제가 없다.")
    w("  - test를 한 번만 본다는 규칙에 따라, 그룹을 나눈 (c)를 다시 재지는 않았다 (미검증).")
    w("- 분야는 Macro F1이 올랐지만 Micro F1은 조금 내려갔다.")
    w("  - 희귀 분류(C04·C05·C10 등)를 새로 맞히기 시작했다.")
    w("  - 대신 C02·C12처럼 사례가 많은 분류의 F1이 내려갔다.")
    w("- 문장 라벨은 test에서 조금 내려갔다. S2는 dev에서 S0와 같은 점수였다.")
    w("")
    w("**분야별 점수 (최종 설정, 300건 test)**")
    w("")
    L += per_label_table(T["category"]["per_label"], CATEGORY_NAMES, predicted=True)
    w("")
    w("**문장 라벨별 점수 (최종 설정)**")
    w("")
    L += per_label_table(T["sentence"]["per_label"])
    w("")
    w("**조건 유형별 점수 (최종 설정)**")
    w("")
    L += per_label_table(T["type"]["per_label"])
    w("")
    w("**기존 설정 분야별 점수 (비교용)**")
    w("")
    L += per_label_table(B["category"]["per_label"], CATEGORY_NAMES, predicted=True)
    w("")
    w("### 7-6. 저장한 후보 모델")
    w("")
    w("- 위치: `backend/ml/models/eligibility_v2_candidate/`")
    w("  - 파일: " + ", ".join(payload.get("candidate_files", [])))
    w("  - 300건 dev로 학습했고, 고른 설정·규칙 키워드·분류별 임계값을 담았다.")
    w("- 사이트 추출기(`ml/extract.py`)는 계속 eligibility_v1을 쓰고, 사이트 데이터도 바꾸지 않았다.")
    w("- 결과 JSON:")
    w("  - `docs/ml/goldset300_macro.json` (실험)")
    w("  - `docs/ml/goldset_audit.json` (정답 점검)")
    return "\n".join(L)
