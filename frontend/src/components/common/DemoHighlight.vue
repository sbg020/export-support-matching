<script setup lang="ts">
/**
 * 발표 시연용 'Enter 키 강조 박스' (2026-12-09 사용자 요청).
 * 아래 화면에서 Enter를 누르면 정해진 카드에 빨간 테두리를 씌운다. 다른 화면에서는 아무 일도 하지 않는다.
 * - 기업 맞춤 지원사업: P083 카드 (토글)
 * - 공고 상세 /programs/P083: 공고 요약 → 신청 자격 → 원문·출처 → 모두 지움 → 다시 처음 (카드를 화면 가운데로 부드럽게 스크롤)
 * - 나의 사업 관리: '저장한 사업 목록' 카드 (토글) · 서류함: '내 서류' 카드 (토글) · 전체 공고: 왼쪽 필터 카드 (토글)
 * 테두리는 카드 위에 겹친 고정 위치 상자(pointer-events: none)라 레이아웃·카드 크기를 바꾸지 않는다.
 * 글자 입력칸·선택 상자·폼 안(로그인·검색)에서 누른 Enter는 건드리지 않는다. 주소(경로·탭 쿼리)가 바뀌면 초기화한다.
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

const DETAIL_PROGRAM_ID = 'P083'
const DETAIL_STEPS = ['section-summary', 'section-eligibility', 'section-source']

const route = useRoute()

type Mode = { kind: 'toggle'; find: () => HTMLElement | null } | { kind: 'steps'; ids: string[] }

const mode = computed<Mode | null>(() => {
  switch (route.name) {
    case 'programs-recommended':
      return { kind: 'toggle', find: () => visible(`[data-program-id="${DETAIL_PROGRAM_ID}"]`) }
    case 'program-detail':
      return route.params.id === DETAIL_PROGRAM_ID ? { kind: 'steps', ids: DETAIL_STEPS } : null
    case 'manage-programs':
      return { kind: 'toggle', find: () => visible('[data-demo-highlight="saved-list"]') }
    case 'manage-documents':
      return { kind: 'toggle', find: () => visible('[data-demo-highlight="my-documents"]') }
    case 'programs':
      return { kind: 'toggle', find: () => visible('[data-demo-highlight="program-filters"]') }
    default:
      return null
  }
})

/** 화면에 보이는 첫 요소 (모바일에서 숨긴 필터처럼 크기가 0이면 건너뜀) */
function visible(selector: string): HTMLElement | null {
  for (const el of document.querySelectorAll<HTMLElement>(selector)) {
    const rect = el.getBoundingClientRect()
    if (rect.width > 0 && rect.height > 0) return el
  }
  return null
}

const target = ref<HTMLElement | null>(null)
/** 상세 화면 단계: -1 = 테두리 없음, 0~2 = 단계 */
const step = ref(-1)
const box = ref<{ top: number; left: number; width: number; height: number; radius: string } | null>(null)

function reset() {
  target.value = null
  step.value = -1
  box.value = null
}

/** 입력 중이거나 폼 안이면 Enter를 원래대로 둔다 (로그인·검색 폼 Enter 유지) */
function isTypingTarget(el: EventTarget | null): boolean {
  if (!(el instanceof HTMLElement)) return false
  if (el.isContentEditable) return true
  if (el.closest('input, textarea, select, form, [role="dialog"]')) return true
  return false
}

function onKeydown(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.isComposing || event.repeat) return
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const current = mode.value
  if (!current || isTypingTarget(event.target)) return
  event.preventDefault()

  if (current.kind === 'toggle') {
    target.value = target.value ? null : current.find()
    return
  }
  const next = step.value + 1
  if (next >= current.ids.length) {
    reset()
    return
  }
  const el = document.getElementById(current.ids[next]!)
  step.value = next
  target.value = el
  el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

/** 테두리 상자를 대상 카드 위치에 맞춘다 (스크롤·창 크기·부드러운 스크롤 중에도 따라가도록 매 프레임) */
let frame = 0
function track() {
  const el = target.value
  if (el && el.isConnected) {
    const rect = el.getBoundingClientRect()
    box.value = {
      top: rect.top,
      left: rect.left,
      width: rect.width,
      height: rect.height,
      radius: getComputedStyle(el).borderTopLeftRadius || '0px',
    }
  } else {
    box.value = null
  }
  frame = requestAnimationFrame(track)
}

watch(target, (el) => {
  cancelAnimationFrame(frame)
  if (el) track()
  else box.value = null
})

// 경로·탭(쿼리)이 바뀌면 테두리와 단계를 지운다 (SPA 안 이동 포함)
watch(() => route.fullPath, reset)

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  cancelAnimationFrame(frame)
})
</script>

<template>
  <div
    v-if="box"
    class="demo-highlight"
    aria-hidden="true"
    :style="{
      top: `${box.top}px`,
      left: `${box.left}px`,
      width: `${box.width}px`,
      height: `${box.height}px`,
      '--demo-radius': box.radius,
    }"
  />
</template>

<style scoped>
/* 카드 바깥 6px에 빨간 테두리. 클릭은 아래 카드로 그대로 간다. 헤더(1030)·대화상자보다는 아래, 본문 카드보다는 위 */
.demo-highlight {
  position: fixed;
  z-index: 1020;
  pointer-events: none;
  outline: 4px solid #e5484d;
  outline-offset: 6px;
  border-radius: var(--demo-radius);
}
</style>
