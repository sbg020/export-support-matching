<script setup lang="ts">
/**
 * 공고 상세 '기업 인증 요소' (2026-12-04).
 * 기업 인증 요소 목록(EC_기업인증요소_목록.xlsx → DB → certifications.json)에서 이 공고(또는 상위 공고)의 항목을
 * 필수 자격 · 기업 유형 · 제품·해외규격 인증 조건 · 가점·우대 순서로 원문 근거와 함께 보여 준다.
 * 가점·우대 인증 중 기업이 보유한 것을 표시하고, 적합도 기업 인증 요소(10%) 값을 함께 보여 준다.
 * 신청 자격 판정은 '우리 회사가 신청할 수 있나요?'의 조건이 기준이다 (여기서는 판정하지 않는다).
 */
import { computed } from 'vue'
import { IconCertificate, IconCircleCheck } from '@tabler/icons-vue'
import type { Program } from '@/types/program'
import { useProfileStore } from '@/stores/profileStore'
import {
  CERTIFICATION_SOURCE,
  NOTICE_CERT_KIND_LABEL,
  heldBonusCerts,
  noticeBonusCertLabels,
  noticeCertItems,
  normalizeCertName,
  profileCertLabels,
  type NoticeCertKind,
} from '@/lib/certifications'
import { FIT_V1_WEIGHTS } from '@/constants/fitV1'
import EmptyState from '@/components/common/EmptyState.vue'
import StatusBadge from '@/components/common/StatusBadge.vue'

const props = defineProps<{ program: Program | null }>()

const profileStore = useProfileStore()
const held = computed(() => profileCertLabels(profileStore.state.profile))
const heldKeys = computed(() => new Set((held.value ?? []).map(normalizeCertName)))

const ORDER: NoticeCertKind[] = ['required', 'company-type', 'condition', 'bonus']
const items = computed(() => (props.program ? noticeCertItems(props.program) : []))
const groups = computed(() =>
  ORDER.map((kind) => ({ kind, label: NOTICE_CERT_KIND_LABEL[kind], items: items.value.filter((i) => i.kind === kind) })).filter(
    (g) => g.items.length > 0,
  ),
)

const bonusLabels = computed(() => (props.program ? noticeBonusCertLabels(props.program) : []))
const heldBonus = computed(() => heldBonusCerts(bonusLabels.value, held.value ?? []))
const maxPoints = Math.round(FIT_V1_WEIGHTS.certification * 100)
/** 적합도 기업 인증 요소 점수 (10점 만점) */
const factorPoints = computed(() => {
  if (bonusLabels.value.length === 0) return maxPoints
  if (held.value === null) return 0
  return Math.round(((heldBonus.value.length / bonusLabels.value.length) * maxPoints) * 10) / 10
})
const factorText = computed(() => {
  if (bonusLabels.value.length === 0) return `가점 인증이 없는 공고라 적합도 기업 인증 요소는 ${maxPoints}점 만점입니다.`
  if (held.value === null)
    return `가점 인증 ${bonusLabels.value.length}개. 기업 프로필에 기업 인증을 입력하지 않아 적합도 기업 인증 요소는 0점입니다.`
  return `가점 인증 ${bonusLabels.value.length}개 중 ${heldBonus.value.length}개 보유 → 적합도 기업 인증 요소 ${factorPoints.value}점 / ${maxPoints}점`
})
</script>

<template>
  <div class="notice-certs">
    <p v-if="program" class="notice-certs__summary">
      <IconCertificate :size="18" stroke-width="1.9" aria-hidden="true" />
      <span>{{ factorText }}</span>
    </p>

    <EmptyState
      v-if="groups.length === 0"
      :icon="IconCertificate"
      title="등록된 기업 인증 요소가 없습니다"
      :description="program ? '이 공고는 기업 인증 요소 목록에 인증 조건·가점 항목이 없습니다. 원문의 평가 기준은 공고 원문에서 확인해 주세요.' : '공고가 조회되면 인증 조건과 가점 인증을 보여 드립니다.'"
      compact
      :level="3"
    />

    <section v-for="g in groups" :key="g.kind" class="notice-certs__group" :aria-label="g.label">
      <h3 class="notice-certs__heading">{{ g.label }}</h3>
      <ul class="notice-certs__list">
        <li v-for="item in g.items" :key="item.rowId" class="notice-certs__item">
          <p class="notice-certs__title">
            <span v-if="item.ruleKind" class="notice-certs__kind">{{ item.ruleKind }}</span>
            {{ item.item }}
          </p>
          <p v-if="item.effect" class="notice-certs__effect">{{ g.kind === 'bonus' ? '효과' : '유형' }}: {{ item.effect }}</p>
          <ul v-if="item.certLabels.length > 0" class="notice-certs__chips" :aria-label="`${item.rowId} 인증 목록`">
            <li v-for="label in item.certLabels" :key="label">
              <StatusBadge
                v-if="heldKeys.has(normalizeCertName(label))"
                :label="`${label} · 보유`"
                tone="success"
                :icon="IconCircleCheck"
                size="sm"
              />
              <StatusBadge v-else :label="label" size="sm" />
            </li>
          </ul>
          <p v-else-if="g.kind === 'bonus'" class="notice-certs__note">특정 인증 이름이 없는 항목이라 적합도 계산에는 넣지 않습니다.</p>
          <p v-if="item.evidence" class="notice-certs__evidence">
            원문 “{{ item.evidence }}”<template v-if="item.page"> · {{ item.page }}쪽</template>
          </p>
        </li>
      </ul>
    </section>

    <p class="notice-certs__source">
      출처: 기업 인증 요소 목록 ({{ CERTIFICATION_SOURCE }}). 공고 정답 세트에서 뽑은 항목이며, 신청 자격 판정은 '신청 자격'의 조건을 따릅니다.
    </p>
  </div>
</template>

<style scoped>
.notice-certs {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.notice-certs__summary {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  margin: 0;
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-md);
  background: var(--color-surface-sunken);
  color: var(--color-heading);
  font-weight: var(--fw-semibold);
}

.notice-certs__heading {
  margin: 0 0 var(--space-2);
  font-size: var(--fs-md);
  font-weight: var(--fw-bold);
  color: var(--color-heading);
}

.notice-certs__list {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  margin: 0;
  padding: 0;
  list-style: none;
}

.notice-certs__item {
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
}

.notice-certs__title {
  margin: 0;
  color: var(--color-heading);
  font-weight: var(--fw-semibold);
}

.notice-certs__kind {
  margin-right: 6px;
  padding: 1px 8px;
  border-radius: var(--radius-pill);
  background: var(--color-surface-sunken);
  font-size: var(--fs-xs);
}

.notice-certs__effect,
.notice-certs__note,
.notice-certs__evidence {
  margin: var(--space-1) 0 0;
  font-size: var(--fs-sm);
  color: var(--color-text);
}

.notice-certs__evidence,
.notice-certs__note,
.notice-certs__source {
  color: var(--color-text-muted);
}

.notice-certs__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: var(--space-2) 0 0;
  padding: 0;
  list-style: none;
}

.notice-certs__source {
  margin: 0;
  font-size: var(--fs-sm);
}
</style>
