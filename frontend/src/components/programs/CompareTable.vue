<script setup lang="ts">
/**
 * 공고 비교 표. 최대 4개 열이며, 빈 슬롯은 열 제목부터 값까지 '-'로 표시한다.
 * 어떤 공고가 더 좋다고 판단하지 않는다. 값의 우열을 강조하거나 값으로 열 순서를 바꾸지 않는다.
 * mode 'diff'(기본): 공고마다 값이 다른 행만 표에 두고, 모두 같은 행은 '모두 같음' 한 줄로,
 * 모두 값이 없는 행은 '모두 값 없음' 칩으로 모은다. 'all': 모든 행을 표로 보여 준다(행은 지우지 않는다).
 */
import { computed } from 'vue'
import { IconExternalLink } from '@tabler/icons-vue'
import DataValue from '@/components/common/DataValue.vue'
import { programTitleText } from '@/lib/programDisplay'
import EligibilityBadge from './EligibilityBadge.vue'
import { classifyCompareRows, type ClassifiedRow, type CompareRowKey, type CompareSlot } from './compareRows'

const props = defineProps<{
  slots: CompareSlot[]
  view: 'table' | 'cards'
  valueOf: (key: CompareRowKey, slot: CompareSlot) => string | null
  /** 기본 'diff' (prop 이름 valueOf 때문에 withDefaults 대신 계산으로 기본값을 준다) */
  mode?: 'diff' | 'all'
}>()
const rowMode = computed(() => props.mode ?? 'diff')

const classified = computed(() => classifyCompareRows(props.slots, props.valueOf))
/** 표·카드에 보일 그룹 (diff 모드면 차이 나는 행만, 행이 없는 그룹은 뺀다) */
const visibleGroups = computed(() =>
  classified.value
    .map((g) => ({ label: g.label, rows: rowMode.value === 'all' ? g.rows : g.rows.filter((r) => r.kind === 'diff') }))
    .filter((g) => g.rows.length > 0),
)
const allRows = computed<ClassifiedRow[]>(() => classified.value.flatMap((g) => g.rows))
const sameRows = computed(() => (rowMode.value === 'diff' ? allRows.value.filter((r) => r.kind === 'same') : []))
const emptyRows = computed(() => (rowMode.value === 'diff' ? allRows.value.filter((r) => r.kind === 'empty') : []))
const filledCount = computed(() => props.slots.filter((s) => s.program !== null).length)

function hostOf(url: string | null): string | null {
  if (!url) return null
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return null
  }
}
</script>

<template>
  <div v-if="view === 'table'" class="compare-scroll" tabindex="0" aria-label="공고 비교 표 (가로로 스크롤할 수 있습니다)" role="region">
    <table class="compare-table">
      <caption class="visually-hidden">선택한 공고의 항목별 비교{{ rowMode === 'diff' ? ' (공고마다 값이 다른 항목)' : '' }}</caption>
      <colgroup>
        <col class="compare-table__label-col" />
        <col v-for="slot in slots" :key="slot.index" />
      </colgroup>
      <thead>
        <tr>
          <th scope="col" class="compare-table__corner">{{ rowMode === 'diff' ? '차이 나는 항목' : '비교 항목' }}</th>
          <th v-for="slot in slots" :key="slot.index" scope="col" class="compare-table__head">
            <span class="compare-table__slot">공고 {{ slot.index + 1 }}</span>
            <span class="compare-table__title">
              <DataValue :value="programTitleText(slot.program)" missing-label="선택한 공고 없음" />
            </span>
          </th>
        </tr>
      </thead>
      <template v-for="group in visibleGroups" :key="group.label">
        <tbody>
          <tr class="compare-table__group">
            <th :colspan="slots.length + 1" scope="colgroup">{{ group.label }}</th>
          </tr>
          <tr v-for="row in group.rows" :key="row.key">
            <th scope="row">
              {{ row.label }}
              <span v-if="row.note" class="compare-table__note">{{ row.note }}</span>
            </th>
            <td v-for="slot in slots" :key="slot.index">
              <EligibilityBadge
                v-if="row.key === 'eligibility'"
                :status="slot.eligibility?.status ?? null"
                size="sm"
                :self-checked-count="slot.eligibility?.selfCheckedCount ?? 0"
              />
              <a
                v-else-if="row.key === 'source' && slot.program?.sourceUrl"
                :href="slot.program.sourceUrl"
                target="_blank"
                rel="noopener noreferrer"
                class="compare-table__link"
              >
                원문 보기<span v-if="hostOf(slot.program.sourceUrl)" class="compare-table__host"> · {{ hostOf(slot.program.sourceUrl) }}</span>
                <IconExternalLink :size="14" stroke-width="2" aria-hidden="true" />
                <span class="visually-hidden">(새 창)</span>
              </a>
              <DataValue v-else :value="valueOf(row.key, slot)" />
            </td>
          </tr>
        </tbody>
      </template>
      <tbody v-if="visibleGroups.length === 0">
        <tr>
          <td :colspan="slots.length + 1" class="compare-table__none">공고마다 값이 다른 항목이 없습니다.</td>
        </tr>
      </tbody>
    </table>
  </div>

  <ul v-else class="compare-cards">
    <li v-for="slot in slots" :key="slot.index" class="compare-card surface-card">
      <p class="compare-table__slot">공고 {{ slot.index + 1 }}</p>
      <h3 class="compare-card__title">
        <DataValue :value="programTitleText(slot.program)" missing-label="선택한 공고 없음" />
      </h3>
      <div v-for="group in visibleGroups" :key="group.label" class="compare-card__group">
        <p class="compare-card__group-label">{{ group.label }}</p>
        <dl class="compare-card__list">
          <div v-for="row in group.rows" :key="row.key" class="compare-card__row">
            <dt>{{ row.label }}</dt>
            <dd>
              <EligibilityBadge
                v-if="row.key === 'eligibility'"
                :status="slot.eligibility?.status ?? null"
                size="sm"
                :self-checked-count="slot.eligibility?.selfCheckedCount ?? 0"
              />
              <a
                v-else-if="row.key === 'source' && slot.program?.sourceUrl"
                :href="slot.program.sourceUrl"
                target="_blank"
                rel="noopener noreferrer"
              >
                원문 보기 <IconExternalLink :size="14" stroke-width="2" aria-hidden="true" />
                <span class="visually-hidden">(새 창)</span>
              </a>
              <DataValue v-else :value="valueOf(row.key, slot)" />
            </dd>
          </div>
        </dl>
      </div>
    </li>
  </ul>

  <div v-if="sameRows.length > 0 || emptyRows.length > 0" class="compare-folded">
    <div v-if="sameRows.length > 0" class="compare-folded__same">
      <p class="compare-folded__title">{{ filledCount }}건 모두 같음</p>
      <dl class="compare-folded__list">
        <div v-for="row in sameRows" :key="row.key" class="compare-folded__item">
          <dt>{{ row.label }}</dt>
          <dd>{{ row.sharedValue }}</dd>
        </div>
      </dl>
    </div>
    <div v-if="emptyRows.length > 0" class="compare-folded__empty">
      <p class="compare-folded__title">
        {{ filledCount }}건 모두 값 없음
        <span class="compare-folded__hint">(원문에 없거나 아직 계산 근거가 없는 항목 · '모든 항목'에서 칸별로 볼 수 있습니다)</span>
      </p>
      <ul class="compare-folded__chips">
        <li v-for="row in emptyRows" :key="row.key">{{ row.label }}</li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.compare-table__link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-weight: var(--fw-semibold);
}

.compare-table__host {
  font-weight: var(--fw-regular);
  color: var(--color-text-muted);
}

.compare-table__none {
  color: var(--color-text-muted);
}

.compare-folded {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.compare-folded__same {
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-md);
  background: var(--color-surface-muted);
}

.compare-folded__title {
  margin: 0 0 6px;
  font-size: var(--fs-sm);
  font-weight: var(--fw-bold);
  color: var(--color-heading);
}

.compare-folded__hint {
  font-weight: var(--fw-regular);
  color: var(--color-text-muted);
}

.compare-folded__list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 4px var(--space-5);
  margin: 0;
}

.compare-folded__item {
  display: flex;
  gap: 8px;
  font-size: var(--fs-sm);
}

.compare-folded__item dt {
  flex-shrink: 0;
  font-weight: var(--fw-regular);
  color: var(--color-text-muted);
}

.compare-folded__item dd {
  margin: 0;
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
}

.compare-folded__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.compare-folded__chips li {
  padding: 2px 10px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill);
  font-size: var(--fs-xs);
  color: var(--color-text);
}

.compare-scroll {
  position: relative;
  overflow-x: auto;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: var(--color-surface);
}

.compare-table {
  width: 100%;
  min-width: 640px;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
}

.compare-table__label-col {
  width: 180px;
}

.compare-table th,
.compare-table td {
  padding: 12px 14px;
  border-bottom: 1px solid var(--color-border);
  vertical-align: top;
  text-align: left;
  font-size: var(--fs-sm);
}

.compare-table td + td,
.compare-table th + td,
.compare-table thead th + th {
  border-left: 1px solid var(--color-border);
}

.compare-table thead th {
  background: var(--color-surface-muted);
}

.compare-table__corner {
  position: sticky;
  left: 0;
  z-index: 2;
  font-weight: var(--fw-semibold);
  color: var(--color-text-muted);
}

.compare-table tbody th[scope='row'] {
  position: sticky;
  left: 0;
  z-index: 1;
  background: var(--color-surface);
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
}

.compare-table__head {
  vertical-align: bottom;
}

.compare-table__slot {
  display: block;
  font-size: var(--fs-xs);
  font-weight: var(--fw-bold);
  color: var(--color-primary-strong);
}

.compare-table__title {
  display: block;
  margin-top: 2px;
  font-size: var(--fs-base);
  font-weight: var(--fw-bold);
  color: var(--color-heading);
}

.compare-table__group th {
  position: static;
  padding: 8px 14px;
  background: var(--color-surface-sunken);
  font-size: var(--fs-xs);
  font-weight: var(--fw-bold);
  color: var(--color-text);
  letter-spacing: 0.02em;
}

.compare-table__note {
  display: block;
  margin-top: 2px;
  font-size: var(--fs-xs);
  font-weight: var(--fw-regular);
  color: var(--color-text-muted);
}

.compare-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: var(--space-4);
  margin: 0;
  padding: 0;
  list-style: none;
}

.compare-card {
  padding: var(--space-5);
}

.compare-card__title {
  margin: 2px 0 var(--space-3);
  font-size: var(--fs-lg);
}

.compare-card__group + .compare-card__group {
  margin-top: var(--space-4);
}

.compare-card__group-label {
  margin-bottom: 4px;
  font-size: var(--fs-xs);
  font-weight: var(--fw-bold);
  color: var(--color-text-muted);
}

.compare-card__list {
  margin: 0;
}

.compare-card__row {
  display: flex;
  justify-content: space-between;
  gap: var(--space-3);
  padding: 8px 0;
  border-bottom: 1px solid var(--color-border);
  font-size: var(--fs-sm);
}

.compare-card__row dt {
  font-weight: var(--fw-medium);
  color: var(--color-text);
}

.compare-card__row dd {
  margin: 0;
  text-align: right;
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
}
</style>
