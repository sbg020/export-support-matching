<script setup lang="ts">
/**
 * 공고 비교 (기업 맞춤 지원사업 > 공고 비교 화면).
 * 담은 공고가 없으면 빈 상태 안내와 '맞춤 공고 보러 가기' 버튼만 보여 준다. 비교 표의 행 구성과 기능은 그대로다.
 * 선택은 useCompareSelection 하나로 관리하며, 이 화면에서는 URL 쿼리 compare 와 동기화한다.
 * 선택한 공고가 없으면 열 제목부터 값까지 '-'인 빈 비교 표를 보여 준다. 어떤 공고가 더 좋다고 판단하지 않는다.
 * 기회비용은 데이터 기준일로, 자격 판정은 직접 확인 답(esm.selfChecks.v1)을 반영해 계산한다 (§8.4.2).
 * 구성 (2026-11-22): 한눈에 보기 카드 → 차이 나는 항목 표(기본) / 모든 항목 → 모두 같음 한 줄 · 원문에 정보 없음 칩 → 참고.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { IconArrowRight, IconFileDownload, IconLayoutColumns, IconLayoutGrid, IconTable, IconX } from '@tabler/icons-vue'
import NoticeBanner from '@/components/common/NoticeBanner.vue'
import SegmentedControl from '@/components/common/SegmentedControl.vue'
import DisabledReason from '@/components/common/DisabledReason.vue'
import CompareTable from '@/components/programs/CompareTable.vue'
import CompareSummaryCards from '@/components/programs/CompareSummaryCards.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import DataValue from '@/components/common/DataValue.vue'
import { compareCellText, type CompareContext, type CompareRowKey, type CompareSlot } from '@/components/programs/compareRows'
import { isSourceConnected, programRepository } from '@/repositories'
import { useProfileStore } from '@/stores/profileStore'
import { MAX_COMPARE, parseCompareQuery, useCompareSelection } from '@/composables/useCompareSelection'
import { useProgramEvaluations } from '@/composables/useProgramEvaluations'
import { programTitleText } from '@/lib/programDisplay'
import { downloadComparePdf } from '@/lib/comparePdf'
import { useToast } from '@/stores/toastStore'
import type { Program } from '@/types/program'
import type { LoadStatus } from '@/composables/useProgramList'

const route = useRoute()
const router = useRouter()
const store = useProfileStore()
const selection = useCompareSelection()
const evaluation = useProgramEvaluations()

/* ── 선택 ↔ URL 쿼리 동기화 (히스토리를 쌓지 않음) ── */
function sameList(a: readonly string[], b: readonly string[]) {
  return a.length === b.length && a.every((id, i) => id === b[i])
}

function syncQueryFromSelection() {
  const ids = selection.ids.value
  if (sameList(parseCompareQuery(route.query.compare), ids)) return
  void router.replace({
    query: { ...route.query, compare: ids.length > 0 ? ids.join(',') : undefined },
    hash: route.hash,
  })
}

watch(
  () => route.query.compare,
  (value) => {
    if (value !== undefined) selection.setAll(parseCompareQuery(value))
  },
  { immediate: true },
)
watch(selection.ids, syncQueryFromSelection)

/* ── 공고 불러오기 ── */
const programs = ref<Program[]>([])
const status = ref<LoadStatus>('loading')

async function load() {
  status.value = 'loading'
  try {
    const ids = selection.ids.value
    programs.value = ids.length > 0 ? await programRepository.getByIds([...ids]) : []
    status.value = 'ready'
  } catch {
    programs.value = []
    status.value = 'error'
  }
}
watch(selection.ids, load, { immediate: true })

const programById = computed(() => new Map(programs.value.map((p) => [p.id, p])))
/** 선택 순서대로 조회된 공고 */
const selectedPrograms = computed(() =>
  selection.ids.value.map((id) => programById.value.get(id)).filter((p): p is Program => p !== undefined),
)
const chips = computed(() =>
  selection.ids.value.map((id) => {
    const program = programById.value.get(id)
    return {
      id,
      label: programTitleText(program ?? null) ?? (status.value === 'ready' ? '찾을 수 없는 공고' : id),
      missing: !program && status.value === 'ready',
    }
  }),
)
const noProgramSource = !isSourceConnected(programRepository.source)

/* ── 비교 표 (기존 비교 화면 로직) ── */
type SlotCount = '2' | '3' | '4'
const slotCount = ref<SlotCount>('2')
watch(
  selectedPrograms,
  (list) => {
    if (list.length > Number(slotCount.value)) slotCount.value = String(Math.min(MAX_COMPARE, list.length)) as SlotCount
  },
  { immediate: true },
)

const slots = computed<CompareSlot[]>(() =>
  Array.from({ length: Number(slotCount.value) }, (_, index) => {
    const program = selectedPrograms.value[index] ?? null
    const result = program ? evaluation.get(program.id) : undefined
    return {
      index,
      program,
      eligibility: result?.eligibility ?? null,
      fit: result?.fit ?? null,
      opportunity: result?.opportunity ?? null,
    }
  }),
)

const view = ref<'table' | 'cards'>('table')
/** 표에 보일 행: 차이 나는 항목만(기본) / 모든 항목 */
const rowMode = ref<'diff' | 'all'>('diff')

const compareContext = computed<CompareContext>(() => ({ asOf: evaluation.asOf, profile: store.state.profile }))
function valueOf(key: CompareRowKey, slot: CompareSlot): string | null {
  return compareCellText(key, slot, compareContext.value)
}

/* 중복수혜·유사사업 요약 (원문 근거만, 판정하지 않음) */
const duplicateSummary = computed(() => {
  const withNotes = selectedPrograms.value.filter((p) => p.duplicateSupportNotes && p.duplicateSupportNotes.length > 0)
  return withNotes.length > 0 ? `${withNotes.length}개 공고에 원문 근거 문장 있음 (표의 '중복수혜·유사사업' 행)` : null
})
const relatedSummary = computed(() => {
  const ids = new Set(selection.ids.value)
  const pairs = selectedPrograms.value.filter((p) => (p.relatedProgramIds ?? []).some((id) => ids.has(id)))
  return pairs.length > 0 ? pairs.map((p) => programTitleText(p) ?? p.id).join(', ') : null
})
const checksSummary = computed(() => {
  const counts = slots.value.map((slot) => slot.eligibility?.needsCheckCount ?? null).filter((n): n is number => n !== null)
  return counts.length > 0 ? `확인 필요 조건 합계 ${counts.reduce((a, b) => a + b, 0)}개` : null
})

const slotOptions = [
  { value: '2' as const, label: '2개' },
  { value: '3' as const, label: '3개' },
  { value: '4' as const, label: '4개' },
]
const rowModeOptions = [
  { value: 'diff' as const, label: '차이 나는 항목만' },
  { value: 'all' as const, label: '모든 항목' },
]
const viewOptions = [
  { value: 'table' as const, label: '표 보기', icon: IconTable },
  { value: 'cards' as const, label: '카드 보기', icon: IconLayoutGrid },
]

/* ── 비교 결과 저장 (PDF 다운로드) ── */
const sectionRef = ref<HTMLElement | null>(null)
const saving = ref(false)
const toast = useToast()
const canSave = computed(() => selectedPrograms.value.length >= 2)
async function savePdf() {
  if (!canSave.value || saving.value || !sectionRef.value) return
  saving.value = true
  try {
    await downloadComparePdf(sectionRef.value)
    toast.show('비교 결과를 PDF로 저장했습니다.', 'success')
  } catch {
    toast.show('PDF를 만들지 못했습니다. 잠시 후 다시 시도해 주세요.', 'warning')
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  if (typeof window.matchMedia === 'function' && window.matchMedia('(max-width: 767.98px)').matches) view.value = 'cards'
  syncQueryFromSelection()
})
</script>

<template>
  <section id="compare" ref="sectionRef" class="compare-section surface-card" aria-labelledby="compare-title">
    <header class="compare-section__header">
      <div>
        <h2 id="compare-title" class="compare-section__title" tabindex="-1">
          <IconLayoutColumns :size="20" stroke-width="2" aria-hidden="true" />
          공고 비교
        </h2>
        <p class="compare-section__count">
          선택한 공고 <strong>{{ selection.count.value }}</strong>/{{ MAX_COMPARE }}
        </p>
      </div>
      <RouterLink :to="{ name: 'programs-recommended' }" class="btn btn-outline-primary" data-pdf-ignore>
        맞춤 공고 보러 가기
        <IconArrowRight :size="18" stroke-width="2" aria-hidden="true" />
      </RouterLink>
    </header>

    <div class="compare-section__selection">
      <!-- PDF에서는 빼고(공고 이름은 한눈에 보기 카드에 있다) 화면에서만 보인다 -->
      <ul v-if="chips.length > 0" class="compare-chips" aria-label="선택한 공고" data-pdf-ignore>
        <li v-for="chip in chips" :key="chip.id" class="compare-chip" :class="{ 'is-missing': chip.missing }">
          <span>
            {{ chip.label }}
            <span v-if="chip.missing" class="compare-chip__id">({{ chip.id }})</span>
          </span>
          <button
            type="button"
            class="compare-chip__remove"
            data-pdf-ignore
            :aria-label="`${chip.missing ? '찾을 수 없는 공고 ' + chip.id : chip.label} 비교에서 빼기`"
            @click="selection.remove(chip.id)"
          >
            <IconX :size="14" stroke-width="2.2" aria-hidden="true" />
          </button>
        </li>
        <li>
          <button type="button" class="btn btn-ghost btn-sm" data-pdf-ignore @click="selection.clear()">모두 지우기</button>
        </li>
      </ul>
      <EmptyState
        v-else
        :icon="IconLayoutColumns"
        title="비교할 공고를 담아 주세요"
        :description="
          noProgramSource
            ? '현재 등록된 공고가 없어 비교할 공고를 선택할 수 없습니다.'
            : '맞춤 공고나 전체 공고에서 \'비교에 추가\'를 눌러 공고를 2~4개 고르면 이곳에서 나란히 비교합니다.'
        "
        :level="3"
      />
    </div>

    <div v-if="chips.length > 0" id="compare-content" class="compare-section__content">
      <NoticeBanner v-if="status === 'error'" tone="danger" title="공고를 불러오지 못했습니다" alert>
        공고 API에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.
      </NoticeBanner>
      <p v-if="selectedPrograms.length < 2" class="compare-section__min" role="status">
        비교하려면 공고를 2개 이상 선택하세요.
      </p>

      <div class="compare-controls" data-pdf-ignore>
        <div class="compare-controls__group">
          <span class="compare-controls__label">비교 칸 수</span>
          <SegmentedControl v-model="slotCount" :options="slotOptions" label="비교 칸 수" />
        </div>
        <div class="compare-controls__group">
          <span class="compare-controls__label">표 항목</span>
          <SegmentedControl v-model="rowMode" :options="rowModeOptions" label="표 항목" />
        </div>
        <div class="compare-controls__group">
          <span class="compare-controls__label">보기 방식</span>
          <SegmentedControl v-model="view" :options="viewOptions" label="보기 방식" />
        </div>
        <div class="compare-controls__group compare-controls__actions">
          <button
            type="button"
            class="btn btn-primary compare-save"
            :aria-disabled="!canSave || saving ? 'true' : undefined"
            :aria-describedby="!canSave ? 'compare-save-reason' : undefined"
            :aria-busy="saving ? 'true' : undefined"
            @click="savePdf"
          >
            <IconFileDownload :size="20" stroke-width="2" aria-hidden="true" />
            <span class="compare-save__text">
              <span>{{ saving ? 'PDF 만드는 중…' : '비교 결과 저장' }}</span>
              <small>(PDF 다운로드)</small>
            </span>
          </button>
        </div>
        <DisabledReason v-if="!canSave" id="compare-save-reason" class="compare-controls__reason">
          공고를 2개 이상 고르면 비교 결과를 PDF로 저장할 수 있습니다.
        </DisabledReason>
      </div>

      <CompareSummaryCards :slots="slots" :context="compareContext" />

      <CompareTable :slots="slots" :view="view" :value-of="valueOf" :mode="rowMode" />

      <aside class="compare-notes" aria-labelledby="compare-notes-title">
        <h3 id="compare-notes-title" class="compare-notes__title">참고</h3>
        <dl class="compare-notes__facts">
          <div>
            <dt>중복수혜 제한 원문</dt>
            <dd><DataValue :value="duplicateSummary" missing-label="원문 근거 없음" /></dd>
          </div>
          <div>
            <dt>선택한 공고 중 같은 그룹</dt>
            <dd><DataValue :value="relatedSummary" /></dd>
          </div>
          <div>
            <dt>직접 확인이 필요한 조건</dt>
            <dd><DataValue :value="checksSummary" /></dd>
          </div>
        </dl>
        <ul class="compare-notes__list">
          <li>중복수혜나 사업 간 충돌은 시스템이 단정하지 않습니다. 원문의 근거 문구와 출처만 보여 드립니다.</li>
          <li>값마다 산정 근거와 기준일을 함께 표시하며, 근거가 없는 값은 '-'로 둡니다. 예상 준비 시간 같은 추정치는 참고용입니다.</li>
          <li>정산 방식이 '먼저 집행 후 지급'이면 지원금을 받기 전에 비용을 먼저 내야 합니다.</li>
          <li>사업마다 목적과 지원 방식이 달라 '더 좋다', '가성비가 높다'고 판단하지 않습니다. 우리 회사의 수출 계획에 맞는지 함께 살펴보세요.</li>
        </ul>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.compare-section {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  padding: var(--card-padding);
  scroll-margin-top: calc(var(--header-height) + 16px);
}

.compare-section__header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}

.compare-section__title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: var(--fs-lg);
}

.compare-section__title:focus {
  outline: none;
}

.compare-section__count {
  margin-top: 4px;
  font-size: var(--fs-sm);
  color: var(--color-text);
}

.compare-section__count strong {
  color: var(--color-primary-strong);
}

.compare-section__empty {
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
}

.compare-section__selection :deep(.disabled-reason) {
  margin-top: 4px;
}

.compare-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.compare-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
  padding: 4px 6px 4px 12px;
  border-radius: var(--radius-pill);
  border: 1px solid #cfe0fd;
  background: var(--color-primary-soft);
  color: var(--color-primary-strong);
  font-size: var(--fs-sm);
  font-weight: var(--fw-semibold);
}

.compare-chip.is-missing {
  border-color: #fbdca5;
  background: var(--color-warning-soft);
  color: var(--color-warning-strong);
}

.compare-chip__id {
  font-weight: var(--fw-regular);
}

.compare-chip__remove {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 24px;
  height: 24px;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: inherit;
  cursor: pointer;
}

.compare-chip__remove:hover {
  background: rgba(0, 0, 0, 0.06);
}

.compare-section__content {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  padding-top: var(--space-4);
  border-top: 1px solid var(--color-border);
}

.compare-section__min {
  font-weight: var(--fw-semibold);
  color: var(--color-warning-strong);
}

.compare-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-4) var(--space-6);
}

.compare-controls__group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.compare-controls__label {
  font-size: var(--fs-sm);
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
}

.compare-controls__actions {
  margin-left: auto;
}

.compare-save {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding-block: 6px;
  line-height: 1.2;
}

.compare-save__text {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.compare-save__text small {
  font-size: 11px;
  font-weight: var(--fw-medium);
  opacity: 0.85;
}

.compare-save[aria-disabled='true'] {
  opacity: 0.55;
  cursor: not-allowed;
}

.compare-controls__reason {
  flex-basis: 100%;
  margin-top: 0;
}

.compare-notes {
  padding-top: var(--space-3);
  border-top: 1px dashed var(--color-border);
}

.compare-notes__title {
  margin: 0 0 6px;
  font-size: var(--fs-sm);
  font-weight: var(--fw-bold);
  color: var(--color-heading);
}

.compare-notes__facts {
  display: flex;
  flex-wrap: wrap;
  gap: 4px var(--space-6);
  margin: 0 0 6px;
  font-size: var(--fs-xs);
}

.compare-notes__facts div {
  display: flex;
  gap: 6px;
}

.compare-notes__facts dt {
  font-weight: var(--fw-regular);
  color: var(--color-text-muted);
}

.compare-notes__facts dd {
  margin: 0;
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
}

.compare-notes__list {
  margin: 0;
  padding-left: var(--space-5);
  font-size: var(--fs-xs);
  color: var(--color-text-muted);
}

@media (max-width: 767.98px) {
  .compare-controls__actions {
    margin-left: 0;
  }
}
</style>
