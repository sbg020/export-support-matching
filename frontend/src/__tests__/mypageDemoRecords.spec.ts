/*
 * 시연 계정(TEST·이퓨쳐) 나의 사업 관리·서류함 기록: 게시된 실제 공고만 쓰고, 화면에 '-'가 남지 않도록 값이 채워져 있다
 */
import { describe, expect, it } from 'vitest'
import { evaluateAll } from '@/lib/engine/evaluateAll'
import { createEfutureCommonChecks, createEfutureProfile } from '@/data/efutureAccountProfile'
import { createEfutureDocuments, createEfutureRecords } from '@/data/efutureAccountRecords'
import { createTestAccountDocuments, createTestAccountRecords } from '@/data/testAccountRecords'
import { DOCUMENT_TYPE_OPTIONS } from '@/constants/options'
import { isDeadlineSoon, isOpenOn, savedProgramStats } from '@/lib/savedProgramStats'
import snapshot from '@/data/published/notices.json'
import type { Program } from '@/types/program'
import type { ApplicationRecord, DocumentRecord } from '@/types/tracking'

const programs = snapshot.notices as unknown as Program[]
const byId = new Map(programs.map((p) => [p.id, p]))
const asOf = snapshot.meta.asOf

const accounts: [string, ApplicationRecord[], DocumentRecord[]][] = [
  ['TEST', createTestAccountRecords(), createTestAccountDocuments()],
  ['이퓨쳐', createEfutureRecords(), createEfutureDocuments()],
]

describe.each(accounts)('%s 계정 시연 기록', (_name, records, documents) => {
  it('기록은 모두 게시된 실제 공고이고 메모가 있으며, 관심·준비 중·신청 이후가 모두 있다', () => {
    for (const r of records) {
      expect(byId.has(r.programId)).toBe(true)
      expect(r.memo?.trim()).toBeTruthy()
    }
    for (const status of ['interested', 'preparing', 'applied'] as const) {
      expect(records.some((r) => r.status === status)).toBe(true)
    }
  })

  it('기록 날짜는 접수 시작 이후, 데이터 기준일 이전', () => {
    for (const r of records) {
      const start = byId.get(r.programId)!.applyStart ?? '0000-00-00'
      for (const h of r.history) {
        expect(h.changedAt.slice(0, 10) <= asOf).toBe(true)
        expect(h.changedAt.slice(0, 10) >= start).toBe(true)
      }
    }
  })

  it('준비 중 공고는 제출 서류와 마감일이 있어 준비도·남은 서류·가까운 마감을 계산할 수 있다', () => {
    for (const r of records.filter((x) => x.status === 'preparing')) {
      const p = byId.get(r.programId)!
      expect(p.applyEnd).toBeTruthy()
      const ids = new Set((p.requiredDocs ?? []).map((d) => d.id))
      expect(r.checklist.length).toBeGreaterThan(0)
      for (const c of r.checklist) expect(ids.has(c.requiredDocumentId)).toBe(true)
    }
    const plan = records.find((r) => r.businessPlanDocumentId)
    const planDoc = documents.find((d) => d.id === plan?.businessPlanDocumentId)
    expect(planDoc?.uploadedAt).toBeTruthy()
  })

  it('서류함: 서류 유형 14개를 모두 채우고, 서류마다 유효기간·연결 사업·메모가 있다', () => {
    const types = new Set(documents.map((d) => d.type))
    for (const option of DOCUMENT_TYPE_OPTIONS) expect(types.has(option.value)).toBe(true)
    for (const d of documents) {
      expect(d.expiresAt).toBeTruthy()
      expect(d.note?.trim()).toBeTruthy()
      expect(d.linkedProgramIds.length).toBeGreaterThan(0)
      for (const id of d.linkedProgramIds) expect(byId.has(id)).toBe(true)
    }
    // 발급일이 없으면 미보유(발급 전)뿐이다
    expect(documents.filter((d) => !d.issuedOn && d.status !== 'missing')).toEqual([])
  })
})

describe('관심 탭 요약 숫자', () => {
  it('이퓨쳐 관심 3건: 접수 중 2 · 마감 임박 1 · 신청 가능 2', () => {
    const set = evaluateAll(programs, createEfutureProfile(), {
      asOf,
      selfChecks: { common: createEfutureCommonChecks(), programs: {} },
    })
    const saved = createEfutureRecords()
      .filter((r) => r.status === 'interested')
      .map((r) => byId.get(r.programId)!)
    expect(savedProgramStats(saved, asOf, (id) => set.byId.get(id)?.tab?.tab === 'eligible')).toEqual({
      open: 2,
      deadlineSoon: 1,
      eligible: 2,
    })
  })

  it('마감 지난 공고·접수 전 공고는 접수 중이 아니고, 마감 임박은 14일 안', () => {
    const base = programs[0]!
    expect(isOpenOn({ ...base, receptionStatus: 'closed', applyEnd: null, applyStart: null }, '2026-10-20')).toBe(false)
    expect(isOpenOn({ ...base, receptionStatus: null, applyStart: null, applyEnd: '2026-10-19' }, '2026-10-20')).toBe(false)
    expect(isOpenOn({ ...base, receptionStatus: null, applyStart: '2026-10-21', applyEnd: '2026-11-01' }, '2026-10-20')).toBe(false)
    expect(isOpenOn({ ...base, receptionStatus: null, applyStart: null, applyEnd: '2026-10-20' }, '2026-10-20')).toBe(true)
    expect(isOpenOn({ ...base, receptionStatus: null, applyStart: null, applyEnd: null }, '2026-10-20')).toBe(false)
    expect(isDeadlineSoon({ ...base, applyEnd: '2026-11-03' }, '2026-10-20')).toBe(true)
    expect(isDeadlineSoon({ ...base, applyEnd: '2026-11-04' }, '2026-10-20')).toBe(false)
  })
})
