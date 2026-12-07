/*
 * 핵심 조건 확인 대상 고르기 (2026-12-07): atom 조건만, check·flag·intent 조건은 뺀다
 */
import { describe, expect, it } from 'vitest'
import { keyConditions } from '@/lib/keyConditions'
import { condition } from '@/__tests__/fixtures'
import notices from '@/data/published/notices.json'
import type { NoticeCondition, Program } from '@/types/program'

const AUTO = '자동추출(eligibility_v2)'

describe('keyConditions', () => {
  it('자동 추출 · 판정 사용 · atom 조건만 고르고(안쪽 all·any·not 포함), 제외 조건 먼저 · 신뢰도 낮은 순으로 둔다', () => {
    // N209 수동 보정 전 오류 유형(표 문장을 소재지 자격 조건으로 읽은 값 비교 조건)을 본뜬 테스트용 조건. 실제 공고 값이 아니다
    const regionAtom = condition('T209', {
      condId: 'T209-R01', kind: '필수', condType: 'A02', source: AUTO, affectsVerdict: true, confidence: 0.71,
      expr: { atom: 'hq_region', op: 'in', value: ['시험지역'] },
    })
    const nestedExclusion = condition('T209', {
      condId: 'T209-X01', kind: '제외', condType: 'A01', source: AUTO, affectsVerdict: true, confidence: 0.9,
      expr: { not: { any: [{ flag: 'B01' }, { atom: 'company_type', op: 'in', value: ['시험유형'] }] } },
    })
    const lowConfidence = condition('T209', {
      condId: 'T209-R02', kind: '필수', condType: 'A06', source: AUTO, affectsVerdict: true, confidence: 0.4,
      expr: { atom: 'export_usd', op: '>=', value: 1 },
    })
    const excluded: NoticeCondition[] = [
      condition('T209', { condId: 'T209-C01', source: AUTO, affectsVerdict: true, expr: { check: 'C01' } }),
      condition('T209', { condId: 'T209-F01', source: AUTO, affectsVerdict: true, expr: { flag: 'B02' } }),
      condition('T209', { condId: 'T209-I01', source: AUTO, affectsVerdict: true, expr: { intent: 'export' } }),
      condition('T209', { condId: 'T209-M01', source: '수동 보정(원문 대조)', affectsVerdict: true, expr: { atom: 'x', op: '=', value: 1 } }),
      condition('T209', { condId: 'T209-N01', source: AUTO, affectsVerdict: false, expr: { atom: 'x', op: '=', value: 1 } }),
    ]
    expect(keyConditions([...excluded, regionAtom, lowConfidence, nestedExclusion]).map((c) => c.condId)).toEqual([
      'T209-X01',
      'T209-R02',
      'T209-R01',
    ])

    // 게시 스냅숏: 자동 추출 공고의 핵심 조건은 모두 57개
    const programs = (notices as unknown as { notices: Program[] }).notices.filter((p) => p.autoExtracted)
    expect(programs.reduce((sum, p) => sum + keyConditions(p.conditions).length, 0)).toBe(57)
  })
})
