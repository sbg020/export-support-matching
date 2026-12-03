"""python manage.py reextract_auto_notices [--yes]   (2026-12-03, docs/ml/embedding_comparison.md)

자동 추출 공고를 새 추출기(eligibility_v2)로 다시 추출한다.
- 대상: auto_extracted=True 이고, 조건 출처가 '수동 보정(원문 대조)'인 조건이 하나도 없는 공고.
  정답세트 공고(auto_extracted=False)와 수동 보정 공고(N003·N013·N145·N201·N202)는 건드리지 않는다.
  텍스트 추출 불가 공고는 원문 텍스트가 없어 다시 추출하지 않는다.
- 바꾸는 것: 자동추출 출처 조건(지우고 다시 만듦) · 분야(categories) · 제출 서류(documents) ·
  화면용 display의 supportCategories·requiredDocs·review 출처. 게시 상태·제목·접수 기간·원문 URL은 그대로 둔다.
- 실행 전 대상 건수를 보여 주고, --yes 가 없으면 확인을 묻는다.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from eligibility.models import Condition, IngestRecord, Notice
from ml.extract import AUTO_SOURCE_PREFIX, SOURCE, extract_notice

MANUAL_SOURCE = "수동 보정(원문 대조)"
PROTECTED = {"N003", "N013", "N145", "N201", "N202"}  # 수동 보정 공고 (사용자 지정)


def targets() -> tuple[list[Notice], dict]:
    manual = set(Condition.objects.filter(source=MANUAL_SOURCE).values_list("notice__program_id", flat=True))
    out, skipped = [], {"수동 보정": [], "텍스트 추출 불가": []}
    for n in Notice.objects.filter(auto_extracted=True).order_by("program_id"):
        if n.program_id in manual or n.program_id in PROTECTED:
            skipped["수동 보정"].append(n.program_id)
        elif n.status == Notice.Status.TEXT_FAILED:
            skipped["텍스트 추출 불가"].append(n.program_id)
        else:
            out.append(n)
    return out, skipped


class Command(BaseCommand):
    help = "자동 추출 공고(수동 보정 조건이 없는 것)를 eligibility_v2로 다시 추출한다"

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="확인 없이 실행")

    def handle(self, *args, yes: bool, **opts):
        todo, skipped = targets()
        by_status = {}
        for n in todo:
            by_status[n.status] = by_status.get(n.status, 0) + 1
        self.stdout.write(f"다시 추출 대상: {len(todo)}건 ({', '.join(f'{k} {v}' for k, v in sorted(by_status.items()))})")
        self.stdout.write(f"제외: 수동 보정 {len(skipped['수동 보정'])}건 ({', '.join(skipped['수동 보정'])}) · "
                          f"텍스트 추출 불가 {len(skipped['텍스트 추출 불가'])}건")
        if not todo:
            return
        if not yes and input("진행할까요? (yes 입력) ").strip().lower() != "yes":
            self.stdout.write("취소했습니다.")
            return
        pages_of = {r.program_id: r.pages for r in IngestRecord.objects.filter(program_id__in=[n.program_id for n in todo], status="ok")}
        done = no_text = conds = 0
        for n in todo:
            pages = pages_of.get(n.program_id)
            if not pages:
                no_text += 1
                continue
            result = extract_notice(n.program_id, pages)
            with transaction.atomic():
                Condition.objects.filter(notice=n, source__startswith=AUTO_SOURCE_PREFIX).delete()
                for c in result["conditions"]:
                    Condition.objects.create(notice=n, **c)
                display = dict(n.display or {})
                display["supportCategories"] = result["categories"]
                display["requiredDocs"] = [
                    {"id": f"{n.program_id}-D{i:02d}", "name": d["name"], "originalName": d["evidence"], "requirement": "required",
                     "source": {"quote": d["evidence"], "url": None, "locator": f"{d['page']}쪽"}}
                    for i, d in enumerate(result["documents"], start=1)
                ] or None
                review = dict(display.get("review") or {})
                review.update({"author": SOURCE, "source": SOURCE})
                display["review"] = review
                n.display = display
                n.categories = result["categories"]
                n.documents = result["documents"]
                n.save(update_fields=["display", "categories", "documents", "updated_at"])
            done += 1
            conds += len(result["conditions"])
        self.stdout.write(f"다시 추출: {done}건 (조건 {conds}개) · 원문 텍스트 없음 {no_text}건")
