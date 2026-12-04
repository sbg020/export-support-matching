/*
 * 관리자 공고 관리 (2026-12-04): 구분(검수 대기·게시·마감), 한 쪽 10건, 수행기관·신청기간 열 값
 */
import { describe, expect, it } from 'vitest'
import { SnapshotAdminRepository } from '@/repositories/admin'
import { ADMIN_NOTICE_PAGE_SIZE, adminManageStatus } from '@/constants/adminOptions'
import type { AdminManageStatus } from '@/types/admin'

describe('공고 관리 목록 (스냅샷 저장소)', () => {
  it('구분: 검수 대기 + 게시 + 마감 = 전체, 한 쪽 10건, 각 구분의 공고는 그 구분 상태다', async () => {
    const repo = new SnapshotAdminRepository()
    const all = await repo.listNotices({ source: null, status: null, keyword: null, page: 1 })
    expect(ADMIN_NOTICE_PAGE_SIZE).toBe(10)
    expect(all.items).toHaveLength(10)
    const totals: Record<AdminManageStatus, number> = { pending: 0, published: 0, closed: 0 }
    for (const status of ['pending', 'published', 'closed'] as const) {
      const list = await repo.listNotices({ source: null, status, keyword: null, page: 1 })
      totals[status] = list.total ?? 0
      expect(list.items.every((n) => adminManageStatus(n) === status)).toBe(true)
    }
    expect(totals.pending + totals.published + totals.closed).toBe(all.total)
    expect(totals.pending).toBeGreaterThan(0)
    expect(totals.closed).toBeGreaterThan(0)

    const last = Math.ceil((all.total ?? 0) / 10)
    const lastPage = await repo.listNotices({ source: null, status: null, keyword: null, page: last })
    expect(lastPage.items.length).toBe((all.total ?? 0) - (last - 1) * 10)
  })

  it('수행기관 이름으로도 검색된다', async () => {
    const repo = new SnapshotAdminRepository()
    const first = (await repo.listNotices({ source: null, status: null, keyword: null, page: 1 })).items.find((n) => n.agency)
    const found = await repo.listNotices({ source: null, status: null, keyword: first!.agency, page: 1 })
    expect(found.total).toBeGreaterThan(0)
    expect(found.items.every((n) => [n.title, n.agency, n.ministry, n.sourceRef].some((t) => (t ?? '').includes(first!.agency!)))).toBe(true)
  })

  it('구분 규칙: 텍스트 추출 불가는 검수 대기, 게시 중지는 어느 구분에도 넣지 않는다', () => {
    expect(adminManageStatus({ status: 'text-failed', receptionStatus: null })).toBe('pending')
    expect(adminManageStatus({ status: 'published', receptionStatus: 'closed' })).toBe('closed')
    expect(adminManageStatus({ status: 'published', receptionStatus: null })).toBe('published')
    expect(adminManageStatus({ status: 'suspended', receptionStatus: 'open' })).toBeNull()
  })
})
