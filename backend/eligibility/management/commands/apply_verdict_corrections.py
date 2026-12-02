"""python manage.py apply_verdict_corrections

backend/data/eligibility_goldset/verdict_corrections.csv(사용자가 승인한 판정 정답 수정)를 verdicts.csv에 적용한다 (2026-12-02).
엑셀을 다시 적재하지 않고 판정정답만 고칠 때 쓴다 (import_eligibility_goldset도 내보낼 때 같은 수정을 적용한다).
고치기 전 최종 판정은 final_verdict_before_fix 열에, 규칙 ID는 fix_rule 열에 남긴다. 여러 번 실행해도 같다.
DB와 사이트 데이터는 건드리지 않는다.
"""
from __future__ import annotations

import csv

from django.core.management.base import BaseCommand

from eligibility.goldset import apply_verdict_corrections
from eligibility.management.commands.import_eligibility_goldset import OUT_DIR, VERDICT_COLUMNS


class Command(BaseCommand):
    help = "판정 정답 수정표를 verdicts.csv에 적용한다"

    def handle(self, *args, **opts):
        path = OUT_DIR / "verdicts.csv"
        rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
        applied = apply_verdict_corrections(rows)
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=VERDICT_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        self.stdout.write(f"판정정답 {len(rows)}행 중 {applied}행에 수정표를 적용했다")
