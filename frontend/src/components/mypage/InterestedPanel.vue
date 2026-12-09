<script setup lang="ts">
/** 관심 탭: 저장만 한 사업 (기존 관심 사업 화면) */
import { computed } from 'vue'
import { IconBookmark, IconClock, IconCircleCheck, IconListDetails, IconTargetArrow } from '@tabler/icons-vue'
import SectionCard from '@/components/common/SectionCard.vue'
import StatTile from '@/components/common/StatTile.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import { useApplicationStore } from '@/stores/applicationStore'
import { useProgramEvaluations } from '@/composables/useProgramEvaluations'
import { savedProgramStats } from '@/lib/savedProgramStats'
import ApplicationRecordTable from './ApplicationRecordTable.vue'

const applications = useApplicationStore()
const evaluation = useProgramEvaluations()
const records = computed(() => applications.records.value.filter((r) => r.status === 'interested'))
const savedCount = computed(() => (records.value.length > 0 ? `${records.value.length}건` : null))

/** 접수 중·마감 임박(14일 안)·신청 가능: 저장한 공고와 데이터 기준일로 센다. 기록이나 기준일이 없으면 '-' */
const stats = computed(() => {
  const asOf = evaluation.asOf
  if (records.value.length === 0 || asOf === null || !evaluation.ready.value) return null
  const ids = new Set(records.value.map((r) => r.programId))
  const programs = evaluation.programs.value.filter((p) => ids.has(p.id))
  return savedProgramStats(programs, asOf, (id) => evaluation.get(id)?.tab?.tab === 'eligible')
})
const countText = (n: number | undefined) => (n === undefined ? null : `${n}건`)
</script>

<template>
  <div class="stack">
    <div class="tile-grid">
      <StatTile label="저장한 사업" :value="savedCount" :icon="IconBookmark" />
      <StatTile label="접수 중" :value="countText(stats?.open)" :icon="IconListDetails" tone="secondary" />
      <StatTile label="마감 임박" :value="countText(stats?.deadlineSoon)" :icon="IconClock" tone="accent" hint="14일 안에 마감" />
      <StatTile label="신청 가능" :value="countText(stats?.eligible)" :icon="IconCircleCheck" tone="neutral" />
    </div>

    <SectionCard title="저장한 사업 목록" heading-id="saved-list-title" :icon="IconBookmark" data-demo-highlight="saved-list">
      <EmptyState
        v-if="records.length === 0"
        :icon="IconBookmark"
        title="저장한 관심 사업이 없습니다"
        description="맞춤 추천이나 공고 상세에서 관심사업으로 저장할 수 있습니다. 저장한 사업은 이곳에서 준비 중·신청완료로 상태를 바꿔 관리하고 비교에 추가할 수 있습니다."
      >
        <template #actions>
          <RouterLink :to="{ name: 'programs' }" class="btn btn-secondary">
            <IconListDetails :size="18" stroke-width="2" aria-hidden="true" />
            전체 공고 보기
          </RouterLink>
          <RouterLink :to="{ name: 'programs-recommended' }" class="btn btn-secondary">
            <IconTargetArrow :size="18" stroke-width="2" aria-hidden="true" />
            맞춤 추천 보기
          </RouterLink>
        </template>
      </EmptyState>
      <ApplicationRecordTable v-else :records="records" caption="관심 사업 목록" />
    </SectionCard>
  </div>
</template>
