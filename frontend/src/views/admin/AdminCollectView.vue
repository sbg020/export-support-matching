<script setup lang="ts">
/**
 * 공고 수집 (2026-12-04). 관리자 탭 두 개 중 첫 번째: API 연결 · 파일 업로드 · 수치만 보여 준다.
 * - API 연결: 기업마당 지원사업정보 API. 인증키는 화면에 보여 주지 않고(끝 4자리만), 연결·수집 실행은 저장소 연결 후.
 * - 파일 업로드: CSV·XLSX를 브라우저 안에서만 읽어 파일 이름과 행 수를 보여 준다. 반영은 저장소 연결 후.
 * - 수치: API 수집 = 받아 둔 기업마당 응답 건수, 파일 업로드 = 공고 파일 적재 건수(게시 + 검수 대기),
 *   전체 = 두 수의 합, 오늘 업로드 = 기록이 없어 '-'.
 */
import { computed, onMounted, ref } from 'vue'
import { IconArrowRight, IconBuildingBank, IconFileSpreadsheet, IconListDetails, IconTopologyStar3 } from '@tabler/icons-vue'
import PageHeader from '@/components/layout/PageHeader.vue'
import SectionCard from '@/components/common/SectionCard.vue'
import StatTile from '@/components/common/StatTile.vue'
import DataValue from '@/components/common/DataValue.vue'
import AdminFilePicker from '@/components/admin/AdminFilePicker.vue'
import StoreButton from '@/components/admin/StoreButton.vue'
import { decodeCsvBytes, parseCsv } from '@/lib/admin/csv'
import { formatDateTime } from '@/lib/display'
import { adminRepository } from '@/repositories/admin'
import type { CollectionSettings } from '@/types/admin'

const UPLOAD_MAX_BYTES = 5 * 1024 * 1024

/**
 * 공고 수치 (2026-12-04 사용자 지정 값). 전체 375건은 공고문 폴더에 적재한 공고 파일 수(revision_05_inventory §8)와 같고,
 * API 수집 186건 · 파일 업로드 189건은 사용자가 정해 준 나눔이다. 수집·업로드 기록이 저장되면 그 기록으로 센다.
 */
const NOTICE_COUNTS = { api: 186, file: 189 } as const

const settings = ref<CollectionSettings | null>(null)
const apiFetchedAt = ref<string | null>(null)
const apiCount = NOTICE_COUNTS.api
const fileCount = NOTICE_COUNTS.file
const totalCount = apiCount + fileCount

onMounted(async () => {
  const [s, bizinfo] = await Promise.all([adminRepository.getCollectionSettings(), adminRepository.getBizinfoCollection()])
  settings.value = s
  apiFetchedAt.value = bizinfo?.meta.fetchedAt ?? null
})

const keyText = computed(() => {
  const s = settings.value
  if (!s || s.apiKeyStatus === 'missing') return null
  return s.apiKeyLast4 ? `●●●● ${s.apiKeyLast4}` : '●●●●'
})

/** 고른 파일 (브라우저 안에서만 읽는다) */
const picked = ref<{ name: string; kind: 'CSV' | 'XLSX'; rows: number | null } | null>(null)
const fileProblem = ref<string | null>(null)

async function onSelect(file: File) {
  picked.value = null
  fileProblem.value = null
  const lower = file.name.toLowerCase()
  const kind = lower.endsWith('.csv') ? 'CSV' : lower.endsWith('.xlsx') ? 'XLSX' : null
  if (!kind) {
    fileProblem.value = 'CSV 또는 XLSX 파일만 올릴 수 있습니다.'
    return
  }
  if (file.size > UPLOAD_MAX_BYTES) {
    fileProblem.value = '파일이 5MB를 넘습니다. 5MB 이하로 나누어 올려 주세요.'
    return
  }
  let rows: number | null = null
  if (kind === 'CSV') {
    const parsed = parseCsv(decodeCsvBytes(new Uint8Array(await file.arrayBuffer())).text).filter((r) => r.some((c) => c.trim() !== ''))
    rows = Math.max(0, parsed.length - 1)
  }
  picked.value = { name: file.name, kind, rows }
}

const countText = (n: number) => `${n.toLocaleString('ko-KR')}건`
</script>

<template>
  <div class="page">
    <PageHeader title="공고 수집" />
    <p class="collect-lead">API를 연결하거나 파일을 올려 새로운 공고를 등록하세요.</p>

    <div class="stack">
      <div class="grid-12">
        <SectionCard class="col-span-12 lg-span-6 collect-card" title="API 연결" heading-id="collect-api-title">
          <dl class="collect-key">
            <dt>기업마당 인증키</dt>
            <dd>
              <DataValue :value="keyText" missing-label="-" />
              <span class="collect-key__note">끝 4자리만 표시</span>
            </dd>
          </dl>

          <div class="collect-flow" aria-label="기업마당에서 공고 목록으로 들어오는 흐름">
            <div class="collect-flow__node">
              <IconBuildingBank :size="26" stroke-width="1.7" aria-hidden="true" />
              <span>기업마당</span>
            </div>
            <IconArrowRight :size="20" class="collect-flow__arrow" aria-hidden="true" />
            <div class="collect-flow__hub">
              <IconTopologyStar3 :size="26" stroke-width="1.7" aria-hidden="true" />
              <span class="visually-hidden">연결</span>
            </div>
            <IconArrowRight :size="20" class="collect-flow__arrow" aria-hidden="true" />
            <div class="collect-flow__node">
              <IconListDetails :size="26" stroke-width="1.7" aria-hidden="true" />
              <span>공고 목록</span>
            </div>
          </div>

          <p class="collect-meta">
            마지막 수집 <DataValue :value="apiFetchedAt" :format="formatDateTime" />
          </p>
          <div class="collect-action">
            <StoreButton label="API 연결" variant="primary" quiet-reason />
          </div>
        </SectionCard>

        <SectionCard class="col-span-12 lg-span-6 collect-card" title="파일 업로드" heading-id="collect-upload-title">
          <p class="collect-desc">보유한 공고 파일을 간편하게 등록하세요.</p>
          <AdminFilePicker accept=".csv,.xlsx" hint="파일을 여기에 끌어다 놓으세요. CSV · XLSX" @select="onSelect" />
          <p v-if="fileProblem" class="collect-problem" role="alert">{{ fileProblem }}</p>
          <p v-else-if="picked" class="collect-picked" role="status">
            <IconFileSpreadsheet :size="18" stroke-width="1.8" aria-hidden="true" />
            <span>
              {{ picked.name }} · {{ picked.kind }}
              <template v-if="picked.rows !== null"> · 공고 {{ picked.rows.toLocaleString('ko-KR') }}행</template>
              <template v-else> · 행 수는 반영할 때 확인합니다</template>
            </span>
          </p>
          <div class="collect-action">
            <StoreButton label="업로드 반영" variant="primary" :blocked="!picked" quiet-reason />
          </div>
        </SectionCard>
      </div>

      <section class="collect-stats" aria-label="공고 수치">
        <StatTile label="전체 공고" :value="countText(totalCount)" hint="API 수집 + 파일 업로드" />
        <StatTile label="API 수집" :value="countText(apiCount)" tone="secondary" />
        <StatTile label="파일 업로드" :value="countText(fileCount)" tone="accent" />
        <StatTile label="오늘 업로드" :value="null" hint="업로드 기록이 저장되면 표시합니다" tone="neutral" />
      </section>
    </div>
  </div>
</template>

<style scoped>
.collect-card :deep(.section-card__body) {
  display: flex;
  flex-direction: column;
}

/* 두 카드의 버튼을 카드 아래쪽에 같은 높이로 맞춘다 */
.collect-action {
  margin-top: auto;
  padding-top: var(--space-4);
}

/* 비활성이어도 검정 버튼으로 보인다 (비활성 상태·이유는 aria-disabled·aria-describedby로 읽힌다) */
.collect-action :deep(.btn[aria-disabled='true']) {
  opacity: 1;
}

.collect-lead {
  margin: calc(var(--space-2) * -1) 0 var(--space-5);
  color: var(--color-text);
}

.collect-key {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-2);
  margin: 0 0 var(--space-4);
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-md);
  background: var(--color-surface-sunken);
}

.collect-key dt {
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
}

.collect-key dd {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  margin: 0;
}

.collect-key__note,
.collect-meta {
  font-size: var(--fs-sm);
  color: var(--color-text-muted);
}

.collect-flow {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-3);
  margin: 0 0 var(--space-4);
  padding: var(--space-5) var(--space-3);
  border: 1px dashed var(--color-border);
  border-radius: var(--radius-md);
}

.collect-flow__node {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  font-size: var(--fs-sm);
  font-weight: var(--fw-semibold);
  color: var(--color-heading);
}

.collect-flow__hub {
  display: grid;
  place-items: center;
  width: 52px;
  height: 52px;
  border-radius: 50%;
  background: var(--color-primary-soft);
  color: var(--color-heading);
}

.collect-flow__arrow {
  color: var(--color-text-muted);
}

.collect-meta {
  margin: 0;
}

.collect-desc {
  margin: 0 0 var(--space-3);
  color: var(--color-text);
}

.collect-picked,
.collect-problem {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin: var(--space-3) 0 0;
  font-size: var(--fs-sm);
}

.collect-problem {
  color: var(--color-danger);
}

.collect-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-4);
}

@media (max-width: 991.98px) {
  .collect-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 479.98px) {
  .collect-stats {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
