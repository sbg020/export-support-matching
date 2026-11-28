<script setup lang="ts">
/** 사이트 하단: 서비스 이름과 그 옆의 개발자 안내 링크 */
import { APP_NAME } from '@/constants/navigation'
</script>

<template>
  <footer class="site-footer">
    <div class="site-footer__inner">
      <p class="site-footer__name">{{ APP_NAME }}</p>
      <RouterLink to="/developers" class="site-footer__link">개발자 안내 (공개 API)</RouterLink>
    </div>
  </footer>
</template>

<style scoped>
.site-footer {
  border-top: 1px solid var(--color-border);
  background: var(--color-surface);
}

.site-footer__inner {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--space-2) var(--space-5);
  max-width: var(--content-max);
  margin: 0 auto;
  padding: var(--space-6) var(--page-gutter);
}

.site-footer__name {
  margin: 0;
  font-size: var(--fs-lg);
  font-weight: var(--fw-bold);
  color: var(--color-heading);
}

.site-footer__link {
  font-size: var(--fs-base);
  color: var(--color-text);
  text-decoration: underline;
}
</style>
