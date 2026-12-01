/*
 * 시연용 기업 계정 '이퓨쳐'(USER) 임시 기록: 나의 사업 관리 10건 · 서류함 14건(서류 유형 14개를 모두 채움).
 *
 * - 공고는 사이트에 게시된 실제 공고(src/data/published/notices.json)에서 이퓨쳐 판정 결과로 골랐다.
 *   관심 3(P058 신청 가능, 확인 필요 P214 중남미 스마트팜 로드쇼 — 2026-12-01 같은 공고문의 N055를 대체 · P005 마감 임박) · 준비 중 2(P063 신청 가능, N202 확인 필요 — 이퓨쳐가 실제 참여했던 사절단)
 *   · 신청완료 1(P097) · 심사중 1(P093) · 선정완료 1(P083) · 수행중 1(N003) · 완료 1(N013).
 * - 기록 날짜는 각 공고의 접수 시작 이후, 데이터 기준일(2026-10-20) 이전이다.
 * - 서류함은 파일 없이 문서 기록(메타데이터)만 둔다. 사업계획서의 uploadedAt은 마지막 수정 시각이다.
 * - 이퓨쳐 계정으로 처음 로그인할 때 한 번만 넣는다(stores/accountScope.ts).
 */
import type { ApplicationRecord, ApplicationStatus, DocumentRecord } from '@/types/tracking'

const at = (date: string, time = '10:00') => `${date}T${time}:00+09:00`

function history(...steps: [ApplicationStatus, string][]): ApplicationRecord['history'] {
  return steps.map(([status, changedAt]) => ({ status, changedAt }))
}

function record(partial: Partial<ApplicationRecord> & Pick<ApplicationRecord, 'programId' | 'status' | 'history'>): ApplicationRecord {
  return { memo: null, appliedOn: null, resultOn: null, checklist: [], businessPlanDocumentId: null, ...partial }
}

const checked = (...ids: string[]) => ids.map((requiredDocumentId) => ({ requiredDocumentId, checked: true }))

export function createEfutureRecords(): ApplicationRecord[] {
  return [
    // 관심 3건
    record({
      programId: 'P214',
      status: 'interested',
      history: history(['interested', at('2026-10-15', '10:20')]),
      memo: '스마트팜 분야 기업 요건 확인, 농업 교육 콘텐츠로 참가 가능한지 KOTRA 문의',
    }),
    record({
      programId: 'P058',
      status: 'interested',
      history: history(['interested', at('2026-10-13', '15:40')]),
      memo: '미국 온라인 영어교육 시장 진출 컨설팅 범위 문의',
    }),
    record({
      programId: 'P005',
      status: 'interested',
      history: history(['interested', at('2026-10-16', '09:10')]),
      memo: '단기수출보험 가입 조건 확인, 10월 29일 14시 마감',
    }),
    // 준비 중 2건 (서류 체크리스트 일부만 체크)
    record({
      programId: 'P063',
      status: 'preparing',
      history: history(['interested', at('2026-10-02', '11:00')], ['preparing', at('2026-10-08', '14:30')]),
      memo: '캄보디아 프놈펜 교육기관 미팅 출장, 계약서·사업계획서 정리 중',
      checklist: checked('P063-D06', 'P063-D08', 'P063-D09', 'P063-D10', 'P063-D11'),
      businessPlanDocumentId: 'EF-DOC-BP',
    }),
    record({
      programId: 'N202',
      status: 'preparing',
      history: history(['interested', at('2026-10-06', '10:00')], ['preparing', at('2026-10-12', '16:20')]),
      memo: '포럼·파트너십 신청서 작성 중, 회사 소개서 영문판 수정',
      checklist: checked('N202-D01', 'N202-D02', 'N202-D06'),
    }),
    // 신청완료 1건
    record({
      programId: 'P097',
      status: 'applied',
      history: history(
        ['interested', at('2026-09-24', '13:10')],
        ['preparing', at('2026-09-29', '10:40')],
        ['applied', at('2026-10-14', '17:20')],
      ),
      appliedOn: '2026-10-14',
      memo: 'SBA 온라인 신청 완료, 접수번호 메일 보관',
    }),
    // 심사중 1건
    record({
      programId: 'P093',
      status: 'under_review',
      history: history(
        ['interested', at('2026-09-15', '09:30')],
        ['preparing', at('2026-09-18', '14:00')],
        ['applied', at('2026-10-06', '11:15')],
        ['under_review', at('2026-10-13', '10:00')],
      ),
      appliedOn: '2026-10-06',
      memo: '수출보험료 지원 서류 심사 중, 결과는 문자로 안내',
    }),
    // 선정완료 1건
    record({
      programId: 'P083',
      status: 'selected',
      history: history(
        ['interested', at('2026-08-25', '10:00')],
        ['preparing', at('2026-08-28', '15:30')],
        ['applied', at('2026-09-04', '16:45')],
        ['under_review', at('2026-09-11', '09:00')],
        ['selected', at('2026-09-25', '11:30')],
      ),
      appliedOn: '2026-09-04',
      resultOn: '2026-09-25',
      memo: '바우처 선정, 부산 물류센터 통관 컨설팅에 사용 예정',
    }),
    // 수행중 1건
    record({
      programId: 'N003',
      status: 'in_progress',
      history: history(
        ['interested', at('2026-08-04', '10:30')],
        ['applied', at('2026-08-07', '14:00')],
        ['selected', at('2026-08-12', '10:00')],
        ['in_progress', at('2026-08-18', '09:00')],
      ),
      appliedOn: '2026-08-07',
      resultOn: '2026-08-12',
      memo: '캄보디아 영어교육 시장조사 보고서 11월 초 수령 예정',
    }),
    // 완료 1건
    record({
      programId: 'N013',
      status: 'completed',
      history: history(
        ['interested', at('2026-07-01', '11:00')],
        ['applied', at('2026-07-02', '15:00')],
        ['selected', at('2026-07-06', '10:00')],
        ['in_progress', at('2026-07-10', '14:00')],
        ['completed', at('2026-07-31', '17:00')],
      ),
      appliedOn: '2026-07-02',
      resultOn: '2026-07-06',
      memo: '동남아 교육 콘텐츠 수출 계약 조항 컨설팅 완료',
    }),
  ]
}

function doc(partial: Partial<DocumentRecord> & Pick<DocumentRecord, 'id' | 'type' | 'title' | 'status'>): DocumentRecord {
  return { fileName: null, uploadedAt: null, issuedOn: null, expiresAt: null, linkedProgramIds: [], note: null, ...partial }
}

export function createEfutureDocuments(): DocumentRecord[] {
  return [
    doc({
      id: 'EF-DOC-BR',
      type: 'business-registration',
      title: '사업자등록증명원',
      status: 'held',
      issuedOn: '2026-10-05',
      expiresAt: '2027-01-04',
      linkedProgramIds: ['P063', 'P097', 'P093'],
      note: '발급 후 3개월 안에 제출',
    }),
    doc({
      id: 'EF-DOC-FS',
      type: 'financial-statements',
      title: '표준재무제표증명(2019)',
      status: 'held',
      issuedOn: '2026-10-05',
      expiresAt: '2027-01-04',
      linkedProgramIds: ['P063', 'P097'],
      note: '홈택스 발급본',
    }),
    doc({
      id: 'EF-DOC-EXP',
      type: 'export-performance',
      title: '수출실적증명서(2019, 캄보디아)',
      status: 'held',
      issuedOn: '2026-10-06',
      expiresAt: '2027-01-05',
      linkedProgramIds: ['P063', 'N202', 'P093'],
      note: '한국무역협회 발급, 9,176,436 USD',
    }),
    doc({
      id: 'EF-DOC-BP',
      type: 'business-plan',
      title: '사업계획서(캄보디아 영어교육 콘텐츠 진출)',
      status: 'drafting',
      issuedOn: '2026-10-08',
      expiresAt: '2026-11-30',
      uploadedAt: '2026-10-19T16:40:00+09:00',
      linkedProgramIds: ['P063'],
      note: '해외세일즈 출장 지원 신청용으로 작성 중',
    }),
    doc({
      id: 'EF-DOC-SME',
      type: 'sme-confirmation',
      title: '중소기업확인서',
      status: 'held',
      issuedOn: '2026-04-01',
      expiresAt: '2027-03-31',
      linkedProgramIds: ['P063', 'P097', 'P083'],
      note: '중소기업현황정보시스템 발급본',
    }),
    doc({
      id: 'EF-DOC-TAX',
      type: 'tax-certificate',
      title: '국세·지방세 완납증명서',
      status: 'expiring',
      issuedOn: '2026-09-25',
      expiresAt: '2026-10-25',
      linkedProgramIds: ['P063', 'N202'],
      note: '유효기간 만료 전 다시 발급 필요',
    }),
    doc({
      id: 'EF-DOC-ISO',
      type: 'certification-copy',
      title: 'ISO 9001 인증서 사본',
      status: 'held',
      issuedOn: '2024-06-10',
      expiresAt: '2027-06-09',
      linkedProgramIds: ['P097'],
      note: '교육 콘텐츠 개발·운영 품질경영 인증',
    }),
    doc({
      id: 'EF-DOC-TM',
      type: 'ip-evidence',
      title: '상표등록증(영어 교재 브랜드)',
      status: 'held',
      issuedOn: '2021-03-15',
      expiresAt: '2031-03-14',
      linkedProgramIds: ['P214', 'P058'],
      note: '해외 상표 출원 전 국내 등록 증빙',
    }),
    doc({
      id: 'EF-DOC-BANK',
      type: 'bank-account-copy',
      title: '통장 사본(지원금 수령 계좌)',
      status: 'held',
      issuedOn: '2026-10-05',
      expiresAt: '2027-01-04',
      linkedProgramIds: ['P063', 'P083'],
      note: '법인 명의 계좌',
    }),
    doc({
      id: 'EF-DOC-INS',
      type: 'insurance-certificate',
      title: '4대보험 가입자 명부',
      status: 'held',
      issuedOn: '2026-10-05',
      expiresAt: '2027-01-04',
      linkedProgramIds: ['P063'],
      note: '상시 근로자 60명 확인용',
    }),
    doc({
      id: 'EF-DOC-FACTORY',
      type: 'factory-registration',
      title: '공장등록증명서(부산 교재 물류센터)',
      status: 'held',
      issuedOn: '2026-10-06',
      expiresAt: '2027-01-05',
      linkedProgramIds: ['P083'],
      note: '교재 인쇄·출고 사업장',
    }),
    doc({
      id: 'EF-DOC-VAT',
      type: 'vat-base-certificate',
      title: '부가가치세 과세표준증명(2019)',
      status: 'held',
      issuedOn: '2026-10-05',
      expiresAt: '2027-01-04',
      linkedProgramIds: ['P063', 'P093'],
      note: '매출 규모 확인용',
    }),
    doc({
      id: 'EF-DOC-BROCHURE',
      type: 'product-brochure',
      title: '영어 교육 콘텐츠 소개서(영문)',
      status: 'held',
      issuedOn: '2026-09-30',
      expiresAt: '2027-09-29',
      linkedProgramIds: ['N202', 'P214'],
      note: '경제사절단 상담회·바이어 미팅용',
    }),
    doc({
      id: 'EF-DOC-CONTRACT',
      type: 'other',
      title: '수출계약서 사본(캄보디아 교육기관)',
      status: 'held',
      issuedOn: '2019-05-20',
      expiresAt: '2027-12-31',
      linkedProgramIds: ['P063', 'N202'],
      note: '교재·디지털 학습 프로그램 공급 계약',
    }),
  ]
}
