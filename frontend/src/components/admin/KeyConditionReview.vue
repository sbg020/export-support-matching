<script setup lang="ts">
/**
 * 핵심 조건 확인 (반자동 검수, 2026-12-07). '신청 불가'를 만들 수 있는 자동 추출 조건(lib/keyConditions.ts)만
 * 원문 근거와 함께 보여 주고, 조건마다 '원문과 맞음' · '수정 필요'를 고른다.
 * 배포 환경에는 공고 저장소(서버 DB)가 없어 고른 결과는 저장되지 않는다. 이 화면에서만 표시한다.
 * 실제 반영: 로컬 Django에서 조건을 원문과 대조해 고친 뒤(출처 '수동 보정(원문 대조)') 스냅숏을 다시 만든다.
 */
import { computed } from 'vue'
import { IconCircleCheck, IconPencil } from '@tabler/icons-vue'
import type { NoticeCondition } from '@/types/program'
import { CONDITION_TYPE_NAME } from '@/constants/conditionTypes'
import { keyConditions, type KeyConditionDecision } from '@/lib/keyConditions'
import StatusBadge from '@/components/common/StatusBadge.vue'
import EmptyState from '@/components/common/EmptyState.vue'

const props = defineProps<{
  conditions: NoticeCondition[]
  /** 조건 ID → 고른 결과 (이 화면에서만 유지) */
  decisions: Record<string, KeyConditionDecision>
}>()
const emit = defineEmits<{ decide: [condId: string, decision: KeyConditionDecision | null] }>()

const targets = computed(() => keyConditions(props.conditions))
const checked = computed(() => targets.value.filter((c) => props.decisions[c.condId]).length)

function toggle(condId: string, decision: KeyConditionDecision) {
  emit('decide', condId, props.decisions[condId] === decision ? null : decision)
}

const confidenceText = (value: number | null) => (value === null ? '-' : value.toFixed(2))
</script>

<template>
  <section class="key-conds" aria-labelledby="key-conds-title">
    <h3 id="key-conds-title" class="key-conds__title">핵심 조건 확인</h3>
    <p v-if="targets.length > 0" class="key-conds__summary" role="status">
      핵심 조건 {{ targets.length }}개 중 {{ checked }}개 확인
    </p>
    <EmptyState v-else title="판정에 직접 영향을 주는 자동 추출 조건이 없습니다." compact :level="4" />

    <template v-if="targets.length > 0">
      <p class="key-conds__note">
        서버 미연동(이 화면에서만 표시): 고른 결과는 저장되지 않습니다. 실제 반영은 로컬 Django에서 조건을 원문과 대조해 고친 뒤
        (출처 '수동 보정(원문 대조)') <code>python manage.py export_public_snapshot</code>으로 스냅숏을 다시 만들어 배포합니다.
      </p>
      <ul class="key-conds__list">
        <li v-for="c in targets" :key="c.condId" class="key-conds__item">
          <p class="key-conds__head">
            <StatusBadge :label="c.kind" :tone="c.kind === '제외' ? 'danger' : 'neutral'" size="sm" />
            <span class="key-conds__type">{{ c.condType }} · {{ CONDITION_TYPE_NAME[c.condType] ?? '-' }}</span>
            <span class="key-conds__meta">{{ c.condId }} · 신뢰도 {{ confidenceText(c.confidence) }}</span>
          </p>
          <p class="key-conds__expr">{{ c.exprText ?? '-' }}</p>
          <blockquote class="key-conds__quote">
            “{{ c.evidence ?? '-' }}”<span> · {{ c.page === null ? '-' : `${c.page}쪽` }}</span>
          </blockquote>
          <div class="key-conds__actions" role="group" :aria-label="`${c.condId} 확인 결과`">
            <button
              type="button"
              class="btn btn-sm"
              :class="decisions[c.condId] === 'ok' ? 'btn-primary' : 'btn-secondary'"
              :aria-pressed="decisions[c.condId] === 'ok'"
              @click="toggle(c.condId, 'ok')"
            >
              <IconCircleCheck :size="16" stroke-width="2" aria-hidden="true" />
              원문과 맞음
            </button>
            <button
              type="button"
              class="btn btn-sm"
              :class="decisions[c.condId] === 'fix' ? 'btn-primary' : 'btn-secondary'"
              :aria-pressed="decisions[c.condId] === 'fix'"
              @click="toggle(c.condId, 'fix')"
            >
              <IconPencil :size="16" stroke-width="2" aria-hidden="true" />
              수정 필요
            </button>
          </div>
          <p v-if="decisions[c.condId] === 'fix'" class="key-conds__fix">
            조건 수정: 로컬 Django에서 <strong>{{ c.condId }}</strong>를 원문과 대조해 고치고 출처를 '수동 보정(원문 대조)'로 바꾼 뒤
            스냅숏을 다시 만듭니다. 이 화면에는 조건 수정 기능이 없습니다(서버 미연동).
          </p>
        </li>
      </ul>
    </template>
  </section>
</template>

<style scoped>
.key-conds {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding-top: var(--space-4);
  border-top: 1px solid var(--color-border);
}

.key-conds__title {
  margin: 0;
  font-size: var(--fs-md);
  font-weight: var(--fw-bold);
  color: var(--color-heading);
}

.key-conds__summary {
  margin: 0;
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
}

.key-conds__note,
.key-conds__fix,
.key-conds__meta {
  margin: 0;
  font-size: var(--fs-sm);
  color: var(--color-text-muted);
}

.key-conds__list {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  margin: 0;
  padding: 0;
  list-style: none;
}

.key-conds__item {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
}

.key-conds__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
}

.key-conds__type {
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
}

.key-conds__expr {
  margin: 0;
  font-family: var(--font-mono, monospace);
  font-size: var(--fs-sm);
  word-break: break-all;
}

.key-conds__quote {
  margin: 0;
  font-size: var(--fs-sm);
  color: var(--color-text);
}

.key-conds__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
</style>
