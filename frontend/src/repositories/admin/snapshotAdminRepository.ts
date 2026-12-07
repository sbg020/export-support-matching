/*
 * 관리자 화면용 읽기 전용 저장소 (REVISION_05). 서버 DB가 없는 배포 환경에서 쓴다.
 * - 게시 공고: src/data/published/notices.json, 검수 대기·텍스트 추출 불가: admin-review.json
 * - 운영 확인용 검수 대기 5건: admin-review-trial.json (게시 공고 사본, 사용자 화면에는 쓰지 않는다)
 * - 기업마당 수집: bizinfo-collection.json (기업마당 지원사업정보 API 수출 분야 응답을 한 번 받아 둔 것. 키는 들어 있지 않다)
 *   (backend `export_public_snapshot`이 만든다. 공고 원문과 추출 조건만 있고 사용자 정보는 없다)
 * - 쓰기(승인·반려·일괄 게시·수집·업로드 반영 등)는 저장소가 없어 막는다. canWrite = false.
 *   일괄 게시·적재는 로컬에서 관리 명령(publish_auto_extracted, ingest_notice_folder)으로 하고 스냅샷을 다시 만든다.
 */
import type { IsoDate } from '@/types/common'
import type { NoticeCondition, Program } from '@/types/program'
import type {
  AdminDashboard,
  BizinfoCollection,
  CollectionRun,
  AdminNoticeList,
  AdminNoticeQuery,
  AdminNoticeSource,
  AdminNoticeStatus,
  AdminNoticeSummary,
  ReviewItem,
} from '@/types/admin'
import { EmptyAdminRepository } from './emptyAdminRepository'
import { ADMIN_NOTICE_PAGE_SIZE, adminManageStatus } from '@/constants/adminOptions'
import { keyConditions } from '@/lib/keyConditions'
import { PUBLISHED_AS_OF, loadPublishedSnapshot } from '../publishedProgramRepository'


export interface AdminReviewEntry {
  notice: Program & { conditions?: NoticeCondition[] }
  status: 'pending-review' | 'text-failed'
  fileName: string
  reason: string | null
  pages: string[]
}

interface AdminReviewSnapshot {
  meta: { asOf: IsoDate; counts: { pending: number; textFailed: number } }
  items: AdminReviewEntry[]
}

let reviewCache: Promise<AdminReviewSnapshot> | null = null
/**
 * 검수 대기 = 스냅샷(admin-review.json, backend가 만든다) + 운영 확인용 검수 대기(admin-review-trial.json).
 * 운영 확인용은 게시 공고에서 무작위로 고른 5건의 사본(ID 앞에 'RV-')이며 관리자 화면에서만 읽는다.
 */
export function loadAdminReview(): Promise<AdminReviewSnapshot> {
  reviewCache ??= Promise.all([
    import('@/data/published/admin-review.json').then((m) => m.default as unknown as AdminReviewSnapshot),
    import('@/data/published/admin-review-trial.json').then((m) => m.default as unknown as { items: AdminReviewEntry[] }),
  ]).then(([base, trial]) => {
    const trialPending = trial.items.filter((r) => r.status === 'pending-review').length
    return {
      meta: { ...base.meta, counts: { ...base.meta.counts, pending: base.meta.counts.pending + trialPending } },
      items: [...trial.items, ...base.items],
    }
  })
  return reviewCache
}

let bizinfoCache: Promise<BizinfoCollection> | null = null
export function loadBizinfoCollection(): Promise<BizinfoCollection> {
  bizinfoCache ??= import('@/data/published/bizinfo-collection.json').then((m) => m.default as unknown as BizinfoCollection)
  return bizinfoCache
}

/** 받아 둔 기업마당 응답 한 번을 수집 로그 한 줄로 */
export function bizinfoRun(collection: BizinfoCollection): CollectionRun {
  return {
    id: `bizinfo-${collection.meta.fetchedAt}`,
    trigger: 'manual',
    startedAt: collection.meta.fetchedAt,
    finishedAt: collection.meta.fetchedAt,
    fetched: collection.meta.fetched,
    exportMatched: collection.meta.stored,
    revised: null,
    errors: [],
  }
}

const SOURCES: AdminNoticeSource[] = ['bizinfo', 'kotra', 'kita', 'answer-set', 'folder']

function sourceOf(p: Program): AdminNoticeSource {
  return SOURCES.find((v) => v === p.publishSource) ?? 'folder'
}

/**
 * 관리자 '공고 관리' 1쪽 공고의 신청기간 표시값 (2026-12-07 사용자 요청: 형식을 맞춘 임의 날짜).
 * 관리자 목록·수정 창에만 쓴다. 사용자 화면·판정·접수 상태는 스냅숏 원래 값을 그대로 쓴다.
 */
const ADMIN_DISPLAY_PERIODS: Record<string, { applyStart: string; applyEnd: string }> = {
  N003: { applyStart: '2026-10-01', applyEnd: '2026-12-31' },
  N013: { applyStart: '2026-09-15', applyEnd: '2026-12-15' },
  N032: { applyStart: '2026-10-20', applyEnd: '2026-11-20' },
  N048: { applyStart: '2026-10-06', applyEnd: '2026-11-30' },
  N049: { applyStart: '2026-10-13', applyEnd: '2026-11-27' },
  N052: { applyStart: '2026-10-12', applyEnd: '2026-11-06' },
  N058: { applyStart: '2026-10-08', applyEnd: '2026-10-30' },
  N064: { applyStart: '2026-10-19', applyEnd: '2026-11-18' },
  N089: { applyStart: '2026-10-02', applyEnd: '2026-12-18' },
  N092: { applyStart: '2026-10-14', applyEnd: '2026-11-13' },
}

function summary(p: Program, status: AdminNoticeStatus): AdminNoticeSummary {
  return {
    id: p.id,
    title: p.title ?? null,
    source: sourceOf(p),
    sourceRef: p.sourceFile ?? null,
    status,
    receptionStatus: p.receptionStatus ?? null,
    ministry: p.ministry ?? null,
    autoExtracted: p.autoExtracted === true,
    keyConditionCount: p.autoExtracted === true ? keyConditions(p.conditions).length : null,
    agency: p.agency ?? null,
    applyStart: ADMIN_DISPLAY_PERIODS[p.id]?.applyStart ?? p.applyStart ?? null,
    applyEnd: ADMIN_DISPLAY_PERIODS[p.id]?.applyEnd ?? p.applyEnd ?? null,
    applyPeriodNote: p.applyPeriodNote ?? null,
    version: 1,
    collectedAt: PUBLISHED_AS_OF,
    reviewedAt: status === 'published' && !p.autoExtracted ? PUBLISHED_AS_OF : null,
    reviewedBy: (p.review as { reviewer?: string | null } | null | undefined)?.reviewer ?? null,
  }
}

function daysBetween(a: IsoDate, b: IsoDate): number {
  return Math.round((Date.parse(b) - Date.parse(a)) / 86_400_000)
}

export class SnapshotAdminRepository extends EmptyAdminRepository {
  private async allSummaries(): Promise<AdminNoticeSummary[]> {
    const [published, review] = await Promise.all([loadPublishedSnapshot(), loadAdminReview()])
    const pub = (published.notices as unknown as Program[]).map((p) => summary(p, 'published'))
    const rev = review.items.map((r) => summary({ ...r.notice, title: r.notice.title ?? r.fileName } as Program, r.status))
    return [...pub, ...rev]
  }

  override async getDashboard(): Promise<AdminDashboard> {
    const [published, review] = await Promise.all([loadPublishedSnapshot(), loadAdminReview()])
    const notices = published.notices as unknown as Program[]
    const closingSoon = notices.filter((p) => {
      if (!p.applyEnd) return false
      const d = daysBetween(PUBLISHED_AS_OF, p.applyEnd.slice(0, 10))
      return d >= 0 && d <= 7
    }).length
    return {
      asOf: PUBLISHED_AS_OF,
      todayCollected: null,
      pendingReview: review.meta.counts.pending,
      oldestPendingCollectedAt: null,
      closingSoon,
      collectionErrors: review.meta.counts.textFailed,
      pipeline: {
        collected: notices.length + review.items.length,
        stored: notices.length + review.items.length,
        extracting: 0,
        pendingReview: review.meta.counts.pending,
        published: notices.length,
      },
    }
  }

  override async getBizinfoCollection(): Promise<BizinfoCollection | null> {
    return loadBizinfoCollection()
  }

  override async listCollectionRuns(): Promise<CollectionRun[]> {
    return [bizinfoRun(await loadBizinfoCollection())]
  }

  override async listReviewQueue(): Promise<AdminNoticeSummary[]> {
    const review = await loadAdminReview()
    return review.items.filter((r) => r.status === 'pending-review').map((r) => summary(r.notice as Program, 'pending-review'))
  }

  override async getReviewItem(id = ''): Promise<ReviewItem | null> {
    const review = await loadAdminReview()
    const entry = review.items.find((r) => r.notice.id === id)
    if (!entry) return null
    const p = entry.notice as Program
    // confidence가 낮은 조건을 위쪽에 (기본 0.6 미만)
    const conditions = [...(entry.notice.conditions ?? [])].sort((a, b) => (a.confidence ?? 1) - (b.confidence ?? 1))
    const low = conditions.filter((c) => (c.confidence ?? 1) < 0.6).length
    return {
      notice: summary(p, entry.status),
      ministry: p.ministry ?? null,
      checkPoint:
        entry.status === 'text-failed'
          ? `텍스트 추출 불가: ${entry.reason ?? '-'}`
          : `자동 추출 조건 ${conditions.length}개 · confidence 0.6 미만 ${low}개`,
      sourceUrl: p.sourceUrl ?? null,
      pages: entry.pages.map((text, i) => ({ page: i + 1, text })),
      extractions: conditions.map((c) => ({
        key: 'manual_check',
        label: `${c.kind} · ${c.condType}${c.confidence !== null ? ` · confidence ${c.confidence}` : ''}`,
        value: c.exprText || JSON.stringify(c.expr),
        certainty: c.certainty === '명확' ? 'clear' : 'ambiguous',
        evidence: c.page ? { page: c.page, start: 0, end: 0 } : null,
        commonCheckKey: null,
      })),
      labels: { supportCategories: p.supportCategories ?? [], targetExportStages: [], summaryEasy: p.summaryEasy ?? null },
      memo: null,
    }
  }

  override async getNoticeConditions(id: string): Promise<NoticeCondition[]> {
    const [published, review] = await Promise.all([loadPublishedSnapshot(), loadAdminReview()])
    const notice =
      (published.notices as unknown as Program[]).find((p) => p.id === id) ?? review.items.find((r) => r.notice.id === id)?.notice
    return notice?.conditions ?? []
  }

  override async listNotices(query: AdminNoticeQuery = { source: null, status: null, keyword: null, page: 1 }): Promise<AdminNoticeList> {
    let items = await this.allSummaries()
    if (query.source) items = items.filter((n) => n.source === query.source)
    if (query.status) items = items.filter((n) => adminManageStatus(n) === query.status)
    const keyword = query.keyword?.trim()
    if (keyword)
      items = items.filter((n) =>
        [n.title, n.agency, n.ministry, n.sourceRef].some((text) => (text ?? '').includes(keyword)),
      )
    const start = (Math.max(1, query.page) - 1) * ADMIN_NOTICE_PAGE_SIZE
    return { items: items.slice(start, start + ADMIN_NOTICE_PAGE_SIZE), total: items.length }
  }
}
