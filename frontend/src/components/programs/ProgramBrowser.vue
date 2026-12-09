<script setup lang="ts">
/**
 * 전체 공고 목록 본체: 검색, 필터, 정렬, 결과. (맞춤 추천은 RecommendationList — REVISION_04 §4.4)
 * 공고가 없으면 가짜 카드 대신 빈 상태를 보여 주고, 정렬은 이유와 함께 비활성화한다.
 * 비교 선택은 모든 화면이 공유하는 useCompareSelection으로 관리한다 (비교 영역은 전체 공고 하단).
 * 추천순은 자격 상태 → 적합도 → 마감일 → ID 순서다 (REVISION_02 §7.1).
 */
import { computed, ref, watch } from 'vue'
import { IconAdjustmentsHorizontal, IconChevronLeft, IconChevronRight, IconRefresh, IconSearch, IconX } from '@tabler/icons-vue'
import type { ProgramSort } from '@/types/program'
import { SORT_OPTIONS } from '@/constants/options'
import { useProgramFilters } from '@/composables/useProgramFilters'
import { useProgramList } from '@/composables/useProgramList'
import { useProgramEvaluations } from '@/composables/useProgramEvaluations'
import { COMPARE_FULL_MESSAGE, useCompareSelection } from '@/composables/useCompareSelection'
import { compareRecommended } from '@/lib/engine/evaluateAll'
import { compareProgramIds } from '@/lib/programQuery'
import { useToast } from '@/stores/toastStore'
import { viewEventSink } from '@/repositories/viewEventSink'
import DataValue from '@/components/common/DataValue.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import NoticeBanner from '@/components/common/NoticeBanner.vue'
import AppModal from '@/components/common/AppModal.vue'
import DisabledReason from '@/components/common/DisabledReason.vue'
import ProgramFilters from './ProgramFilters.vue'
import ProgramCard from './ProgramCard.vue'
import ProgramCardFieldGuide from './ProgramCardFieldGuide.vue'

const toast = useToast()
const selection = useCompareSelection()
const evaluation = useProgramEvaluations()
const idPrefix = 'browser-all'

const filters = useProgramFilters('recommended')
const { status, items, total, showLoading, reload, sourceConnected } = useProgramList(filters.query)
const regionFilterActive = computed(() => filters.query.value.regions.length > 0)

const keywordDraft = ref(filters.query.value.keyword ?? '')
watch(
  () => filters.query.value.keyword,
  (keyword) => {
    keywordDraft.value = keyword ?? ''
  },
)

const filtersOpen = ref(false)
/** 조회순에 쓸 조회 수가 있는지 (서버 집계 전에는 없음) */
const viewCountsReady = viewEventSink.viewCounts() !== null
const hasPrograms = computed(() => items.value.length > 0)

/** 추천순: 저장소는 ID순으로 주고, 여기서 자격·적합도·마감일로 다시 정렬한다 */
const sortedItems = computed(() => {
  if (filters.query.value.sort !== 'recommended') return items.value
  const evaluations = evaluation.evaluations.value
  return [...items.value].sort((a, b) => compareRecommended(a, b, evaluations, compareProgramIds))
})

/** 한 쪽에 공고 10개 (2026-12-04). 검색어·필터·정렬이 바뀌면 첫 쪽으로 돌아간다 */
const PAGE_SIZE = 10
const page = ref(1)
watch(
  () => JSON.stringify(filters.query.value),
  () => {
    page.value = 1
  },
)
const pageCount = computed(() => Math.max(1, Math.ceil(sortedItems.value.length / PAGE_SIZE)))
watch(pageCount, (count) => {
  if (page.value > count) page.value = count
})
const pagedItems = computed(() => sortedItems.value.slice((page.value - 1) * PAGE_SIZE, page.value * PAGE_SIZE))
/** 쪽 번호 버튼: 지금 쪽 앞뒤 2쪽씩 (최대 5개) */
const pageNumbers = computed(() => {
  const count = pageCount.value
  const start = Math.max(1, Math.min(page.value - 2, count - 4))
  const end = Math.min(count, start + 4)
  return Array.from({ length: end - start + 1 }, (_, i) => start + i)
})
function goPage(n: number) {
  page.value = Math.min(Math.max(1, n), pageCount.value)
  document.getElementById(`${idPrefix}-results-title`)?.scrollIntoView?.({ block: 'start', behavior: 'smooth' })
}

/* 비교 선택 (공통) */
function toggleCompare(id: string, checked: boolean): boolean {
  if (!checked) {
    selection.remove(id)
    return true
  }
  if (selection.add(id) === 'full') {
    toast.show(COMPARE_FULL_MESSAGE, 'warning')
    return false
  }
  return true
}

function onSortChange(event: Event) {
  filters.setSort((event.target as HTMLSelectElement).value as ProgramSort)
}

function submitSearch() {
  filters.setKeyword(keywordDraft.value)
}

const resultCountFormat = (n: number) => `${n}건`
</script>

<template>
  <div class="browser">
    <form class="browser__search surface-card" role="search" @submit.prevent="submitSearch">
      <label :for="`${idPrefix}-keyword`" class="visually-hidden">지원사업 검색어</label>
      <div class="search-field">
        <IconSearch :size="20" stroke-width="2" aria-hidden="true" class="search-field__icon" />
        <input
          :id="`${idPrefix}-keyword`"
          v-model="keywordDraft"
          type="search"
          class="form-control search-field__input"
          placeholder="사업명, 기관명, 지원 내용으로 검색"
          autocomplete="off"
        />
      </div>
      <button type="submit" class="btn btn-primary">검색</button>
      <button
        type="button"
        class="btn btn-secondary d-lg-none"
        aria-haspopup="dialog"
        :aria-expanded="filtersOpen"
        @click="filtersOpen = true"
      >
        <IconAdjustmentsHorizontal :size="18" stroke-width="2" aria-hidden="true" />
        필터<span v-if="filters.activeCount.value > 0"> {{ filters.activeCount.value }}</span>
      </button>
    </form>

    <div class="browser__layout">
      <aside class="browser__filters surface-card d-none d-lg-block" aria-label="공고 필터" data-demo-highlight="program-filters">
        <ProgramFilters
          :query="filters.query.value"
          :id-prefix="`${idPrefix}-desktop`"
          :active-count="filters.activeCount.value"
          @toggle="filters.toggle"
          @single="filters.setSingle"
          @reset="filters.reset"
        />
      </aside>

      <section class="browser__results" :aria-labelledby="`${idPrefix}-results-title`">
        <div class="results-bar surface-card">
          <div class="results-bar__top">
            <h2 :id="`${idPrefix}-results-title`" class="results-bar__title">
              검색 결과
              <span class="results-bar__count"><DataValue :value="total" :format="resultCountFormat" missing-label="건수 없음" /></span>
            </h2>
            <div class="results-bar__sort">
              <label :for="`${idPrefix}-sort`" class="results-bar__sort-label">정렬</label>
              <select
                :id="`${idPrefix}-sort`"
                class="form-select form-select-sm"
                :value="filters.query.value.sort"
                :disabled="!hasPrograms"
                :aria-describedby="!hasPrograms ? `${idPrefix}-sort-reason` : undefined"
                @change="onSortChange"
              >
                <option v-for="option in SORT_OPTIONS" :key="option.value" :value="option.value">
                  {{ option.label }}
                </option>
              </select>
            </div>
          </div>
          <DisabledReason v-if="!hasPrograms" :id="`${idPrefix}-sort-reason`">
            정렬할 공고가 없어 정렬을 사용할 수 없습니다.
          </DisabledReason>
          <p v-else-if="filters.query.value.sort === 'views' && !viewCountsReady" class="results-bar__note" role="status">
            조회순은 공고별 조회 수(최근 7일 순 방문자)로 정렬합니다. 조회 수를 모을 서버 저장소가 아직 연결되지 않아
            지금은 공고 번호 순으로 보여 드립니다.
          </p>

          <div v-if="filters.chips.value.length > 0" class="chips" aria-label="적용한 조건">
            <span class="chips__label">적용한 조건</span>
            <ul class="chips__list">
              <li v-for="chip in filters.chips.value" :key="chip.id">
                <button type="button" class="chip" :aria-label="`${chip.label} 조건 삭제`" @click="chip.remove">
                  {{ chip.label }}
                  <IconX :size="14" stroke-width="2.2" aria-hidden="true" />
                </button>
              </li>
            </ul>
            <button type="button" class="btn btn-ghost btn-sm" @click="filters.reset">
              <IconRefresh :size="16" stroke-width="2" aria-hidden="true" />
              필터 초기화
            </button>
          </div>
          <p v-if="regionFilterActive && sourceConnected" class="results-bar__note">
            전국 대상 공고도 함께 표시됩니다.
          </p>
        </div>

        <div class="browser__list" :aria-busy="status === 'loading' ? 'true' : 'false'">
          <p v-if="status === 'loading' && showLoading" class="loading-line" role="status">
            <span class="spinner-border spinner-border-sm" aria-hidden="true" />
            공고를 불러오는 중입니다.
          </p>

          <NoticeBanner v-else-if="status === 'error'" tone="danger" title="공고를 불러오지 못했습니다" alert>
            공고 API에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.
            <template #actions>
              <button type="button" class="btn btn-secondary btn-sm" @click="reload">다시 시도</button>
            </template>
          </NoticeBanner>

          <template v-else-if="status === 'ready'">
            <EmptyState
              v-if="!hasPrograms && (!sourceConnected || filters.activeCount.value === 0)"
              title="현재 등록된 지원사업 공고가 없습니다."
              :description="
                filters.activeCount.value > 0
                  ? '공고가 수집·검증되면 이곳에 표시됩니다. 지금 선택한 검색어와 필터는 공고가 등록된 후 적용됩니다.'
                  : '공고가 수집·검증되면 이곳에 표시됩니다. 검색어와 필터는 미리 설정해 볼 수 있습니다.'
              "
            >
              <ProgramCardFieldGuide />
              <template #actions>
                <RouterLink :to="{ name: 'programs-recommended' }" class="btn btn-secondary">
                  맞춤 추천 화면 보기
                </RouterLink>
              </template>
            </EmptyState>

            <EmptyState
              v-else-if="!hasPrograms"
              title="조건에 맞는 공고가 없습니다."
              description="검색어나 필터를 바꾸어 다시 찾아보세요."
            >
              <template #actions>
                <button type="button" class="btn btn-secondary" @click="filters.reset">필터 초기화</button>
              </template>
            </EmptyState>

            <ul v-else class="program-list">
              <li v-for="program in pagedItems" :key="program.id">
                <ProgramCard
                  :program="program"
                  :evaluation="evaluation.get(program.id)"
                  :as-of="evaluation.asOf"
                  :selected="selection.has(program.id)"
                  :toggle-compare="toggleCompare"
                />
              </li>
            </ul>
            <nav v-if="hasPrograms && pageCount > 1" class="program-pager" aria-label="공고 목록 쪽">
              <button type="button" class="btn btn-ghost btn-sm" :disabled="page <= 1" @click="goPage(page - 1)">
                <IconChevronLeft :size="16" stroke-width="2" aria-hidden="true" />
                이전
              </button>
              <button
                v-for="n in pageNumbers"
                :key="n"
                type="button"
                class="btn btn-sm program-pager__num"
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
              <span class="program-pager__info">{{ page }} / {{ pageCount }}쪽</span>
            </nav>
          </template>
        </div>

      </section>
    </div>

    <AppModal v-model:open="filtersOpen" title="필터" placement="bottom">
      <ProgramFilters
        :query="filters.query.value"
        :id-prefix="`${idPrefix}-mobile`"
        :active-count="filters.activeCount.value"
        @toggle="filters.toggle"
        @single="filters.setSingle"
        @reset="filters.reset"
      />
      <template #footer>
        <button type="button" class="btn btn-primary w-100" @click="filtersOpen = false">
          필터 적용하고 닫기
        </button>
      </template>
    </AppModal>
  </div>
</template>

<style scoped>
.program-pager {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: var(--space-1);
  margin-top: var(--space-4);
}

.program-pager__num {
  min-width: 36px;
}

.program-pager__info {
  margin-left: var(--space-2);
  font-size: var(--fs-sm);
  color: var(--color-text-muted);
}

.browser {
  display: flex;
  flex-direction: column;
  gap: var(--card-gap);
}

.browser__search {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  padding: var(--space-4);
}

.search-field {
  position: relative;
  flex: 1 1 260px;
}

.search-field__icon {
  position: absolute;
  top: 50%;
  left: 14px;
  transform: translateY(-50%);
  color: var(--color-muted);
  pointer-events: none;
}

.search-field__input {
  padding-left: 42px;
}

.browser__layout {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: var(--card-gap);
  align-items: start;
}

.browser__filters {
  position: sticky;
  top: calc(var(--header-height) + var(--space-5));
  padding: var(--space-5);
}

.browser__results {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  min-width: 0;
}

.results-bar {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
}

.results-bar__top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}

.results-bar__note {
  margin: var(--space-2) 0 0;
  font-size: var(--fs-xs);
  color: var(--color-text-muted);
}

.results-bar__title {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  margin: 0;
  font-size: var(--fs-lg);
}

.results-bar__count {
  font-size: var(--fs-lg);
  color: var(--color-primary-strong);
}

.results-bar__sort {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.results-bar__sort-label {
  font-size: var(--fs-sm);
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
  white-space: nowrap;
}

.results-bar__sort .form-select {
  min-height: 36px;
  min-width: 140px;
}

.results-bar :deep(.disabled-reason) {
  margin-top: 0;
}

.results-bar__note {
  margin: 0;
  font-size: var(--fs-sm);
  color: var(--color-text-muted);
}

.chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  padding-top: var(--space-3);
  border-top: 1px solid var(--color-border);
}

.chips__label {
  font-size: var(--fs-sm);
  font-weight: var(--fw-semibold);
  color: var(--color-text);
}

.chips__list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 30px;
  padding: 0 8px 0 12px;
  border: 1px solid #cfe0fd;
  border-radius: var(--radius-pill);
  background: var(--color-primary-soft);
  color: var(--color-primary-strong);
  font-size: var(--fs-sm);
  font-weight: var(--fw-semibold);
  cursor: pointer;
}

.chip:hover {
  border-color: var(--color-primary-strong);
}

.browser__list {
  min-height: 120px;
}

.loading-line {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-6);
  color: var(--color-text);
}

.program-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  margin: 0;
  padding: 0;
  list-style: none;
}

@media (max-width: 991.98px) {
  .browser__layout {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 575.98px) {
  .browser__search .btn {
    flex: 1 1 auto;
  }
  .results-bar {
    padding: var(--space-4);
  }
  .results-bar__sort {
    width: 100%;
  }
  .results-bar__sort .form-select {
    flex: 1;
  }
}
</style>
