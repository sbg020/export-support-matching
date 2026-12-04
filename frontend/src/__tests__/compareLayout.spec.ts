/*
 * 공고 비교 화면 구성 (2026-11-22): 차이 나는 항목만 표로, 모두 같음 한 줄, 원문에 정보 없음 칩, 한눈에 보기 카드.
 * 어떤 공고가 더 좋다고 표시하지 않는다.
 */
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import CompareTable from '@/components/programs/CompareTable.vue'
import CompareSummaryCards from '@/components/programs/CompareSummaryCards.vue'
import {
  classifyCompareRows,
  compareCellText,
  compareSummary,
  fitScoreText,
  type CompareContext,
  type CompareSlot,
} from '@/components/programs/compareRows'
import { createEmptyProfile } from '@/lib/profile'
import type { FitScoreResult } from '@/types/results'
import { blankProgram } from './fixtures'

const ctx: CompareContext = { asOf: '2030-06-30', profile: createEmptyProfile() }

function fit(score: number, criteriaVersion = 'fit-v1.1'): FitScoreResult {
  return {
    programId: 'x',
    score,
    baseScore: score,
    factors: [
      { key: 'interest', label: '관심 분야 × 사업 분류 일치도', weight: 1 / 3, value: 1, contribution: 1 / 3, reason: '테스트' },
      { key: 'stage', label: '수출단계 × 사업 분류 일치도', weight: 1 / 3, value: 0, contribution: 0, reason: '테스트' },
    ],
    bonusAdjustment: 0,
    bonusApplied: [],
    bonusToCheck: [],
    reasons: [],
    basisDate: '2030-06-30',
    criteriaVersion,
    criteriaStatus: 'hypothesis',
    mappingVersions: [],
    engineVersion: 'test',
  }
}

const slotsOf = (programs: ReturnType<typeof blankProgram>[], fitScore: FitScoreResult | null = null): CompareSlot[] =>
  programs.map((program, index) => ({ index, program, eligibility: null, fit: fitScore, opportunity: null }))

const A = blankProgram({ id: 'a', title: '가 공고', applyEnd: '2030-07-05', sourceUrl: 'https://www.kotra.or.kr/a', supportCategories: ['C01'] })
const B = blankProgram({ id: 'b', title: '나 공고', applyPeriodNote: '상시 접수', sourceUrl: 'https://www.kotra.or.kr/b', supportCategories: ['C01'] })

describe('행 분류', () => {
  it('값이 다르면 diff, 모두 같으면 same(공통 값), 모두 없으면 empty', () => {
    const rows = classifyCompareRows(slotsOf([A, B], fit(65)), (key, slot) => compareCellText(key, slot, ctx)).flatMap((g) => g.rows)
    const kind = (key: string) => rows.find((r) => r.key === key)
    expect(kind('period')?.kind).toBe('diff')
    expect(kind('source')?.kind).toBe('diff')
    expect(kind('fit')).toMatchObject({ kind: 'same', sharedValue: '65점 (fit-v1.1 · 검증 전 시험값)' })
    expect(kind('stage')?.kind).toBe('same')
    expect(kind('settlement')?.kind).toBe('empty')
    expect(kind('reviews')?.kind).toBe('empty')
  })

  it('공고가 1개 이하이면 묶지 않고 모두 diff', () => {
    const rows = classifyCompareRows(slotsOf([A]), (key, slot) => compareCellText(key, slot, ctx)).flatMap((g) => g.rows)
    expect(rows.every((r) => r.kind === 'diff')).toBe(true)
  })

  it('적합도 표기는 기준 버전을 따른다 (v1이면 v0 문구를 쓰지 않는다)', () => {
    expect(fitScoreText(fit(55))).toBe('55점 (fit-v1.1 · 검증 전 시험값)')
    expect(fitScoreText(fit(55, 'fit-v0'))).toBe('55점 (시험용 기준 v0 · 검증 전)')
    expect(fitScoreText(null)).toBeNull()
  })

  it('마감일이 없으면 마감까지는 - (기간 메모는 접수기간 행에만)', () => {
    expect(compareCellText('deadline', slotsOf([B])[0]!, ctx)).toBeNull()
    expect(compareCellText('period', slotsOf([B])[0]!, ctx)).toBe('상시 접수')
  })
})

describe('화면', () => {
  it('차이 나는 항목 표 + 모두 같음 + 원문에 정보 없음 칩, 모든 항목 보기에서는 전부 표로', () => {
    const valueOf = (key: Parameters<typeof compareCellText>[0], slot: CompareSlot) => compareCellText(key, slot, ctx)
    const diff = mount(CompareTable, { props: { slots: slotsOf([A, B], fit(65)), view: 'table', valueOf } })
    const rowLabels = diff.findAll('tbody th[scope="row"]').map((th) => th.text())
    expect(rowLabels.some((t) => t.startsWith('접수기간'))).toBe(true)
    expect(rowLabels.some((t) => t.startsWith('정산 방식'))).toBe(false)
    expect(diff.text()).toContain('2건 모두 같음')
    expect(diff.text()).toContain('2건 모두 값 없음')
    expect(diff.find('.compare-folded__chips').text()).toContain('정산 방식')
    expect(diff.text()).toContain('원문 보기')
    expect(diff.text()).not.toContain('https://www.kotra.or.kr/a')

    const all = mount(CompareTable, { props: { slots: slotsOf([A, B], fit(65)), view: 'table', valueOf, mode: 'all' } })
    expect(all.findAll('tbody th[scope="row"]').map((th) => th.text()).some((t) => t.startsWith('정산 방식'))).toBe(true)
    expect(all.find('.compare-folded').exists()).toBe(false)
  })

  it('한눈에 보기 카드: 점수·요소 막대·마감·원문, 순위나 추천 표시는 없다', () => {
    const wrapper = mount(CompareSummaryCards, { props: { slots: slotsOf([A, B], fit(65)), context: ctx } })
    expect(wrapper.findAll('.summary-card')).toHaveLength(2)
    expect(wrapper.text()).toContain('65')
    expect(wrapper.text()).toContain('D-5')
    expect(wrapper.text()).not.toContain('(기준일')
    expect(wrapper.text()).toContain('상시 접수')
    expect(wrapper.findAll('.factor-bars__item')).toHaveLength(4)
    expect(wrapper.text()).toContain('kotra.or.kr')
    expect(wrapper.text()).not.toMatch(/추천|가장|최고|1위/)
    expect(compareSummary(slotsOf([A])[0]!, ctx)?.checksLeft).toBeNull()
  })
})

describe('카드 마감 표기', () => {
  it('긴 기간 메모의 뒤쪽 괄호 설명은 카드에서 줄인다', () => {
    const p = blankProgram({ id: 'c', title: '다 공고', applyPeriodNote: '상시 (KOTRA 홈페이지 My Kotra에서 신청·수수료 납부)' })
    const wrapper = mount(CompareSummaryCards, { props: { slots: slotsOf([p]), context: ctx } })
    expect(wrapper.find('.summary-card__facts dd').text()).toBe('상시')
  })
})

describe('PDF 쪽 나누기', () => {
  it('쪽 안의 가장 아래 덩어리 경계에서 자르고, 경계가 너무 위면 그대로 자른다', async () => {
    const { pickPageBreak } = await import('@/lib/comparePdf')
    expect(pickPageBreak(0, 1000, 2500, [300, 700, 980, 1200])).toBe(980)
    expect(pickPageBreak(0, 1000, 2500, [200, 1100])).toBe(1000)
    expect(pickPageBreak(980, 1000, 1500, [1200])).toBe(1500)
  })
})
