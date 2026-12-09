<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import AppHeader from '@/components/layout/AppHeader.vue'
import AdminHeader from '@/components/layout/AdminHeader.vue'
import MobileNavDrawer from '@/components/layout/MobileNavDrawer.vue'
import SiteFooter from '@/components/layout/SiteFooter.vue'
import ToastRegion from '@/components/common/ToastRegion.vue'
import AssistantWidget from '@/components/assistant/AssistantWidget.vue'
import DemoHighlight from '@/components/common/DemoHighlight.vue'

const router = useRouter()
const route = useRoute()
const menuOpen = ref(false)
/** 관리자 화면은 관리자 헤더와 관리자 메뉴 서랍을 쓴다 (REVISION_04 §6.1) */
const adminLayout = computed(() => route.meta.layout === 'admin')
const mainRef = ref<HTMLElement | null>(null)

function skipToMain() {
  mainRef.value?.focus()
}

// 페이지가 바뀌면 본문으로 포커스를 옮겨 키보드·화면낭독기 사용자가 새 페이지를 바로 읽게 한다.
// 해시(#compare 등)로 특정 영역에 가는 경우에는 그 영역 스크롤을 방해하지 않는다.
router.afterEach((to, from) => {
  if (from.matched.length > 0 && to.path !== from.path && !to.hash) {
    void nextTick(() => mainRef.value?.focus({ preventScroll: true }))
  }
})
</script>

<template>
  <a class="skip-link" href="#main-content" @click.prevent="skipToMain">본문 바로가기</a>
  <!-- 헤더 · 본문 · 바닥글을 위에서 아래로 쌓는다 (REVISION_03 §3.5). 주 메뉴는 헤더 한 줄에 있다 -->
  <div class="app-shell">
    <AdminHeader v-if="adminLayout" :menu-open="menuOpen" @open-menu="menuOpen = true" />
    <AppHeader v-else :menu-open="menuOpen" @open-menu="menuOpen = true" />
    <main id="main-content" ref="mainRef" class="app-main" tabindex="-1">
      <RouterView />
    </main>
    <SiteFooter />
  </div>
  <MobileNavDrawer v-model:open="menuOpen" :variant="adminLayout ? 'admin' : 'user'" />
  <ToastRegion />
  <!-- 발표 시연용 Enter 키 강조 박스 (정해진 화면에서만 동작) -->
  <DemoHighlight />
  <!-- 공고 도우미: 로그인한 사용자 화면에만 (REVISION_05 §8) -->
  <AssistantWidget v-if="!adminLayout" />
</template>

<style scoped>
.app-shell {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
}

.app-main {
  flex: 1;
  outline: none;
}
</style>
