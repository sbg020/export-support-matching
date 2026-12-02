"""python manage.py import_eligibility_goldset [--xlsx <신청자격 엑셀> ...] [--classification <지원분류 엑셀> ...]

완성된 정답세트를 DB에 적재한다 (REVISION_05 §2.2). 여러 번 실행해도 중복이 생기지 않는다(upsert).
- 엑셀은 (신청자격, 지원분류) 한 쌍씩 읽는다. 기본값은 프로젝트 루트의 두 쌍이다 (2026-12-01, 300건).
    1) 기존 150건: EC_신청자격_정답세트_150건*.xlsx + EC_지원분류_정답세트_150건*.xlsx (P001~P150)
    2) 추가 150건: EC_신청자격_정답세트_추가150건*.xlsx + EC_지원분류_정답세트_추가150건*.xlsx (P151~P300)
  두 쌍의 공고·조건·문장 ID가 겹치거나, 기업 프로필·조건 유형이 서로 다르면 멈춘다.
- 정답세트 공고(세부사업 포함)의 상태는 게시(검수 완료), 출처는 정답세트. split은 엑셀에 적힌 값을 그대로 쓴다
  (지원분류 inventory_150의 'test 후보' → test, 'dev-초안'·'dev-초안(파일럿)' → dev).
- 이미 있는 공고를 다시 적재해도 검수·게시 시각은 처음 값을 유지한다.
- 같은 내용을 backend/data/eligibility_goldset/ 에 CSV·JSON으로 다시 내보낸다 (학습·테스트 재현용). 쌍의 순서대로 이어 쓰므로
  기존 150건 행은 앞부분에 그대로 남는다. 판정정답은 verdicts.csv (최종 판정 = 검수 판정, 없으면 기대 판정.
  verdict_corrections.csv에 있는 사용자 승인 수정을 적용하고, 고치기 전 값은 final_verdict_before_fix 열에 남긴다).
- 다시 적재하면 공고 제목·원문 링크가 엑셀 값으로 돌아가므로 apply_notice_source_links를 이어서 실행한다.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from openpyxl import load_workbook
from django.db import transaction
from django.utils import timezone

from eligibility.engine import default_importance
from eligibility.goldset import (
    REPO_ROOT,
    apply_verdict_corrections,
    clean,
    convert_classification_workbook,
    normalize_split,
    read_eligibility_workbook,
    sha256_of,
    sheet_records,
)
from eligibility.models import Condition, ConditionType, Notice
from eligibility.site_date import SITE_TODAY

OUT_DIR = Path(__file__).resolve().parents[3] / "data" / "eligibility_goldset"
SOURCE_LABEL = "정답세트(2026-11)"
CONDITION_COLUMNS = [
    "cond_id", "parent_id", "program_id", "scope", "kind", "group", "cond_type", "cond_type_name", "cond_types",
    "check_mode", "affects_verdict", "field", "op", "value_raw", "value_norm", "unit", "basis", "expr", "expr_text",
    "certainty", "evidence", "page", "source", "note", "split", "importance",
]
VERDICT_COLUMNS = [
    "profile_id", "profile_name", "program_id", "parent_id", "split", "verdict", "review_verdict", "final_verdict",
    "fail_conds", "unknown_conds", "review_note", "final_verdict_before_fix", "fix_rule",
]
DEFAULT_PAIRS = [
    ("EC_신청자격_정답세트_150건*.xlsx", "EC_지원분류_정답세트_150건*.xlsx"),
    ("EC_신청자격_정답세트_추가150건*.xlsx", "EC_지원분류_정답세트_추가150건*.xlsx"),
]


def latest_default(pattern: str) -> Path | None:
    files = sorted(REPO_ROOT.glob(pattern), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def default_pairs() -> list[tuple[Path, Path]]:
    pairs = []
    for elig_pattern, cls_pattern in DEFAULT_PAIRS:
        elig, cls = latest_default(elig_pattern), latest_default(cls_pattern)
        if elig and cls:
            pairs.append((elig, cls))
    return pairs


def read_pair(xlsx: Path, cls_xlsx: Path, source_urls: Path, as_of: str) -> dict:
    elig = read_eligibility_workbook(xlsx)
    converted = convert_classification_workbook(cls_xlsx, source_urls, as_of)
    programs = {p["id"]: p for p in converted["dataset"]["programs"]}
    parents = {p["parentId"] for p in programs.values()}
    # 삭제(중복)된 공고는 내보내지 않는다
    elig["summaries"] = [s for s in elig["summaries"] if str(s.get("program_id") or "").strip() in programs]
    elig["conditions"] = [c for c in elig["conditions"] if c["program_id"] in programs or c["parent_id"] in programs
                          or c["program_id"] in parents]
    elig["verdicts"] = [v for v in elig["verdicts"] if v["program_id"] in programs]
    inventory = sheet_records(load_workbook(cls_xlsx, read_only=True, data_only=True), "inventory_150")
    inventory_split = {clean(r.get("pid")): normalize_split(r.get("split")) for r in inventory if clean(r.get("pid"))}
    return {"xlsx": xlsx, "cls_xlsx": cls_xlsx, "elig": elig, "converted": converted, "programs": programs,
            "inventory_split": inventory_split}


def comparable_types(types: list[dict]) -> list[tuple]:
    keys = ("code", "group", "name", "mode", "field", "desc", "affects")
    return [tuple(t.get(k) for k in keys) for t in types if t.get("code")]


class Command(BaseCommand):
    help = "완성된 신청 자격 정답세트(엑셀 쌍)를 DB와 backend/data/eligibility_goldset/에 적재한다"

    def add_arguments(self, parser):
        parser.add_argument("--xlsx", type=Path, nargs="+", default=None,
                            help="신청자격 정답세트 엑셀 (여러 개면 --classification과 같은 순서로 짝을 짓는다)")
        parser.add_argument("--classification", type=Path, nargs="+", default=None,
                            help="지원분류 정답세트 엑셀 (--xlsx와 같은 개수·순서)")
        parser.add_argument("--source-urls", type=Path, default=REPO_ROOT / "수출 지원사업 공고문" / "정답세트" / "source_urls.csv")
        parser.add_argument("--as-of", default=SITE_TODAY, help="데이터 기준일 (사이트 기준 날짜 고정값, 시스템 날짜를 쓰지 않는다)")

    def handle(self, *args, **opts):
        if opts["xlsx"] or opts["classification"]:
            xlsx_list, cls_list = opts["xlsx"] or [], opts["classification"] or []
            if len(xlsx_list) != len(cls_list):
                raise CommandError("--xlsx와 --classification은 같은 개수로 짝을 지어 주세요.")
            pairs = list(zip(xlsx_list, cls_list))
        else:
            pairs = default_pairs()
        if not pairs:
            raise CommandError("정답세트 엑셀(신청자격·지원분류 쌍)을 찾을 수 없습니다.")
        for xlsx, cls_xlsx in pairs:
            if not xlsx.exists() or not cls_xlsx.exists():
                raise CommandError(f"엑셀을 찾을 수 없습니다: {xlsx} / {cls_xlsx}")

        parts = [read_pair(x, c, opts["source_urls"], opts["as_of"]) for x, c in pairs]
        self._check_consistency(parts)

        types = parts[0]["elig"]["types"]
        with transaction.atomic():
            for t in types:
                code = str(t.get("code") or "").strip()
                if not code:
                    continue
                ConditionType.objects.update_or_create(code=code, defaults={
                    "group": t.get("group") or "", "name": t.get("name") or "", "mode": t.get("mode") or "",
                    "field": t.get("field") or "", "description": t.get("desc") or "", "affects": t.get("affects") or "",
                    "default_importance": default_importance(code),
                })
            now = timezone.now()
            missing = 0
            for part in parts:
                summaries = {str(s["program_id"]).strip(): s for s in part["elig"]["summaries"] if s.get("program_id")}
                for program_id, program in part["programs"].items():
                    summary = summaries.get(program_id, {})
                    values = {
                        "parent_id": program["parentId"],
                        "title": program.get("title") or "",
                        "sub_program": program.get("subProgramName") or "",
                        "source": "answer-set",
                        "source_label": SOURCE_LABEL,
                        "split": str(summary.get("split") or part["inventory_split"].get(program["parentId"], "")),
                        "status": Notice.Status.PUBLISHED,
                        "auto_extracted": False,
                        "file_name": program.get("sourceFile") if isinstance(program.get("sourceFile"), str) else "",
                        "display": program,
                        "categories": program.get("supportCategories") or [],
                        "documents": program.get("requiredDocs") or [],
                        "bonuses": program.get("bonusItems") or [],
                        "summary": {k: (str(v) if v is not None else None) for k, v in summary.items()},
                        "reviewer": str(summary.get("reviewer") or ""),
                    }
                    # create_defaults를 주면 새로 만들 때 defaults를 쓰지 않으므로 둘 다 넣는다
                    Notice.objects.update_or_create(program_id=program_id, defaults=values,
                                                    create_defaults={**values, "reviewed_at": now, "published_at": now})
                notice_by_id = {n.program_id: n for n in Notice.objects.filter(program_id__in=part["programs"].keys())}
                for c in part["elig"]["conditions"]:
                    notice = notice_by_id.get(c["program_id"]) or notice_by_id.get(c["parent_id"])
                    if notice is None:
                        missing += 1
                    Condition.objects.update_or_create(cond_id=c["cond_id"], defaults={
                        "notice": notice,
                        **{k: c[k] for k in ["program_id", "parent_id", "scope", "kind", "group", "cond_type", "cond_types",
                                             "check_mode", "affects_verdict", "field", "op", "value_raw", "value_norm", "unit",
                                             "basis", "expr", "expr_text", "certainty", "evidence", "page", "source", "note",
                                             "review_status", "reviewer"]},
                        "importance": default_importance(c["cond_type"]),
                        "confidence": None,
                    })

        self._export(parts)
        programs = [p for part in parts for p in part["programs"].values()]
        conditions = sum(len(part["elig"]["conditions"]) for part in parts)
        warnings = sum(len(part["converted"]["warnings"]) for part in parts)
        self.stdout.write(
            f"정답세트 적재 ({len(parts)}쌍): 공고(세부사업) {len(programs)} · 원공고 {len({p['parentId'] for p in programs})} · "
            f"조건 {conditions} · 조건 유형 {len(types)} · 프로필 {len(parts[0]['elig']['profiles'])} · "
            f"판정정답 {sum(len(part['elig']['verdicts']) for part in parts)} · "
            f"원공고 공통 조건(세부사업 모두에 적용) {missing} · 변환 경고 {warnings}"
        )

    def _check_consistency(self, parts: list[dict]) -> None:
        first = parts[0]["elig"]
        for part in parts[1:]:
            if part["elig"]["profiles"] != first["profiles"]:
                raise CommandError(f"{part['xlsx'].name}: 기업 프로필이 첫 엑셀과 다릅니다.")
            if comparable_types(part["elig"]["types"]) != comparable_types(first["types"]):
                raise CommandError(f"{part['xlsx'].name}: 조건 유형 표가 첫 엑셀과 다릅니다.")
        for label, ids_of in [
            ("공고", lambda p: list(p["programs"].keys())),
            ("조건", lambda p: [c["cond_id"] for c in p["elig"]["conditions"]]),
            ("문장", lambda p: [s["sent_id"] for s in p["elig"]["sentences"]]),
        ]:
            seen: set[str] = set()
            for part in parts:
                ids = ids_of(part)
                dup = seen.intersection(ids)
                if dup:
                    raise CommandError(f"{label} ID가 엑셀 쌍 사이에서 겹칩니다: {sorted(dup)[:5]}")
                seen.update(ids)
        for part in parts:
            # 신청자격 엑셀의 split과 지원분류 inventory_150의 split이 같은지 (원공고 단위)
            elig_split = {str(s.get("parent_id") or s["program_id"]).strip(): normalize_split(s.get("split"))
                          for s in part["elig"]["summaries"]}
            cls_split = part["inventory_split"]
            diff = sorted(k for k in elig_split if k in cls_split and cls_split[k] != elig_split[k])
            if diff:
                raise CommandError(f"{part['xlsx'].name}: 신청자격·지원분류 엑셀의 split이 다른 공고가 있습니다: {diff[:5]}")

    def _export(self, parts: list[dict]) -> None:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        first = parts[0]["elig"]
        with (OUT_DIR / "conditions.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CONDITION_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            for part in parts:
                for c in part["elig"]["conditions"]:
                    row = {**c, "expr": json.dumps(c["expr"], ensure_ascii=False), "importance": default_importance(c["cond_type"])}
                    row["page"] = "" if c["page"] is None else c["page"]
                    writer.writerow(row)
        summary_cols = ["program_id", "parent_id", "title", "sub_program", "region_scope", "split"]
        with (OUT_DIR / "programs_summary.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=summary_cols, extrasaction="ignore")
            writer.writeheader()
            for part in parts:
                for s in part["elig"]["summaries"]:
                    writer.writerow({k: ("" if s.get(k) is None else s.get(k)) for k in summary_cols})
        (OUT_DIR / "profiles.json").write_text(json.dumps(first["profiles"], ensure_ascii=False, indent=1), encoding="utf-8")
        with (OUT_DIR / "taxonomy.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["code", "group", "name", "mode", "field", "affects", "default_importance"])
            for t in first["types"]:
                if t.get("code"):
                    writer.writerow([t["code"], t.get("group"), t.get("name"), t.get("mode"), t.get("field"), t.get("affects"), default_importance(t["code"])])
        with (OUT_DIR / "sentences.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["sent_id", "parent_id", "page", "text", "label", "cond_types", "split"])
            writer.writeheader()
            for part in parts:
                writer.writerows(part["elig"]["sentences"])
        with (OUT_DIR / "verdicts.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=VERDICT_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            verdict_rows = [dict(v) for part in parts for v in part["elig"]["verdicts"]]
            apply_verdict_corrections(verdict_rows)
            writer.writerows(verdict_rows)
        sources = []
        for part in parts:
            programs = part["programs"]
            sources.append({
                "eligibility_xlsx": {"file": part["xlsx"].name, "sha256": sha256_of(part["xlsx"])},
                "classification_xlsx": {"file": part["cls_xlsx"].name, "sha256": sha256_of(part["cls_xlsx"])},
                "counts": {
                    "programs": len(programs),
                    "parents": len({p["parentId"] for p in programs.values()}),
                    "conditions": len(part["elig"]["conditions"]),
                    "sentences": len(part["elig"]["sentences"]),
                    "verdicts": len(part["elig"]["verdicts"]),
                },
            })
        meta = {
            "sources": sources,
            "counts": {
                "programs": sum(s["counts"]["programs"] for s in sources),
                "parents": sum(s["counts"]["parents"] for s in sources),
                "conditions": sum(s["counts"]["conditions"] for s in sources),
                "profiles": len(first["profiles"]),
                "sentences": sum(s["counts"]["sentences"] for s in sources),
                "verdicts": sum(s["counts"]["verdicts"] for s in sources),
            },
            "final_verdict_rule": "검수 판정(review_verdict)이 있으면 그 값, 없으면 기대 판정(verdict). 그 뒤 verdict_corrections.csv(사용자 승인 수정)를 적용하고 고치기 전 값은 final_verdict_before_fix",
        }
        (OUT_DIR / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
