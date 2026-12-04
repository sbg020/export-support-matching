<script setup lang="ts">
/**
 * 기업 인증 검색 입력 (자동완성 콤보박스, 2026-12-04).
 * - 글자를 입력하면 인증 목록(certifications.json, DB에서 내보냄)에서 이름·별칭이 맞는 항목을 보여 준다.
 * - ↑/↓로 고르고 Enter로 추가, Esc로 닫는다. 목록에 없으면 '직접 입력'으로 입력한 그대로 추가한다.
 * - 고른 인증은 아래에 칩으로 보이고 ×로 뺄 수 있다.
 */
import { computed, ref } from 'vue'
import { IconPlus, IconX } from '@tabler/icons-vue'
import { canonicalCertLabel, normalizeCertName, searchCertifications } from '@/lib/certifications'

const model = defineModel<string[]>({ required: true })

const props = withDefaults(
  defineProps<{
    id: string
    describedby?: string
    invalid?: boolean
  }>(),
  { describedby: undefined, invalid: false },
)

const query = ref('')
const open = ref(false)
const active = ref(-1)

const suggestions = computed(() => searchCertifications(query.value, model.value))
const trimmed = computed(() => query.value.trim())
/** 입력한 글자가 목록 이름과 정확히 같지 않으면 '직접 입력' 항목을 마지막에 둔다 */
const customOption = computed(() => {
  if (trimmed.value === '') return null
  const key = normalizeCertName(trimmed.value)
  if (suggestions.value.some((s) => s.keys.includes(key))) return null
  if (model.value.some((v) => normalizeCertName(v) === key)) return null
  return trimmed.value
})
const optionCount = computed(() => suggestions.value.length + (customOption.value ? 1 : 0))
const listId = computed(() => `${props.id}-listbox`)
const optionId = (i: number) => `${props.id}-option-${i}`
const expanded = computed(() => open.value && optionCount.value > 0)

function add(value: string) {
  const label = canonicalCertLabel(value)
  if (label === '') return
  const key = normalizeCertName(label)
  if (!model.value.some((v) => normalizeCertName(v) === key)) model.value = [...model.value, label]
  query.value = ''
  active.value = -1
  open.value = false
}

function remove(value: string) {
  model.value = model.value.filter((item) => item !== value)
}

function pick(index: number) {
  if (index < suggestions.value.length) add(suggestions.value[index]!.label)
  else if (customOption.value) add(customOption.value)
}

function onInput() {
  open.value = true
  active.value = -1
}

function onKeydown(event: KeyboardEvent) {
  if (event.isComposing) return
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    if (optionCount.value === 0) return
    event.preventDefault()
    open.value = true
    const step = event.key === 'ArrowDown' ? 1 : -1
    active.value = (active.value + step + optionCount.value) % optionCount.value
  } else if (event.key === 'Enter') {
    event.preventDefault()
    if (expanded.value && active.value >= 0) pick(active.value)
    else if (trimmed.value !== '') add(trimmed.value)
  } else if (event.key === 'Escape') {
    if (open.value) {
      event.preventDefault()
      open.value = false
      active.value = -1
    }
  }
}

function onBlur() {
  // 항목을 마우스로 누르는 동안(mousedown) 닫히지 않도록 pick은 mousedown에서 처리한다
  open.value = false
  active.value = -1
}
</script>

<template>
  <div class="cert-search">
    <div class="cert-search__row">
      <div class="cert-search__field">
        <input
          :id="id"
          v-model="query"
          class="form-control"
          :class="{ 'is-invalid': invalid }"
          type="text"
          role="combobox"
          autocomplete="off"
          aria-autocomplete="list"
          :aria-expanded="expanded"
          :aria-controls="listId"
          :aria-activedescendant="expanded && active >= 0 ? optionId(active) : undefined"
          :aria-describedby="describedby"
          :aria-invalid="invalid || undefined"
          placeholder="예: 벤처, 이노비즈, HACCP"
          @input="onInput"
          @focus="open = trimmed !== ''"
          @keydown="onKeydown"
          @blur="onBlur"
        />
        <ul v-show="expanded" :id="listId" class="cert-search__list" role="listbox" aria-label="인증 검색 결과">
          <li
            v-for="(s, i) in suggestions"
            :id="optionId(i)"
            :key="s.label"
            class="cert-search__option"
            :class="{ 'is-active': i === active }"
            role="option"
            :aria-selected="i === active"
            @mousedown.prevent="pick(i)"
          >
            <span class="cert-search__label">{{ s.label }}</span>
            <span class="cert-search__category">{{ s.category }}</span>
          </li>
          <li
            v-if="customOption"
            :id="optionId(suggestions.length)"
            class="cert-search__option cert-search__option--custom"
            :class="{ 'is-active': active === suggestions.length }"
            role="option"
            :aria-selected="active === suggestions.length"
            @mousedown.prevent="pick(suggestions.length)"
          >
            <span class="cert-search__label">'{{ customOption }}' 직접 입력</span>
            <span class="cert-search__category">목록에 없음</span>
          </li>
        </ul>
      </div>
      <button type="button" class="btn btn-secondary" :disabled="trimmed === ''" @click="add(trimmed)">
        <IconPlus :size="18" stroke-width="2" aria-hidden="true" />
        추가
      </button>
    </div>
    <ul v-if="model.length > 0" class="cert-search__chips" aria-label="보유 인증 목록">
      <li v-for="item in model" :key="item" class="cert-search__chip">
        <span>{{ item }}</span>
        <button type="button" class="cert-search__remove" :aria-label="`${item} 삭제`" @click="remove(item)">
          <IconX :size="14" stroke-width="2.2" aria-hidden="true" />
        </button>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.cert-search__row {
  display: flex;
  gap: var(--space-2);
}

.cert-search__field {
  position: relative;
  flex: 1;
  min-width: 0;
}

.cert-search__list {
  position: absolute;
  z-index: 20;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  max-height: 280px;
  margin: 0;
  padding: 4px;
  overflow-y: auto;
  list-style: none;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-md);
}

.cert-search__option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: 8px 10px;
  border-radius: 8px;
  cursor: pointer;
}

.cert-search__option.is-active,
.cert-search__option:hover {
  background: var(--color-primary-soft);
}

.cert-search__label {
  color: var(--color-heading);
  font-weight: var(--fw-semibold);
}

.cert-search__category {
  flex-shrink: 0;
  font-size: var(--fs-xs);
  color: var(--color-text-muted);
}

.cert-search__option--custom .cert-search__label {
  font-weight: var(--fw-regular);
}

.cert-search__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: var(--space-3) 0 0;
  padding: 0;
  list-style: none;
}

.cert-search__chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 6px 4px 12px;
  border-radius: var(--radius-pill);
  background: var(--color-primary-soft);
  color: var(--color-primary-strong);
  font-size: var(--fs-sm);
  font-weight: var(--fw-semibold);
}

.cert-search__remove {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: inherit;
  cursor: pointer;
}

.cert-search__remove:hover {
  background: rgba(31, 99, 219, 0.12);
}
</style>
