"""python manage.py import_certifications [--xlsx <EC_기업인증요소_목록.xlsx>]

기업 인증·지정 목록과 공고별 인증 항목을 DB에 적재한다 (2026-12-04 사용자 첨부, 적합도 fit-v1.2의 기업 인증 요소).
여러 번 실행해도 같은 결과다 (두 표를 비우고 다시 넣는다).

- '전체 인증 목록' 시트 → Certification (No 1~72). 화면 이름(label)·검색 가능 여부·별칭은 아래 표로 정한다.
- '1_필수자격 인증'·'2_기업유형 인증'·'3_제품·해외인증 조건'·'4_가점·우대 인증' 시트 → NoticeCertification.
  가점 항목 글은 여러 인증을 묶어 적었으므로(예: '여성·장애인·녹색·사회적·마을기업') 행마다 해당 인증 번호를
  ROW_CERTS 표로 직접 정했다. 엑셀에 표에 없는 행이 생기면 멈춘다(대응표를 먼저 고친다).
- 검수상태가 '삭제'인 가점 행(P004-B06)은 넣지 않는다.
- 사이트에는 export_public_snapshot이 frontend/src/data/published/certifications.json으로 내보낸다.
"""
from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from openpyxl import load_workbook

from eligibility.goldset import REPO_ROOT
from eligibility.models import Certification, NoticeCertification

DEFAULT_XLSX = REPO_ROOT / "backend" / "data" / "certifications" / "EC_기업인증요소_목록.xlsx"

# 인증 이름이 아니라 공고의 인증 '조건' 설명인 행: 검색 목록에서 뺀다 (G-PASS 인증(15)은 인증 이름이라 남긴다)
NOT_SELECTABLE = {11, 12, 13, 14, 16, 17, 18}

# 화면·프로필에 쓰는 이름. 같은 인증이 두 번 나오면 같은 이름으로 묶는다
LABEL_OVERRIDES = {
    15: "G-PASS 인증",
    50: "경북PRIDE기업",
}

# 직접 입력한 이름·예전 선택지 이름을 목록 이름으로 바꾸기 위한 별칭 (공백·괄호·가운뎃점은 비교할 때 무시)
ALIASES = {
    2: ["경북PRIDE", "경북 프라이드", "프라이드기업"],
    10: ["벤처", "벤처기업 확인", "벤처기업확인기업"],
    19: ["이노비즈(기술혁신형 중소기업)", "기술혁신형 중소기업", "INNOBIZ"],
    20: ["메인비즈(경영혁신형 중소기업)", "경영혁신형 중소기업", "MAINBIZ"],
    21: ["벤처", "벤처기업 확인", "벤처기업확인기업"],
    29: ["가족친화기업", "가족친화인증"],
    31: ["일자리 창출 우수기업", "일자리우수기업"],
    37: ["글로벌강소기업", "글로벌 강소기업 1,000+"],
    38: ["소재·부품·장비 강소기업", "소부장강소기업"],
    45: ["수출유망기업"],
    50: ["경북PRIDE", "경북 프라이드", "프라이드기업"],
    52: ["ISO 인증", "ISO9001", "ISO 9001", "ISO14001", "ISO 14001"],
    53: ["KS 인증", "KS인증"],
    54: ["CE 인증", "CE인증"],
    55: ["HACCP 인증", "해썹"],
    56: ["NET", "신기술 인증", "신기술(NET)"],
    57: ["NEP", "신제품 인증", "신제품(NEP)"],
    58: ["세계일류상품"],
    59: ["혁신제품", "혁신제품 지정"],
    61: ["CES 혁신상 수상"],
    64: ["해외규격인증", "해외인증", "품질인증", "해외규격 인증"],
    65: ["의료기기 인증"],
    68: ["수출의탑"],
    69: ["매출의탑"],
}

# 엑셀 행 → 들어 있는 인증 번호 (전체 인증 목록의 No)
ROW_CERTS: dict[str, list[int]] = {
    # 1_필수자격 인증
    "P014-R03": [1],
    "P057-R01": [2],
    "P070-R05": [3, 4, 5, 6, 7],
    "P120-R01": [8],
    "P121-R01": [8],
    "P142-R01": [9],
    "P143-R01": [9],
    "P144-R01": [9],
    # 2_기업유형 인증
    "P056-R01": [10],
    # 3_제품·해외인증 조건
    "P002-R02": [11],
    "P034-R06": [12],
    "P034-R11": [18],
    "P039-R04": [13],
    "P039-R05": [18],
    "P092-R05": [14],
    "P103-R04": [15],
    "P124-R07": [17],
    "P124-R08": [18],
    "P145-R04": [16],
    # 4_가점·우대 인증
    "P039-B01": [66, 67, 37, 29, 72, 58],
    "P039-B04": [30, 39, 38, 40, 33, 34],  # '도 주관 수출 설문조사 응답기업'은 인증이 아니라 뺀다
    "P074-B01": [68, 44, 22, 23, 28, 25, 27, 69, 30],
    "P075-B01": [68, 44, 22, 23, 28, 25, 27, 69, 30],
    "P076-B01": [68, 44, 22, 23, 28, 25, 27, 69, 30],
    "P092-B01": [71],
    "P092-B03": [47],
    "P004-B06": [65],  # 검수상태 '삭제' → 적재하지 않음
    "P018-B01": [65],
    "P019-B01": [65],
    "P031-B01": [22, 46],  # '진흥원 입주기업'은 인증이 아니라 뺀다
    "P033-B02": [22],
    "P033-B03": [46, 31],
    "P037-B06": [19, 20, 21, 29, 25, 22, 23],
    "P038-B03": [],  # '특허·각종 인증서'처럼 특정 인증이 아님
    "P061-B03": [49, 50],
    "P122-B01": [19, 20, 21],
    "P122-B02": [22, 23],
    "P122-B03": [61, 62, 63],
    "P122-B04": [37, 39, 60],
    "P138-B03": [64],
    "P138-B07": [22, 23, 32, 26],
    "P146-B01": [64],
    "P005-B01": [59],
    "P006-B03": [70],
    "P007-B04": [70],
    "P025-B02": [24, 25],
    "P025-B04": [35, 36],
    "P025-B06": [56, 57, 45],
    "P034-B01": [64],
    "P043-B01": [37, 30, 31, 39, 38, 41, 42, 43],
    "P043-B02": [68],  # 표창 중 목록에 있는 '수출의 탑'만
    "P064-B01": [64],
    "P073-B01": [48],
    "P073-B04": [],  # 디옵스 혁신상: 목록에 없는 수상
    "P125-B01": [22, 23, 25, 21, 51],
}

# (시트 이름, 종류, 항목 열, 효과 열, 검수상태 열)
DETAIL_SHEETS = [
    ("1_필수자격 인증", NoticeCertification.Kind.REQUIRED, "인증·지정 (값)", None, "파일1 검수상태"),
    ("2_기업유형 인증", NoticeCertification.Kind.COMPANY_TYPE, "값", None, None),
    ("3_제품·해외인증 조건", NoticeCertification.Kind.CONDITION, "조건 요약", "유형", None),
    ("4_가점·우대 인증", NoticeCertification.Kind.BONUS, "가점 항목", "효과(점수 등)", "검수상태"),
]


def text(value) -> str:
    return "" if value is None else str(value).strip()


def table(ws, first_header: str) -> list[dict[str, str]]:
    """first_header로 시작하는 줄을 머리글로 보고 그 아래 줄들을 사전으로 읽는다 (빈 줄은 건너뜀)."""
    rows = list(ws.iter_rows(values_only=True))
    for i, row in enumerate(rows):
        if text(row[0]) == first_header:
            header = [text(c) for c in row]
            out = []
            for r in rows[i + 1:]:
                if not any(text(c) for c in r):
                    continue
                out.append({h: text(c) for h, c in zip(header, r) if h})
            return out
    raise CommandError(f"'{ws.title}' 시트에서 '{first_header}' 머리글을 찾지 못했습니다")


def page_of(value: str) -> int | None:
    try:
        return int(float(value))
    except ValueError:
        return None


class Command(BaseCommand):
    help = "기업 인증·지정 목록과 공고별 인증 항목(필수·조건·가점)을 DB에 적재한다"

    def add_arguments(self, parser):
        parser.add_argument("--xlsx", default=str(DEFAULT_XLSX))

    def handle(self, *args, **opts):
        path = Path(opts["xlsx"])
        if not path.exists():
            raise CommandError(f"파일이 없습니다: {path}")
        wb = load_workbook(path, read_only=True, data_only=True)

        certs = []
        for row in table(wb["전체 인증 목록"], "No"):
            if not row["No"].isdigit():
                continue  # 73행 '테스트 프로필 보유'는 인증이 아니라 메모
            no = int(row["No"])
            if row.get("구분") == "테스트 프로필 보유":
                continue
            certs.append(Certification(
                no=no, category=row["구분"], name=row["인증·지정 항목"],
                label=LABEL_OVERRIDES.get(no, row["인증·지정 항목"]),
                related_notices=row.get("관련 공고ID", ""), note=row.get("비고", ""),
                selectable=no not in NOT_SELECTABLE, aliases=ALIASES.get(no, []),
            ))
        known = {c.no for c in certs}
        if known != set(range(1, 73)):
            raise CommandError(f"전체 인증 목록 번호가 1~72가 아닙니다: {sorted(known)}")

        items = []
        skipped = []
        for sheet, kind, item_col, effect_col, status_col in DETAIL_SHEETS:
            id_col = "가점ID" if kind == NoticeCertification.Kind.BONUS else "조건ID"
            for row in table(wb[sheet], id_col):
                row_id = row[id_col]
                if row_id not in ROW_CERTS:
                    raise CommandError(f"{sheet} {row_id}: 인증 대응표(ROW_CERTS)에 없는 행입니다")
                status = row.get(status_col, "") if status_col else ""
                if status == "삭제":
                    skipped.append(row_id)
                    continue
                missing = [n for n in ROW_CERTS[row_id] if n not in known]
                if missing:
                    raise CommandError(f"{row_id}: 목록에 없는 인증 번호 {missing}")
                items.append(NoticeCertification(
                    row_id=row_id,
                    # 가점 시트의 공고ID는 세부사업(P004-02)까지 적혀 있을 수 있다 → 그대로 둔다 (화면에서 공고·상위 공고로 찾음)
                    program_id=row["공고ID"],
                    kind=kind,
                    rule_kind="" if kind == NoticeCertification.Kind.BONUS else row.get("구분", ""),
                    item=row[item_col],
                    effect=row.get(effect_col, "") if effect_col else "",
                    evidence=row.get("근거(원문)", ""),
                    page=page_of(row.get("쪽", "")),
                    review_status=status,
                    cert_nos=ROW_CERTS[row_id],
                ))

        with transaction.atomic():
            NoticeCertification.objects.all().delete()
            Certification.objects.all().delete()
            Certification.objects.bulk_create(certs)
            NoticeCertification.objects.bulk_create(items)

        by_kind = {k.label: sum(1 for i in items if i.kind == k) for k in NoticeCertification.Kind}
        self.stdout.write(
            f"인증 목록 {len(certs)}개 (검색 목록 {len({c.label for c in certs if c.selectable})}개 이름) · "
            f"공고 인증 항목 {len(items)}개 {by_kind} · 공고 {len({i.program_id for i in items})}건"
            + (f" · 제외(삭제) {', '.join(skipped)}" if skipped else "")
        )
