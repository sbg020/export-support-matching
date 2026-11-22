<script setup lang="ts">
/**
 * 공고 비교 '한눈에 보기' 카드 (공고마다 1장).
 * 판단에 먼저 필요한 값만 크게 보여 준다: 신청 자격 · 적합도(요소 막대) · 마감 · 확인할 조건 · 원문.
 * 어떤 공고가 더 좋다고 표시하지 않는다 (강조 테두리·순위·추천 문구 없음, CLAUDE.md §F). 값이 없으면 '-'.
 */
import { IconExternalLink } from '@tabler/icons-vue'
import DataValue from '@/components/common/DataValue.vue'
import { programTitleText } from '@/lib/programDisplay'
import EligibilityBadge from './EligibilityBadge.vue'
import { compareSummary, type CompareContext, type CompareSlot } from './compareRows'

const props = defineProps<{ slots: CompareSlot[]; context: CompareContext }>()

function summaryOf(slot: CompareSlot) {
  return compareSummary(slot, props.context)
}

/**
 * 카드용 짧은 마감 표기. 'D-5 (기준일 2026-10-20)' → 'D-5' (기준일은 카드 아래에 한 번만 적는다).
 * 원문 기간 메모의 뒤쪽 괄호 설명은 카드에서 줄인다 (표의 접수기간 행에는 그대로 나온다).
 */
function shortDeadline(text: string | null): string | null {
  if (!text) return null
  const trimmed = text.replace(/\s*\(기준일 [^)]*\)$/, '')
  return trimmed.length > 16 ? trimmed.replace(/\s+\([^)]*\)$/, '') : trimmed
}

function checksText(value: number | 'source' | null): string | null {
  if (value === null) return null
  if (value === 'source') return '원문 확인'
  return value === 0 ? '없음' : `${value}개`
}

function fitMissingReason(slot: CompareSlot): string {
  const status = slot.eligibility?.status
  if (status === 'needs-check') return '확인 필요 공고는 계산하지 않음'
  if (status === 'ineligible') return '신청 불가 공고는 계산하지 않음'
  return '계산 근거 없음'
}

const percent = (v: number) => `${Math.round(v * 100)}%`
</script>

<template>
  <ul class="compare-summary" aria-label="선택한 공고 한눈에 보기">
    <li v-for="slot in slots" :key="slot.index" class="summary-card" :class="{ 'is-empty': !slot.program }">
      <p class="summary-card__slot">공고 {{ slot.index + 1 }}</p>
      <h3 class="summary-card__title">
        <DataValue :value="programTitleText(slot.program)" missing-label="선택한 공고 없음" />
      </h3>
      <template v-if="slot.program">
        <EligibilityBadge
          :status="slot.eligibility?.status ?? null"
          size="sm"
          :self-checked-count="slot.eligibility?.selfCheckedCount ?? 0"
        />
        <div class="summary-card__fit">
          <template v-if="slot.fit">
            <span class="summary-card__score">{{ slot.fit.score }}</span>
            <span class="summary-card__unit">점 · 적합도</span>
          </template>
          <p v-else class="summary-card__fit-none">
            적합도 <strong><DataValue :value="null" missing-label="계산하지 않음" /></strong>
            <span class="summary-card__unit">{{ fitMissingReason(slot) }}</span>
          </p>
        </div>
        <ul v-if="summaryOf(slot)?.factors.length" class="factor-bars" aria-label="적합도 요소">
          <li
            v-for="factor in summaryOf(slot)!.factors"
            :key="factor.key"
            class="factor-bars__item"
            :title="`${factor.label}: ${factor.value === null ? '제외' : percent(factor.value)} — ${factor.reason}`"
          >
            <span class="factor-bars__track" aria-hidden="true">
              <span class="factor-bars__fill" :style="{ width: factor.value === null ? '0%' : percent(factor.value) }" />
            </span>
            <span class="factor-bars__label">
              {{ factor.label }} <strong>{{ factor.value === null ? '제외' : percent(factor.value) }}</strong>
            </span>
          </li>
        </ul>
        <dl class="summary-card__facts">
          <div>
            <dt>마감</dt>
            <dd><DataValue :value="shortDeadline(summaryOf(slot)?.deadline ?? null)" missing-label="기간 정보 없음" /></dd>
          </div>
          <div>
            <dt>확인할 조건</dt>
            <dd :class="{ 'is-warning': typeof summaryOf(slot)?.checksLeft === 'number' && (summaryOf(slot)?.checksLeft as number) > 0 }">
              <DataValue :value="checksText(summaryOf(slot)?.checksLeft ?? null)" missing-label="판정 전" />
            </dd>
          </div>
        </dl>
        <a v-if="slot.program.sourceUrl" class="summary-card__source" :href="slot.program.sourceUrl" target="_blank" rel="noopener noreferrer">
          원문 보기<span v-if="summaryOf(slot)?.sourceHost" class="summary-card__host"> · {{ summaryOf(slot)!.sourceHost }}</span>
          <IconExternalLink :size="14" stroke-width="2" aria-hidden="true" />
          <span class="visually-hidden">(새 창)</span>
        </a>
        <p v-else class="summary-card__source summary-card__source--none">공고 원문 -</p>
      </template>
    </li>
  </ul>
  <p v-if="context.asOf" class="compare-summary__basis">마감은 데이터 기준일 {{ context.asOf }} 기준입니다.</p>
</template>

<style scoped>
.compare-summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: var(--space-3);
  margin: 0;
  padding: 0;
  list-style: none;
}

.summary-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  padding: var(--space-4);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: var(--color-surface);
}

.summary-card.is-empty {
  background: var(--color-surface-muted);
}

.summary-card__slot {
  margin: 0;
  font-size: var(--fs-xs);
  font-weight: var(--fw-bold);
  color: var(--color-primary-strong);
}

.summary-card__title {
  margin: 0;
  font-size: var(--fs-base);
  line-height: 1.4;
  word-break: keep-all;
}

.summary-card__fit {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px;
  margin-top: 2px;
}

.summary-card__score {
  font-size: 28px;
  font-weight: var(--fw-bold);
  line-height: 1;
  color: var(--color-heading);
}

.summary-card__fit-none {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px;
  margin: 0;
  font-size: var(--fs-sm);
  color: var(--color-text);
}

.summary-card__unit {
  font-size: var(--fs-xs);
  color: var(--color-text-muted);
}

.factor-bars {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.factor-bars__item {
  display: grid;
  grid-template-columns: 56px 1fr;
  align-items: center;
  gap: 8px;
  font-size: var(--fs-xs);
  color: var(--color-text);
}

.factor-bars__track {
  height: 6px;
  border-radius: 3px;
  background: var(--color-surface-sunken);
  overflow: hidden;
}

.factor-bars__fill {
  display: block;
  height: 100%;
  border-radius: 3px;
  background: var(--color-primary);
}

.factor-bars__label strong {
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
}

.summary-card__facts {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin: 4px 0 0;
  padding-top: 8px;
  border-top: 1px solid var(--color-border);
}

.summary-card__facts dt {
  font-size: var(--fs-xs);
  font-weight: var(--fw-regular);
  color: var(--color-text-muted);
}

.summary-card__facts dd {
  margin: 2px 0 0;
  font-size: var(--fs-sm);
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
  word-break: keep-all;
}

.summary-card__facts dd.is-warning {
  color: var(--color-warning-strong);
}

.summary-card__source {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-top: auto;
  font-size: var(--fs-sm);
  font-weight: var(--fw-semibold);
}

.summary-card__host {
  font-weight: var(--fw-regular);
  color: var(--color-text-muted);
}

.summary-card__source--none {
  margin-bottom: 0;
  color: var(--color-text-muted);
  font-weight: var(--fw-regular);
}

.compare-summary__basis {
  margin: calc(var(--space-2) * -1) 0 0;
  font-size: var(--fs-xs);
  color: var(--color-text-muted);
}
</style>
