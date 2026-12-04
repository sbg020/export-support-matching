<script setup lang="ts">
/**
 * 별 다섯 개 별점. 채운 별은 노란색, 빈 별은 회색. 화면낭독기에는 '별점 5점 만점에 N점'으로 읽힌다.
 */
import { IconStarFilled } from '@tabler/icons-vue'

defineProps<{ value: number }>()
</script>

<template>
  <span class="star-rating" role="img" :aria-label="`별점 5점 만점에 ${value}점`">
    <IconStarFilled
      v-for="n in 5"
      :key="n"
      :size="15"
      aria-hidden="true"
      class="star-rating__star"
      :class="{ 'is-on': n <= value }"
    />
  </span>
</template>

<style scoped>
.star-rating {
  display: inline-flex;
  align-items: center;
  gap: 1px;
  white-space: nowrap;
  vertical-align: middle;
}

.star-rating__star {
  color: var(--color-border-strong);
}

.star-rating__star.is-on {
  color: var(--color-yellow);
}
</style>
