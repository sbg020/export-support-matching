"""적합도 '제품·사업 내용 유사도' 비교용 라벨링 시트 (2026-12-03). 라벨은 팀이 채운다.

    cd backend && python ml/make_fit_labeling_sheet.py

- 기업 18곳: 정답세트 가상 기업 16곳(profiles.json) + TEST 계정 + USER(이퓨쳐) 계정
  (가상 기업 T01은 TEST 계정과 같은 회사를 본뜬 프로필이라 비고에 적는다)
- 공고: 게시 공고 중 판정에 반영되는 업종 조건(A04, field=industry 또는 판정식 atom=industry)이 없는 공고
- 50쌍: 기업마다 2~3쌍, 공고는 고정 시드로 무작위 (같은 기업 안에서 중복 없음)
- 결과: docs/ml/fit_similarity_labeling.xlsx
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parents[2]
NOTICES = ROOT / "frontend" / "src" / "data" / "published" / "notices.json"
PROFILES = ROOT / "backend" / "data" / "eligibility_goldset" / "profiles.json"
OUT = ROOT / "docs" / "ml" / "fit_similarity_labeling.xlsx"
N_PAIRS = 50
SEED = 20261203


def ts_field(path: Path, name: str) -> str:
    m = re.search(rf"{name}:\s*'([^']*)'", path.read_text(encoding="utf-8"))
    return m.group(1) if m else "-"


def mentions_industry(e) -> bool:
    if isinstance(e, dict):
        return e.get("atom") == "industry" or any(mentions_industry(v) for v in e.values())
    if isinstance(e, list):
        return any(mentions_industry(v) for v in e)
    return False


def has_industry_condition(n: dict) -> bool:
    return any(c["affectsVerdict"] and c["condType"] == "A04" and (c.get("field") == "industry" or mentions_industry(c["expr"]))
               for c in n.get("conditions") or [])


def companies() -> list[dict]:
    out = []
    for p in json.loads(PROFILES.read_text(encoding="utf-8")):
        out.append({"id": p["profile_id"], "name": p["name"], "industry": "·".join(p.get("industry") or []) or "-",
                    "product": p.get("product") or "-",
                    "note": "TEST 계정과 같은 회사를 본뜬 가상 프로필" if p["profile_id"] == "T01" else "정답세트 가상 기업"})
    data = ROOT / "frontend" / "src" / "data"
    for cid, file, note in (("TEST", "testAccountProfile.ts", "테스트 계정 TEST"), ("USER", "efutureAccountProfile.ts", "시연 계정 USER(이퓨쳐)")):
        path = data / file
        out.append({"id": cid, "name": ts_field(path, "companyName"), "industry": ts_field(path, "industryName"),
                    "product": ts_field(path, "productName"), "note": note})
    return out


def clip(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return (text[:limit] + "…") if len(text) > limit else text


def summary(n: dict) -> str:
    """지원 대상 = 쉬운 설명이 있으면 그것, 없으면 필수 조건의 원문 근거(중복 제거). 지원 내용 = 분야 근거 원문."""
    target = n.get("targetDescription") or n.get("summaryEasy")
    if not target:
        seen = []
        for c in n.get("conditions") or []:
            ev = clip(c.get("evidence") or "", 120)
            if c.get("kind") == "필수" and ev and ev not in seen:
                seen.append(ev)
        target = " / ".join(seen[:3])
    support = ((n.get("categorySource") or {}).get("quote")) or n.get("supportTypesNote") or ""
    parts = [f"[대상] {clip(target, 240)}" if target else "", f"[지원 내용] {clip(support, 160)}" if support else ""]
    return "\n".join(p for p in parts if p) or "-"


def main() -> None:
    notices = [n for n in json.loads(NOTICES.read_text(encoding="utf-8"))["notices"] if not has_industry_condition(n)]
    comps = companies()
    rng = random.Random(SEED)
    per = [N_PAIRS // len(comps) + (1 if i < N_PAIRS % len(comps) else 0) for i in range(len(comps))]
    rows = []
    for comp, k in zip(comps, per):
        for n in rng.sample(notices, k):
            title = n["title"] + (f" — {n['subProgramName']}" if n.get("subProgramName") else "")
            rows.append([f"S{len(rows) + 1:02d}", comp["id"], f"{comp['industry']} / {comp['product']}", n["id"], title, summary(n),
                         None, None, None, comp["note"]])
    wb = Workbook()
    ws = wb.active
    ws.title = "라벨링"
    head = ["쌍 ID", "기업 ID", "기업 업종·제품", "공고 ID", "공고 제목", "지원 대상 요약", "라벨1", "라벨2", "합의", "비고"]
    ws.append(head)
    for r in rows:
        ws.append(r)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="FFE9A8")
    for col, width in zip("ABCDEFGHIJ", (7, 8, 40, 9, 50, 70, 8, 8, 8, 28)):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    guide = wb.create_sheet("안내")
    for line in [
        ["적합도 '제품·사업 내용 유사도' 비교용 라벨링 시트 (2026-12-03)"],
        [""],
        ["목적", "업종 조건이 없는 공고에서 기업의 업종·제품과 공고 내용이 얼마나 관련 있는지 사람이 매긴 값을 모아, 글자 유사도와 임베딩 유사도를 비교한다."],
        ["라벨 값", "2 = 이 기업의 제품·사업과 직접 관련 있음 / 1 = 일부 관련 있음 / 0 = 관련 없음"],
        ["라벨1·라벨2", "두 사람이 서로 보지 않고 따로 매긴다."],
        ["합의", "두 값이 다르면 함께 원문을 보고 정한 값. 같으면 그 값을 옮긴다."],
        ["기업", "정답세트 가상 기업 16곳 + TEST 계정 + USER(이퓨쳐) 계정. 가상 기업 T01은 TEST 계정과 같은 회사를 본뜬 프로필이다."],
        ["공고", f"게시 공고 중 판정에 반영되는 업종 조건(A04)이 없는 공고 {len(notices)}건에서 기업마다 2~3건을 고정 시드({SEED})로 뽑았다."],
        ["주의", "신청 자격 판정과는 관계없다. 공고가 기업에 신청 가능한지가 아니라 내용이 관련 있는지만 매긴다."],
    ]:
        guide.append(line)
    guide.column_dimensions["A"].width = 14
    guide.column_dimensions["B"].width = 110
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print(f"{OUT.relative_to(ROOT)}: 기업 {len(comps)}곳 · 업종 조건 없는 공고 {len(notices)}건 · {len(rows)}쌍")


if __name__ == "__main__":
    main()
