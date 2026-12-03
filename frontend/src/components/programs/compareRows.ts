import type { IsoDate } from '@/types/common'
import type { CompanyProfile } from '@/types/profile'
import type { Program } from '@/types/program'
import type { EligibilityResult, FitScoreResult, OpportunityCostResult } from '@/types/results'
import { ACTIVE_FIT_CRITERIA, bonusAdjustment } from '@/lib/engine/fit'
import { formatKrw } from '@/lib/display'
import { ELIGIBILITY_STATUS_OPTIONS, optionLabel } from '@/constants/options'
import { FIT_V1_STATUS_LABEL, FIT_V1_VERSION } from '@/constants/fitV1'
import {
  amountsText,
  applyPeriodText,
  deadlineText,
  requiredDocsText,
  settlementText,
  supportCategoriesText,
  supportPhasesText,
  supportTypesWithNoteText,
} from '@/lib/programDisplay'

export interface CompareSlot {
  index: number
  program: Program | null
  eligibility: EligibilityResult | null
  fit: FitScoreResult | null
  opportunity: OpportunityCostResult | null
}

export type CompareRowKey =
  | 'eligibility'
  | 'fit'
  | 'checksLeft'
  | 'bonuses'
  | 'period'
  | 'deadline'
  | 'support'
  | 'amounts'
  | 'stage'
  | 'requiredDocs'
  | 'prepHours'
  | 'newDocs'
  | 'selfPayment'
  | 'settlement'
  | 'obligations'
  | 'reviews'
  | 'duplicate'
  | 'source'

export interface CompareRow {
  key: CompareRowKey
  label: string
  note?: string
}

/**
 * 비교 행. 신청 자격 → 적합도 → 기본 정보 → 준비 부담 순서로 보여 준다.
 * 기존 행은 지우지 않고(REVISION_02 §8.4.2) 6개 행을 더했다. 값이 없으면 '-'다.
 */
export const COMPARE_ROW_GROUPS: { label: string; rows: CompareRow[] }[] = [
  {
    label: '판정',
    rows: [
      { key: 'eligibility', label: '신청 자격', note: '원문 근거 기준' },
      { key: 'fit', label: '적합도', note: '신청 자격과 별개 · 검증 전 시험값' },
      { key: 'checksLeft', label: '확인할 조건', note: '직접 확인 답 반영' },
      { key: 'bonuses', label: '해당 가점·감점', note: '프로필로 확인된 항목만' },
    ],
  },
  {
    label: '기본 정보',
    rows: [
      { key: 'period', label: '접수기간' },
      { key: 'deadline', label: '마감까지', note: '데이터 기준일 기준' },
      { key: 'support', label: '지원방식', note: '원문 표현 병기' },
      { key: 'amounts', label: '지원금·총사업비 한도' },
      { key: 'stage', label: '지원 단계·세부 분야' },
      { key: 'requiredDocs', label: '필요서류' },
    ],
  },
  {
    label: '준비 부담·기회비용',
    rows: [
      { key: 'prepHours', label: '예상 준비 시간', note: '산정 근거 함께 표시' },
      { key: 'newDocs', label: '새로 준비할 문서' },
      { key: 'selfPayment', label: '자기부담금', note: '비율 · 최대 금액 · 원문' },
      { key: 'settlement', label: '정산 방식', note: '원문 표현 병기' },
      { key: 'obligations', label: '수행 후 의무' },
      { key: 'reviews', label: '참여 후기', note: '후기 5건 이상일 때 표시' },
      { key: 'duplicate', label: '중복수혜·유사사업', note: '원문 근거만 표시' },
      { key: 'source', label: '공고 원문' },
    ],
  },
]

export interface CompareContext {
  /** 데이터 기준일 (마감까지 계산). 모르면 null */
  asOf: IsoDate | null
  /** 해당 가점·감점을 확인할 기업 프로필 */
  profile: CompanyProfile
}

/** 적합도 점수와 기준 버전. v1이면 'fit-v1 · 검증 전 시험값', 그 밖은 예전 v0 표기 */
export function fitScoreText(fit: FitScoreResult | null): string | null {
  if (!fit) return null
  const tag = fit.criteriaVersion === FIT_V1_VERSION ? `${FIT_V1_VERSION} · ${FIT_V1_STATUS_LABEL}` : '시험용 기준 v0 · 검증 전'
  return `${fit.score}점 (${tag})`
}

function checksLeftText(slot: CompareSlot): string | null {
  const result = slot.eligibility
  if (!result) return null
  const self = result.selfCheckedCount
  // 자격 조건을 찾지 못한 공고 (확인 필요, 원문 확인)
  if (result.status === 'needs-check' && result.conditions.length === 0) return '자격 조건 원문 확인'
  if (result.needsCheckCount === 0) return self > 0 ? `없음 (직접 확인 ${self}개 반영)` : '없음'
  return `확인 필요 ${result.needsCheckCount}개 · 직접 확인 ${self}개 반영`
}

function bonusesText(p: Program, ctx: CompareContext): string | null {
  if (!p.bonusItems || p.bonusItems.length === 0) return null
  const { applied, toCheck } = bonusAdjustment(ctx.profile, p, ACTIVE_FIT_CRITERIA.bonusCap)
  const head = applied.length > 0 ? applied.map((b) => `${b.item} (${b.effectText})`).join('; ') : '해당 없음'
  return toCheck.length > 0 ? `${head} · 확인 필요 가점 ${toCheck.length}개` : head
}

function selfPaymentCompareText(slot: CompareSlot, p: Program): string | null {
  const ratio = p.selfPayment?.ratioPercent ?? null
  const max = slot.opportunity?.selfPaymentMaxKrw ?? null
  const note = p.selfPayment?.note ?? null
  const parts = [
    ratio !== null ? `비율 ${ratio}%` : null,
    max ? `최대 ${formatKrw(max.value)} (${max.basis})` : null,
    note ? `원문: ${note}` : null,
  ].filter((part): part is string => part !== null)
  return parts.length > 0 ? parts.join(' · ') : null
}

function requiredDocsCompareText(slot: CompareSlot, p: Program): string | null {
  const counts = slot.opportunity?.documentCounts
  if (!counts) return requiredDocsText(p)
  const optional = counts.optional > 0 ? ` · 선택 ${counts.optional}개` : ''
  return `필수 ${counts.required}개 · 해당 시 ${counts.conditional}개${optional} (공고 전용 서식 ${counts.programForms}개)`
}

/**
 * 비교 표 칸의 표시 문구. 값이 없으면 null('-')이다. 값의 우열을 판단하지 않는다.
 * 마감까지는 데이터 기준일(ctx.asOf) 기준이다.
 */
export function compareCellText(key: CompareRowKey, slot: CompareSlot, ctx: CompareContext): string | null {
  const p = slot.program
  if (!p) return null
  switch (key) {
    case 'eligibility':
      return slot.eligibility ? (optionLabel(ELIGIBILITY_STATUS_OPTIONS, slot.eligibility.status) ?? null) : null
    case 'fit':
      return fitScoreText(slot.fit)
    case 'checksLeft':
      return checksLeftText(slot)
    case 'bonuses':
      return bonusesText(p, ctx)
    case 'period':
      return applyPeriodText(p) ?? p.applyPeriodNote
    case 'deadline':
      // 마감일이 없으면 '-' (기간 메모는 접수기간 행에 이미 나온다)
      return deadlineText(p, ctx.asOf)
    case 'support':
      return supportTypesWithNoteText(p)
    case 'amounts':
      return amountsText(p)
    case 'stage': {
      const parts = [supportPhasesText(p), supportCategoriesText(p)].filter((part): part is string => part !== null)
      return parts.length > 0 ? parts.join(' / ') : null
    }
    case 'requiredDocs':
      return requiredDocsCompareText(slot, p)
    case 'prepHours':
      return slot.opportunity?.prepHours
        ? `약 ${slot.opportunity.prepHours.value}시간 (근거: ${slot.opportunity.prepHours.basis})`
        : null
    case 'newDocs':
      return (slot.opportunity?.newDocumentCount ?? null) !== null
        ? `${slot.opportunity?.newDocumentCount}건`
        : null
    case 'selfPayment':
      return selfPaymentCompareText(slot, p)
    case 'settlement': {
      const label = settlementText(p)
      return label && p.settlement ? `${label} (원문: ${p.settlement.source.quote})` : null
    }
    case 'obligations':
      return p.obligations ? (p.obligations.length > 0 ? p.obligations.join(', ') : '없음') : null
    case 'reviews':
      // 참여 후기 값은 커뮤니티 서버가 생긴 뒤 5건 이상일 때만 채운다 (§10.6)
      return null
    case 'duplicate':
      return p.duplicateSupportNotes ? p.duplicateSupportNotes.map((n) => `“${n.quote}”`).join(' ') : null
    case 'source':
      return p.sourceUrl
    default:
      return null
  }
}

/* ───────── 차이 나는 항목만 보기 ───────── */

/** 행 분류: 공고마다 값이 다름 · 모두 같음 · 모두 값 없음 */
export type CompareRowKind = 'diff' | 'same' | 'empty'

export interface ClassifiedRow extends CompareRow {
  kind: CompareRowKind
  /** kind가 'same'일 때 공통 값 */
  sharedValue: string | null
}

/**
 * 선택한 공고(빈 슬롯 제외)의 칸 값을 비교해 행을 나눈다. 값의 우열은 보지 않는다.
 * 공고가 1개 이하이면 모든 행을 'diff'로 둔다 (같음·없음을 묶을 근거가 부족).
 */
export function classifyCompareRows(
  slots: readonly CompareSlot[],
  valueOf: (key: CompareRowKey, slot: CompareSlot) => string | null,
): { label: string; rows: ClassifiedRow[] }[] {
  const filled = slots.filter((slot) => slot.program !== null)
  return COMPARE_ROW_GROUPS.map((group) => ({
    label: group.label,
    rows: group.rows.map((row) => {
      if (filled.length < 2) return { ...row, kind: 'diff' as const, sharedValue: null }
      const values = filled.map((slot) => valueOf(row.key, slot))
      if (values.every((v) => v === null)) return { ...row, kind: 'empty' as const, sharedValue: null }
      if (values.every((v) => v !== null && v === values[0])) return { ...row, kind: 'same' as const, sharedValue: values[0] ?? null }
      return { ...row, kind: 'diff' as const, sharedValue: null }
    }),
  }))
}

/* ───────── 한눈에 요약 카드 ───────── */

const FACTOR_SHORT: Record<string, string> = {
  interest: '관심 분야',
  industry: '사업 내용',
  stage: '수출단계',
  finance: '재무',
  text: '공고 내용',
  bonus: '가점',
}

export interface CompareSummary {
  /** 마감: D-day 또는 원문 기간 표기. 둘 다 없으면 null */
  deadline: string | null
  /** 확인할 조건 수. 판정 전이면 null, 조건을 찾지 못한 공고는 'source' */
  checksLeft: number | 'source' | null
  /** 적합도 요소 (가점 제외) — 막대 표시용 */
  factors: { key: string; label: string; value: number | null; reason: string }[]
  /** 공고 원문 주소의 도메인 (예: kotra.or.kr) */
  sourceHost: string | null
}

export function compareSummary(slot: CompareSlot, ctx: CompareContext): CompareSummary | null {
  const p = slot.program
  if (!p) return null
  const result = slot.eligibility
  const checksLeft = !result
    ? null
    : result.status === 'needs-check' && result.conditions.length === 0
      ? ('source' as const)
      : result.needsCheckCount
  let sourceHost: string | null = null
  if (p.sourceUrl) {
    try {
      sourceHost = new URL(p.sourceUrl).hostname.replace(/^www\./, '')
    } catch {
      sourceHost = null
    }
  }
  return {
    deadline: deadlineText(p, ctx.asOf) ?? applyPeriodText(p) ?? p.applyPeriodNote,
    checksLeft,
    factors: (slot.fit?.factors ?? [])
      .filter((f) => f.key !== 'bonus')
      .map((f) => ({ key: f.key, label: FACTOR_SHORT[f.key] ?? f.label, value: f.value, reason: f.reason })),
    sourceHost,
  }
}
