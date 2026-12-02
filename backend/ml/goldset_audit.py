"""정답 일관성 점검과 자동 보정 판정 (2026-12-02). 모델 예측은 보지 않고 정답 파일만 쓴다.

    cd backend && python ml/goldset_audit.py

1) 자격조건(삭제 제외·추가 포함 = conditions.csv)으로 판정을 다시 계산해 판정정답(verdicts.csv)과 다른 행을 찾는다.
   검수대기 조건까지 뺀 계산(검수 완료 조건만)도 함께 센다. 조건의 검수상태는 원본 엑셀 '자격조건' 시트에서 읽는다.
2) 기존 150건 검수자가 바꾼 판정(기대 판정 → 검수 판정)의 패턴을 원인 조건 유형·내용 주제·검수 메모로 정리한다.
3) 검수 메모의 규칙을 그대로 옮긴 자동 보정(AF1)을 모든 행(기존·추가, dev·test)에 같은 규칙으로 적용한다.
   - 지역 주제 확인 조건(예: '수출신고필증상 … 경북 소재', '수행 가능 지역(구미·경산…)'): 기업 본사·사업장이 그 지역이면 충족,
     아니면 그대로 '확인 필요' ("기업 정보에 입력한 지역과 일치하면 신청 가능").
   - 수출 증빙 주제 확인 조건(수출신고필증·물류비 발생·수출실적 증빙·EMS): 입력 수출액이 0보다 크면 충족, 아니면 그대로
     ("기업 정보 입력 중 수출 금액이 있을 경우 신청 가능").
   - 제품 주제 확인 조건(C05 필수: '판매 가능 제품'·원산지 / C05 제외: 수입·유통 제품): 제조 기업이면 충족(제외 조건이면
     해당 없음), 아니면 그대로 ("주력 제품을 바탕으로 확인 가능"). 특정 업종 품목(수소·전력기자재 등) 조건은 건드리지 않는다.
   - 지역·수출 증빙 규칙은 필수 조건에만 쓴다. '이외 지역', 특정 국가 수출실적, 지원·선정 실적 조건은 건드리지 않는다.
   정답 파일의 기존 값은 바꾸지 않는다. 결과는 새 파일 data/eligibility_goldset/verdicts_autofix.csv
   (원래 열 + recomputed_verdict / autofix_verdict / autofix_changed / autofix_conds)에 쓴다.
4) 요약은 docs/ml/goldset_audit.json 에 쓴다 (보고서는 ml/experiment_macro.py가 함께 쓴다).
5) 사용자 승인 수정 R1(2026-12-02, '확인 필요'로 되돌림)의 수정표 data/eligibility_goldset/verdict_corrections.csv를 만든다.
   적용은 manage.py apply_verdict_corrections (또는 import_eligibility_goldset)가 한다. 점검 자체는 항상 수정 전 판정으로 한다.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from openpyxl import load_workbook  # noqa: E402

from ml.value_dict import regions_in  # noqa: E402

GOLD = BACKEND / "data" / "eligibility_goldset"
ROOT = BACKEND.parent
WORKBOOKS = [ROOT / "EC_신청자격_정답세트_150건_최종.xlsx", ROOT / "EC_신청자격_정답세트_추가150건.xlsx"]
OUT_CSV = GOLD / "verdicts_autofix.csv"
CORRECTIONS_CSV = GOLD / "verdict_corrections.csv"
OUT_JSON = ROOT / "docs" / "ml" / "goldset_audit.json"
REGION_WORDS = re.compile(r"소재|지역|관내|도내|생산|제조|표기|소속")
REGION_NOT = re.compile(r"이외|외\s*지역|타\s*지역")
EXPORT_WORDS = re.compile(r"수출신고필증|물류비[^,.]{0,12}(발생|지출|부담)|EMS|수출\s*실적\s*증빙|수출\s*증빙")
EXPORT_NOT = re.compile(r"지원\s*실적|지원받은|선정|수혜")
PRODUCT_REQUIRED = re.compile(r"판매\s*가능|원산지")
PRODUCT_EXCLUDED = re.compile(r"수입|유통")


def batch_of(parent_id: str) -> str:
    return "기존" if int(parent_id[1:4]) <= 150 else "추가"


def load_reference():
    spec = importlib.util.spec_from_file_location("reference_eval", GOLD / "reference_eval.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def review_status() -> dict[str, str]:
    out = {}
    for path in WORKBOOKS:
        rows = list(load_workbook(path, read_only=True, data_only=True)["자격조건"].iter_rows(values_only=True))
        keys = list(rows[1])
        i_id, i_status = keys.index("cond_id"), keys.index("review_status")
        for r in rows[2:]:
            if r[i_id]:
                out[str(r[i_id])] = str(r[i_status] or "")
    return out


def theme_of(cond: dict) -> str | None:
    """최상위가 check인 조건의 주제. 판정식이 이미 프로필 값을 쓰면 None."""
    expr = json.loads(cond["expr"])
    if set(expr) != {"check"}:
        return None
    text = f"{expr['check']} {cond['evidence']}"
    if cond["kind"] == "제외":  # 검수 메모의 규칙은 필수 조건에 대한 것. 제외 조건은 '유통·수입 제품 제외'만 (제조 기업이면 해당 없음)
        return "제품" if cond["cond_type"] == "C05" and PRODUCT_EXCLUDED.search(text) else None
    if regions_in(expr["check"]) and REGION_WORDS.search(text) and not REGION_NOT.search(text):
        return "지역"
    if cond["cond_type"] in ("C04", "A06") and EXPORT_WORDS.search(text) and not EXPORT_NOT.search(text):
        return "수출 증빙"
    if cond["cond_type"] == "C05" and PRODUCT_REQUIRED.search(text):
        return "제품"
    return None


def autofix_expr(cond: dict, theme: str) -> dict:
    expr = json.loads(cond["expr"])
    if theme == "지역":
        regions = regions_in(expr["check"])
        return {"any": [{"atom": "site_region", "op": "in", "value": regions}, expr]}
    if theme == "수출 증빙":
        return {"any": [{"atom": "export_usd", "op": ">", "value": 0}, expr]}
    if theme == "제품":
        if cond["kind"] == "제외":
            return {"distributor": 1}
        return {"not": {"distributor": 1}}
    return expr


def cond_ids(text: str) -> list[str]:
    return [x.strip() for x in (text or "").replace(";", ",").split(",") if x.strip()]


def main() -> None:
    reference = load_reference()
    conditions = list(csv.DictReader((GOLD / "conditions.csv").open(encoding="utf-8-sig")))
    verdicts = list(csv.DictReader((GOLD / "verdicts.csv").open(encoding="utf-8-sig")))
    out_keys = list(verdicts[0].keys())
    for v in verdicts:  # 점검은 사용자 승인 수정 전 판정으로 한다 (수정 후 값은 CSV에 그대로 다시 쓴다)
        v["final_verdict_fixed"] = v["final_verdict"]
        v["final_verdict"] = v.get("final_verdict_before_fix") or v["final_verdict"]
    profiles = {p["profile_id"]: p for p in json.load((GOLD / "profiles.json").open(encoding="utf-8"))}
    status = review_status()
    by_id = {c["cond_id"]: c for c in conditions}
    by_parent: dict[str, list[dict]] = defaultdict(list)
    for c in conditions:
        by_parent[c["parent_id"]].append(c)
    themes = {c["cond_id"]: theme_of(c) for c in conditions}
    fixed_by_parent = {
        parent: [{**c, "expr": json.dumps(autofix_expr(c, themes[c["cond_id"]]), ensure_ascii=False)} if themes[c["cond_id"]] else c
                 for c in conds]
        for parent, conds in by_parent.items()
    }
    status_counts = Counter((batch_of(c["parent_id"]), status.get(c["cond_id"], "-")) for c in conditions)

    rows_out, recompute_diff, reviewed_diff = [], [], []
    for v in verdicts:
        p = profiles[v["profile_id"]]
        conds = by_parent[v["parent_id"]]
        recomputed, fails, unknown = reference.judge(conds, p, v["program_id"], v["parent_id"])
        reviewed_only = [c for c in conds if status.get(c["cond_id"]) != "검수대기"]
        rv, _, _ = reference.judge(reviewed_only, p, v["program_id"], v["parent_id"])
        af, af_fails, af_unknown = reference.judge(fixed_by_parent.get(v["parent_id"], []), p, v["program_id"], v["parent_id"])
        used = sorted({cid for cid in unknown if themes.get(cid)} - set(af_unknown))
        row = {**v, "batch": batch_of(v["parent_id"]), "recomputed_verdict": recomputed, "recomputed_fail": ", ".join(fails),
               "recomputed_unknown": ", ".join(unknown), "reviewed_only_verdict": rv, "autofix_verdict": af,
               "autofix_changed": "Y" if af != recomputed else "N",
               "autofix_conds": "; ".join(f"{cid}:{themes[cid]}" for cid in used) if af != recomputed else ""}
        rows_out.append(row)
        if recomputed != v["final_verdict"]:
            recompute_diff.append(row)
        if rv != v["final_verdict"]:
            reviewed_diff.append(row)

    # ---- 검수자가 바꾼 행의 패턴
    changed = [r for r in rows_out if r["final_verdict"] != r["verdict"]]

    def cause_types(r):
        return "+".join(sorted({by_id[c]["cond_type"] for c in cond_ids(r["recomputed_unknown"]) + cond_ids(r["recomputed_fail"]) if c in by_id}))

    def cause_themes(r):
        ts = [themes.get(c) or "기타" for c in cond_ids(r["recomputed_unknown"])]
        return "+".join(sorted(set(ts))) or "-"

    def region_match(r):
        p = profiles[r["profile_id"]]
        regions = sorted({x for c in cond_ids(r["recomputed_unknown"]) if themes.get(c) == "지역"
                          for x in regions_in(json.loads(by_id[c]["expr"])["check"])})
        if not regions:
            return "-"
        hit = any(reference.region_match(loc, x) for loc in p["sites"] + [p["hq"]] for x in regions)
        return "일치" if hit else "불일치"

    pattern_rows = Counter()
    for r in changed:
        pattern_rows[(r["verdict"], r["final_verdict"], cause_types(r), cause_themes(r), region_match(r), r["review_note"][:60])] += 1
    af_vs_review = Counter((r["final_verdict"], r["autofix_verdict"]) for r in changed)
    disagree_rows = [r for r in changed if r["autofix_verdict"] != r["final_verdict"]]

    # 같은 패턴(자동 보정이 판정을 바꾸는 행)인데 검수에서 바뀌지 않은 행
    unchanged_match = [r for r in rows_out if r["autofix_changed"] == "Y" and r["final_verdict"] == r["verdict"]]
    # 구조 패턴: 기대 '확인 필요', 불가 사유 없음, 확인 필요 사유가 모두 지역·수출 증빙·제품 주제 조건 (프로필 일치 여부 무관)
    structural = [r for r in rows_out if r["verdict"] == "확인 필요" and not r["recomputed_fail"]
                  and cond_ids(r["recomputed_unknown"]) and all(themes.get(c) for c in cond_ids(r["recomputed_unknown"]))]

    def by_batch_split(rows):
        return {f"{b}·{s}": sum(1 for r in rows if r["batch"] == b and r["split"] == s)
                for b in ("기존", "추가") for s in ("dev", "test")}

    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        keys = out_keys + ["batch", "recomputed_verdict", "recomputed_fail", "recomputed_unknown",
                                          "reviewed_only_verdict", "autofix_verdict", "autofix_changed", "autofix_conds"]
        w = csv.DictWriter(f, fieldnames=keys, lineterminator="\n")
        w.writeheader()
        for r in rows_out:
            w.writerow({k: r.get(k, "") for k in keys} | {"final_verdict": r["final_verdict_fixed"]})

    # ---- 사용자 승인 수정 R1 (2026-12-02): 지역 주제 확인 조건 때문에 '확인 필요'였는데 검수에서 '신청 가능'으로 바뀐 행 중
    #      기업 본사·사업장이 그 지역과 맞지 않는 행 → '확인 필요'로 되돌린다. 기존·추가, dev·test에 같은 규칙.
    corrections = [r for r in changed if r["final_verdict"] == "신청 가능" and r["verdict"] == "확인 필요"
                   and "지역" in cause_themes(r) and region_match(r) == "불일치"]
    with CORRECTIONS_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["profile_id", "program_id", "parent_id", "split", "before", "after", "rule", "reason", "decided"])
        for r in corrections:
            regions = sorted({x for c in cond_ids(r["recomputed_unknown"]) if themes.get(c) == "지역"
                              for x in regions_in(json.loads(by_id[c]["expr"])["check"])})
            w.writerow([r["profile_id"], r["program_id"], r["parent_id"], r["split"], "신청 가능", "확인 필요", "R1-지역불일치",
                        f"지역 조건({', '.join(regions)})과 기업 소재지({profiles[r['profile_id']]['hq']}) 불일치 — 검수 메모 '입력한 지역과 일치하면 신청 가능'에 맞춤",
                        "2026-12-02 사용자 결정"])

    def listing(rows):
        out = []
        for r in rows:
            out.append({"program": r["program_id"], "profile": r["profile_id"], "hq": profiles[r["profile_id"]]["hq"],
                        "split": r["split"], "batch": r["batch"], "expected": r["verdict"], "final": r["final_verdict"],
                        "recomputed": r["recomputed_verdict"], "autofix": r["autofix_verdict"],
                        "cause": [f"{c}({by_id[c]['cond_type']}·{themes.get(c) or '기타'})" for c in cond_ids(r["recomputed_unknown"]) + cond_ids(r["recomputed_fail"]) if c in by_id],
                        "note": r["review_note"]})
        return out

    theme_conditions = Counter((batch_of(c["parent_id"]), themes[c["cond_id"]]) for c in conditions if themes[c["cond_id"]])
    summary = {
        "rows": len(rows_out),
        "corrections_r1": {"n": len(corrections), "by_batch_split": by_batch_split(corrections),
                           "by_program": Counter(r["program_id"] for r in corrections)},
        "condition_status": {f"{b}·{s}": n for (b, s), n in sorted(status_counts.items())},
        "recompute_vs_final": {"n": len(recompute_diff), "by_batch_split": by_batch_split(recompute_diff),
                               "transition": Counter(f"{r['recomputed_verdict']} → {r['final_verdict']}" for r in recompute_diff),
                               "rows": listing(recompute_diff)},
        "recompute_vs_expected": sum(1 for r in rows_out if r["recomputed_verdict"] != r["verdict"]),
        "reviewed_only_vs_final": {"n": len(reviewed_diff), "by_batch_split": by_batch_split(reviewed_diff),
                                   "transition": Counter(f"{r['reviewed_only_verdict']} → {r['final_verdict']}" for r in reviewed_diff)},
        "review_changes": {
            "n": len(changed), "by_batch_split": by_batch_split(changed),
            "by_program": Counter(r["program_id"] for r in changed),
            "patterns": [{"expected": k[0], "final": k[1], "cause_types": k[2], "cause_themes": k[3], "region": k[4],
                          "note": k[5], "n": n} for k, n in pattern_rows.most_common()],
            "autofix_vs_review": {f"{a} / {b}": n for (a, b), n in af_vs_review.most_common()},
            "autofix_disagree": listing(disagree_rows),
        },
        "theme_conditions": {f"{b}·{t}": n for (b, t), n in sorted(theme_conditions.items())},
        "unchanged_same_pattern": {"n": len(unchanged_match), "by_batch_split": by_batch_split(unchanged_match),
                                   "transition": Counter(f"{r['verdict']} → {r['autofix_verdict']}" for r in unchanged_match),
                                   "by_program_new": Counter(r["program_id"] for r in unchanged_match if r["batch"] == "추가"),
                                   "rows_new": listing([r for r in unchanged_match if r["batch"] == "추가"])},
        "structural_pattern": {"n": len(structural), "by_batch_split": by_batch_split(structural),
                               "changed_by_review": sum(1 for r in structural if r["final_verdict"] != r["verdict"])},
        "autofix_vs_final": {"n_diff": sum(1 for r in rows_out if r["autofix_verdict"] != r["final_verdict"]),
                             "by_batch_split": by_batch_split([r for r in rows_out if r["autofix_verdict"] != r["final_verdict"]]),
                             "transition": Counter(f"{r['final_verdict']} → {r['autofix_verdict']}" for r in rows_out
                                                   if r["autofix_verdict"] != r["final_verdict"])},
        "distribution": {
            basis: {f"{b}·{s}": dict(Counter(r[col] for r in rows_out if r["batch"] == b and r["split"] == s))
                    for b in ("기존", "추가") for s in ("dev", "test")}
            for basis, col in (("final", "final_verdict"), ("autofix", "autofix_verdict"))
        },
    }
    OUT_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("recompute_vs_final",)}, ensure_ascii=False, indent=1)[:9000])
    print("diff rows:", summary["recompute_vs_final"]["n"], summary["recompute_vs_final"]["by_batch_split"])


if __name__ == "__main__":
    main()
