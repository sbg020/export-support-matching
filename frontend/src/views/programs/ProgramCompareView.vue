<script setup lang="ts">
/**
 * 공고 비교 (기업 맞춤 지원사업 > 공고 비교). 경로 /programs/compare, 선택은 ?compare=ID,ID 와 맞물린다.
 */
import PageHeader from '@/components/layout/PageHeader.vue'
import CompareSection from '@/components/programs/CompareSection.vue'
</script>

<template>
  <div class="page">
    <PageHeader
      title="공고 비교"
    />
    <CompareSection />
  </div>
</template>
