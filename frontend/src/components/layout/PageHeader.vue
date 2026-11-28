<script setup lang="ts">
/** 페이지 제목, 그 아래 현재 섹션의 하위 메뉴(SectionNav). 제목 아래 설명 문장은 두지 않는다 */
import SectionNav from './SectionNav.vue'

withDefaults(
  defineProps<{
    title: string
    eyebrow?: string
  }>(),
  { eyebrow: undefined },
)
</script>

<template>
  <header class="page-header">
    <div class="page-header__main">
      <div class="page-header__titles">
        <p v-if="eyebrow" class="section-eyebrow">{{ eyebrow }}</p>
        <h1 class="page-header__title">{{ title }}</h1>
        <div v-if="$slots.meta" class="page-header__meta"><slot name="meta" /></div>
      </div>
      <div v-if="$slots.actions" class="page-header__actions">
        <slot name="actions" />
      </div>
    </div>
    <SectionNav />
  </header>
</template>

<style scoped>
.page-header {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  margin-bottom: var(--card-gap);
}

.page-header__main {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-4);
}

.page-header__titles {
  flex: 1 1 420px;
  min-width: 0;
}

.page-header__title {
  margin: 0;
  font-size: 1.875rem; /* 30px */
}

.page-header__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-3);
}

.page-header__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

@media (max-width: 575.98px) {
  .page-header__title {
    font-size: 1.5rem; /* 24px */
  }
  .page-header__actions {
    width: 100%;
  }
}
</style>
