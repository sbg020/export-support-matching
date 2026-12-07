<script setup lang="ts">
/**
 * 공고 관리 (2026-12-04). 관리자 탭 두 개 중 두 번째.
 * 구분(전체·검수 대기·게시·마감)·검색·쪽 번호는 주소 쿼리(status, q, page)와 맞물리고 실제로 동작한다. 한 쪽에 10건.
 * 열: 공고명 · 수행기관 · 신청기간 · 상태 · 수정. '수정'은 공고 정보를 대화상자로 열고, 저장은 저장소 연결 후.
 * 자동 추출 공고는 공고명 옆에 '핵심 조건 N개' 배지, 수정 대화상자에 '핵심 조건 확인'(2026-12-07, 이 화면에서만 표시).
 */
import { computed, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { IconChevronLeft, IconChevronRight, IconPencil, IconSearch } from '@tabler/icons-vue'
import PageHeader from '@/components/layout/PageHeader.vue'
import SectionCard from '@/components/common/SectionCard.vue'
import SegmentedControl from '@/components/common/SegmentedControl.vue'
import DataValue from '@/components/common/DataValue.vue'
import StatusBadge from '@/components/common/StatusBadge.vue'
import AppModal from '@/components/common/AppModal.vue'
import AdminTable from '@/components/admin/AdminTable.vue'
import StoreButton from '@/components/admin/StoreButton.vue'
import KeyConditionReview from '@/components/admin/KeyConditionReview.vue'
import type { KeyConditionDecision } from '@/lib/keyConditions'
import type { NoticeCondition } from '@/types/program'
import type { BadgeTone } from '@/components/common/types'
import {
  ADMIN_MANAGE_STATUS_LABEL,
  ADMIN_NOTICE_PAGE_SIZE,
  ADMIN_STATUS_FILTERS,
  adminManageStatus,
  adminStatusLabel,
  type AdminStatusFilter,
} from '@/constants/adminOptions'
import { formatDate } from '@/lib/display'
import { adminRepository } from '@/repositories/admin'
import type { AdminManageStatus, AdminNoticeList, AdminNoticeQuery, AdminNoticeSummary } from '@/types/admin'

const route = useRoute()
const router = useRouter()

function queryString(key: string): string | null {
  const value = route.query[key]
  return typeof value === 'string' && value !== '' ? value : null
}

function setQuery(patch: Record<string, string | undefined>) {
  const next: Record<string, string> = {}
  for (const [key, value] of Object.entries({ ...route.query, ...patch })) {
    if (typeof value === 'string' && value !== '') next[key] = value
  }
  void router.replace({ query: next, hash: route.hash })
}

const status = computed<AdminStatusFilter>({
  get: () => ADMIN_STATUS_FILTERS.find((o) => o.value === queryString('status'))?.value ?? 'all',
  set: (value) => setQuery({ status: value === 'all' ? undefined : value, page: undefined }),
})
const page = computed(() => Math.max(1, Number.parseInt(queryString('page') ?? '1', 10) || 1))
const keywordDraft = ref(queryString('q') ?? '')
watch(
  () => route.query.q,
  () => {
    keywordDraft.value = queryString('q') ?? ''
  },
)

function submitSearch() {
  setQuery({ q: keywordDraft.value.trim() || undefined, page: undefined })
}

const query = computed<AdminNoticeQuery>(() => ({
  source: null,
  status: status.value === 'all' ? null : status.value,
  keyword: queryString('q'),
  page: page.value,
}))

const list = shallowRef<AdminNoticeList>({ items: [], total: null })
/** 구분·검색 없이 센 전체 건수 ('전체 N건 중 M건') */
const allTotal = ref<number | null>(null)
watch(
  query,
  async (value) => {
    list.value = await adminRepository.listNotices(value)
  },
  { immediate: true, deep: true },
)
void adminRepository.listNotices({ source: null, status: null, keyword: null, page: 1 }).then((all) => {
  allTotal.value = all.total
})

const pageCount = computed(() =>
  list.value.total === null ? null : Math.max(1, Math.ceil(list.value.total / ADMIN_NOTICE_PAGE_SIZE)),
)
/** 쪽 번호 버튼: 지금 쪽 앞뒤 2쪽씩 (최대 5개) */
const pageNumbers = computed(() => {
  const count = pageCount.value
  if (count === null) return []
  const start = Math.max(1, Math.min(page.value - 2, count - 4))
  const end = Math.min(count, start + 4)
  return Array.from({ length: end - start + 1 }, (_, i) => start + i)
})
function goPage(n: number) {
  setQuery({ page: n <= 1 ? undefined : String(n) })
}

const countNumber = (n: number) => n.toLocaleString('ko-KR')

const day = (value: string | null) => (value ? formatDate(value.slice(0, 10)) : null)
function periodText(n: AdminNoticeSummary): string | null {
  if (n.applyStart || n.applyEnd) return `${day(n.applyStart) ?? '-'} ~ ${day(n.applyEnd) ?? '-'}`
  return n.applyPeriodNote
}

const STATUS_TONE: Record<AdminManageStatus, BadgeTone> = { pending: 'warning', published: 'success', closed: 'neutral' }
function statusBadge(n: AdminNoticeSummary): { label: string; tone: BadgeTone } {
  const manage = adminManageStatus(n)
  if (manage) return { label: ADMIN_MANAGE_STATUS_LABEL[manage], tone: STATUS_TONE[manage] }
  return { label: adminStatusLabel(n.status), tone: 'neutral' }
}

/** 수정 대화상자 */
const editing = ref<AdminNoticeSummary | null>(null)
const editOpen = computed({
  get: () => editing.value !== null,
  set: (open: boolean) => {
    if (!open) editing.value = null
  },
})
const draft = ref({ title: '', agency: '', applyStart: '', applyEnd: '' })
/** 핵심 조건 확인: 연 공고의 조건과, 조건별로 고른 결과 (저장소가 없어 이 화면에서만 유지) */
const editConditions = shallowRef<NoticeCondition[]>([])
const decisions = ref<Record<string, KeyConditionDecision>>({})
function decide(condId: string, decision: KeyConditionDecision | null) {
  const next = { ...decisions.value }
  if (decision) next[condId] = decision
  else delete next[condId]
  decisions.value = next
}
function openEdit(n: AdminNoticeSummary) {
  editing.value = n
  editConditions.value = []
  void adminRepository.getNoticeConditions(n.id).then((conditions) => {
    if (editing.value?.id === n.id) editConditions.value = conditions
  })
  draft.value = {
    title: n.title ?? '',
    agency: n.agency ?? n.ministry ?? '',
    applyStart: n.applyStart?.slice(0, 10) ?? '',
    applyEnd: n.applyEnd?.slice(0, 10) ?? '',
  }
}
</script>

<template>
  <div class="page">
    <PageHeader title="공고 관리" />

    <SectionCard title="공고 목록" heading-id="notices-list-title">
      <template #actions>
        <p class="list-count" role="status">
          전체 <DataValue :value="allTotal" :format="countNumber" />건 중
          <DataValue :value="list.total" :format="countNumber" />건
        </p>
      </template>

      <div class="filters">
        <SegmentedControl v-model="status" :options="ADMIN_STATUS_FILTERS" label="공고 구분" />
        <form class="filters__search" role="search" @submit.prevent="submitSearch">
          <label for="notices-keyword" class="visually-hidden">공고명 또는 기관 검색</label>
          <input
            id="notices-keyword"
            v-model="keywordDraft"
            type="search"
            class="form-control"
            placeholder="공고명, 기관"
            autocomplete="off"
          />
          <button type="submit" class="btn btn-primary">
            <IconSearch :size="18" stroke-width="2" aria-hidden="true" />
            검색
          </button>
        </form>
      </div>

      <AdminTable
        label="공고 목록"
        :columns="['공고명', '수행기관', '신청기간', '상태', '수정']"
        :row-count="list.items.length"
        empty-title="표시할 공고가 없습니다."
        empty-description="구분이나 검색어를 바꿔 보세요."
      >
        <tr v-for="notice in list.items" :key="notice.id">
          <th scope="row" class="col-title">
            <DataValue :value="notice.title" missing-label="공고명 없음" />
            <StatusBadge
              v-if="notice.autoExtracted && notice.keyConditionCount !== null"
              :label="`핵심 조건 ${notice.keyConditionCount}개`"
              size="sm"
              class="ms-2"
            />
          </th>
          <td><DataValue :value="notice.agency ?? notice.ministry" /></td>
          <td class="col-period"><DataValue :value="periodText(notice)" /></td>
          <td><StatusBadge v-bind="statusBadge(notice)" size="sm" /></td>
          <td>
            <button
              type="button"
              class="btn btn-ghost btn-sm"
              :aria-label="`${notice.title ?? '공고명 없음'} 수정`"
              @click="openEdit(notice)"
            >
              <IconPencil :size="16" stroke-width="2" aria-hidden="true" />
              수정
            </button>
          </td>
        </tr>
      </AdminTable>

      <nav v-if="pageCount !== null && pageCount > 1" class="pager" aria-label="공고 목록 쪽">
        <button type="button" class="btn btn-ghost btn-sm" :disabled="page <= 1" @click="goPage(page - 1)">
          <IconChevronLeft :size="16" stroke-width="2" aria-hidden="true" />
          이전
        </button>
        <button
          v-for="n in pageNumbers"
          :key="n"
          type="button"
          class="btn btn-sm pager__num"
          :class="n === page ? 'btn-primary' : 'btn-ghost'"
          :aria-current="n === page ? 'page' : undefined"
          :aria-label="`${n}쪽`"
          @click="goPage(n)"
        >
          {{ n }}
        </button>
        <button type="button" class="btn btn-ghost btn-sm" :disabled="page >= pageCount" @click="goPage(page + 1)">
          다음
          <IconChevronRight :size="16" stroke-width="2" aria-hidden="true" />
        </button>
        <span class="pager__info">{{ page }} / {{ pageCount }}쪽</span>
      </nav>
    </SectionCard>

    <AppModal v-model:open="editOpen" title="공고 수정" description="공고 정보를 고친 뒤 저장합니다." size="lg">
      <form v-if="editing" class="edit-form" @submit.prevent>
        <div>
          <label for="edit-title" class="form-label">공고명</label>
          <input id="edit-title" v-model="draft.title" class="form-control" type="text" />
        </div>
        <div>
          <label for="edit-agency" class="form-label">수행기관</label>
          <input id="edit-agency" v-model="draft.agency" class="form-control" type="text" />
        </div>
        <div class="edit-form__row">
          <div>
            <label for="edit-start" class="form-label">신청 시작일</label>
            <input id="edit-start" v-model="draft.applyStart" class="form-control" type="date" />
          </div>
          <div>
            <label for="edit-end" class="form-label">신청 마감일</label>
            <input id="edit-end" v-model="draft.applyEnd" class="form-control" type="date" />
          </div>
        </div>
        <p class="edit-form__status">상태: <StatusBadge v-bind="statusBadge(editing)" size="sm" /></p>
      </form>
      <KeyConditionReview v-if="editing" :conditions="editConditions" :decisions="decisions" class="mt-4" @decide="decide" />
      <template #footer>
        <button type="button" class="btn btn-secondary" @click="editOpen = false">닫기</button>
        <StoreButton label="저장" variant="primary" quiet-reason />
      </template>
    </AppModal>
  </div>
</template>

<style scoped>
.list-count {
  margin: 0;
  font-size: var(--fs-sm);
  color: var(--color-text);
}

.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3);
  margin-bottom: var(--space-4);
}

.filters :deep(.segmented) {
  overflow-x: auto;
  max-width: 100%;
}

.filters__search {
  display: flex;
  gap: var(--space-2);
  flex: 1 1 260px;
}

.col-title {
  min-width: 240px;
}

.col-period {
  white-space: nowrap;
}

.pager {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: var(--space-1);
  margin-top: var(--space-4);
}

.pager__num {
  min-width: 36px;
}

.pager__info {
  margin-left: var(--space-2);
  font-size: var(--fs-sm);
  color: var(--color-text-muted);
}

.edit-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.edit-form__row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-3);
}

.edit-form__status {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
}
</style>
