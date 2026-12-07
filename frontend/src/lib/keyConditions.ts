/*
 * 핵심 조건 확인 (반자동 검수, 2026-12-07).
 * 자동 추출 공고의 판정 오류는 대부분 값 비교 조건(atom)에서 생긴다. 그래서 관리자는 전체 조건이 아니라
 * '신청 불가'를 만들 수 있는 조건만 원문과 대조한다.
 * - 대상: 출처가 '자동추출('로 시작하고, 판정에 쓰이며(affectsVerdict === true), 판정식에 atom이 하나라도 있는 조건
 *   (all · any · not 안쪽까지 본다).
 * - 제외: 원문 확인형(check) · 자기신고(flag) · 의향(intent)만 있는 조건. 틀려도 '확인 필요'로 남을 뿐이다.
 * - 정렬: 제외 조건 먼저, 그다음 신뢰도(confidence)가 낮은 순 (신뢰도가 없으면 뒤로), 같으면 조건 ID 순.
 * 판정 엔진(eligibilityV3)은 바꾸지 않는다.
 */
import type { ConditionExpr, NoticeCondition } from '@/types/program'

/** 관리자가 고른 확인 결과: 원문과 맞음 · 수정 필요 */
export type KeyConditionDecision = 'ok' | 'fix'

export const AUTO_EXTRACTED_SOURCE_PREFIX = '자동추출('

/** 사용자 화면: 자동 추출 · 검수 전 공고가 '신청 불가'일 때 불가 사유 옆에 붙이는 안내 */
export const AUTO_EXTRACTED_INELIGIBLE_NOTE = '자동 추출 조건이라 실제와 다를 수 있습니다. 원문을 확인해 주세요.'

/** 판정식에 값 비교 조건(atom)이 하나라도 있는지 (all · any · not 안쪽까지) */
export function exprHasAtom(expr: ConditionExpr | null | undefined): boolean {
  if (!expr || typeof expr !== 'object') return false
  if ('atom' in expr) return true
  if ('all' in expr) return expr.all.some(exprHasAtom)
  if ('any' in expr) return expr.any.some(exprHasAtom)
  if ('not' in expr) return exprHasAtom(expr.not)
  return false
}

export function isKeyCondition(c: NoticeCondition): boolean {
  return (c.source ?? '').startsWith(AUTO_EXTRACTED_SOURCE_PREFIX) && c.affectsVerdict === true && exprHasAtom(c.expr)
}

/** 관리자가 원문과 대조할 핵심 조건 (정렬된 새 배열) */
export function keyConditions(conditions: readonly NoticeCondition[] | null | undefined): NoticeCondition[] {
  return (conditions ?? []).filter(isKeyCondition).sort((a, b) => {
    const kind = Number(b.kind === '제외') - Number(a.kind === '제외')
    if (kind !== 0) return kind
    const ca = a.confidence ?? Number.POSITIVE_INFINITY
    const cb = b.confidence ?? Number.POSITIVE_INFINITY
    if (ca !== cb) return ca - cb
    return a.condId.localeCompare(b.condId)
  })
}
