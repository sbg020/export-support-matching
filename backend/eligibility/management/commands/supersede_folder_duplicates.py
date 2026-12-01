"""python manage.py supersede_folder_duplicates [--dry-run]

정답세트 공고와 같은 공고문(파일 이름이 같은 파일)으로 들어온 폴더 자동 추출 공고(N번호)를 '게시 중지'로 바꾼다 (2026-12-01).
- 정답세트(검수 완료)가 같은 공고문의 자동 추출본을 대체한다. 사이트 스냅샷에는 정답세트 공고만 남는다.
  예: 추가 150건 정답세트 P151~P300은 이미 N번호(게시 147 · 텍스트 추출 불가 3)로 들어와 있던 공고문이다.
- 바꾼 공고의 summary에 supersededBy(정답세트 세부사업 ID 목록)와 이유를 남긴다. 조건 행과 적재 기록은 지우지 않는다.
- 여러 번 실행해도 같다. import_eligibility_goldset · ingest_notice_folder 뒤, export_public_snapshot 전에 실행한다.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from eligibility.management.commands.ingest_notice_folder import norm_name
from eligibility.models import Notice

REASON = "정답세트 공고로 대체 (같은 공고문)"


class Command(BaseCommand):
    help = "정답세트와 같은 공고문의 폴더 자동 추출 공고를 게시 중지로 바꾼다"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="바뀔 공고만 보여 주고 저장하지 않는다")

    def handle(self, *args, dry_run: bool, **opts):
        gold: dict[str, list[str]] = {}
        for n in Notice.objects.filter(source="answer-set").order_by("program_id"):
            if n.file_name:
                gold.setdefault(norm_name(n.file_name), []).append(n.program_id)
        changed = []
        with transaction.atomic():
            for n in Notice.objects.filter(source="folder").order_by("program_id"):
                replacement = gold.get(norm_name(n.file_name or ""))
                if not replacement:
                    continue
                summary = dict(n.summary or {})
                if n.status == Notice.Status.SUSPENDED and summary.get("supersededBy") == replacement:
                    continue
                changed.append((n.program_id, n.status, replacement))
                summary.update({"supersededBy": replacement, "reason": REASON, "statusBeforeSupersede": n.status})
                n.summary = summary
                n.status = Notice.Status.SUSPENDED
                if not dry_run:
                    n.save(update_fields=["summary", "status"])
            if dry_run:
                transaction.set_rollback(True)
        prefix = "(미리 보기) " if dry_run else ""
        before = {}
        for _, status, _ in changed:
            before[status] = before.get(status, 0) + 1
        self.stdout.write(f"{prefix}게시 중지로 바꾼 자동 추출 공고 {len(changed)}건 (이전 상태 {before or '-'})")
        for program_id, status, replacement in changed[:10]:
            self.stdout.write(f"  {program_id} ({status}) → {', '.join(replacement)}")
        if len(changed) > 10:
            self.stdout.write(f"  … 외 {len(changed) - 10}건")
