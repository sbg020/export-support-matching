/*
 * 기업 인증·지정 (2026-12-04, EC_기업인증요소_목록.xlsx → DB → certifications.json)
 * - 기업 프로필 '신청 전 확인'의 인증 검색(자동완성) 목록
 * - 공고 상세의 '기업 인증 요소' (필수 자격 · 기업 유형 · 제품·해외규격 인증 조건 · 가점·우대)
 * - 적합도 fit-v1.2의 기업 인증 요소: 공고 가점 인증 중 보유한 비율
 * 프로필에는 인증 이름(목록 이름 또는 직접 입력한 이름)을 저장한다.
 */
import data from '@/data/published/certifications.json'
import type { CompanyProfile } from '@/types/profile'
import type { Program } from '@/types/program'

export type NoticeCertKind = 'required' | 'company-type' | 'condition' | 'bonus'

export interface CertificationEntry {
  no: number
  category: string
  name: string
  label: string
  relatedNotices: string | null
  note: string | null
  selectable: boolean
  aliases: string[]
}

export interface NoticeCertItem {
  rowId: string
  programId: string
  kind: NoticeCertKind
  ruleKind: string | null
  item: string
  effect: string | null
  evidence: string | null
  page: number | null
  reviewStatus: string | null
  certNos: number[]
}

export interface ResolvedNoticeCertItem extends NoticeCertItem {
  /** 이 항목에 든 인증 이름 (목록 이름, 중복 제거) */
  certLabels: string[]
}

export const NOTICE_CERT_KIND_LABEL: Record<NoticeCertKind, string> = {
  required: '필수 자격',
  'company-type': '기업 유형',
  condition: '제품·해외규격 인증 조건',
  bonus: '가점·우대',
}

export const CERTIFICATION_SOURCE = data.meta.source

const ENTRIES = data.certifications as CertificationEntry[]
const ITEMS = data.noticeItems as NoticeCertItem[]
const BY_NO = new Map(ENTRIES.map((c) => [c.no, c]))

/** 비교용: 공백·괄호·가운뎃점·쉼표를 빼고 영문은 대문자 */
export function normalizeCertName(value: string): string {
  return value.replace(/[\s()（）·・,.\-_/]/g, '').toUpperCase()
}

/** 검색 목록 (같은 이름은 한 번만, 목록 순서) */
export interface CertificationOption {
  label: string
  category: string
  /** 검색에 쓰는 이름들 (이름·원래 표기·별칭) */
  keys: string[]
}

export const CERTIFICATION_OPTIONS_MASTER: CertificationOption[] = (() => {
  const out = new Map<string, CertificationOption>()
  for (const c of ENTRIES) {
    if (!c.selectable) continue
    const existing = out.get(c.label)
    const keys = [c.label, c.name, ...c.aliases].map(normalizeCertName)
    if (existing) existing.keys = [...new Set([...existing.keys, ...keys])]
    else out.set(c.label, { label: c.label, category: c.category.replace(/^가점 · /, ''), keys: [...new Set(keys)] })
  }
  return [...out.values()]
})()

const CANONICAL = (() => {
  const map = new Map<string, string>()
  for (const option of CERTIFICATION_OPTIONS_MASTER) for (const key of option.keys) if (!map.has(key)) map.set(key, option.label)
  return map
})()

/** 직접 입력한 이름을 목록 이름으로 바꾼다 (목록에 없으면 입력값 그대로, 앞뒤 공백 제거) */
export function canonicalCertLabel(value: string): string {
  const trimmed = value.trim()
  return CANONICAL.get(normalizeCertName(trimmed)) ?? trimmed
}

/** 자동완성 검색: 이름이 검색어로 시작하는 항목 → 포함하는 항목 순. 이미 고른 이름은 뺀다 */
export function searchCertifications(query: string, exclude: string[] = [], limit = 8): CertificationOption[] {
  const q = normalizeCertName(query)
  if (q === '') return []
  const skip = new Set(exclude.map(normalizeCertName))
  const starts: CertificationOption[] = []
  const contains: CertificationOption[] = []
  for (const option of CERTIFICATION_OPTIONS_MASTER) {
    if (skip.has(normalizeCertName(option.label))) continue
    if (option.keys.some((k) => k.startsWith(q))) starts.push(option)
    else if (option.keys.some((k) => k.includes(q))) contains.push(option)
  }
  return [...starts, ...contains].slice(0, limit)
}

/** 예전 선택지 코드(2026-12-04 이전 프로필) → 인증 이름 */
export const LEGACY_CERT_CODE_LABEL: Record<string, string> = {
  venture: '벤처기업',
  innobiz: '이노비즈',
  mainbiz: '메인비즈',
  'export-promising': '수출유망중소기업',
  women: '여성기업',
  disabled: '장애인기업',
  social: '사회적기업',
  'research-institute': '기업부설연구소',
}

/** 저장된 인증 목록을 정리한다: 예전 코드 → 이름, 목록 이름으로 맞춤, 빈 값·중복 제거, 길이·개수 제한 */
export function normalizeCertificationList(values: string[]): string[] {
  const out: string[] = []
  const seen = new Set<string>()
  for (const raw of values) {
    const label = canonicalCertLabel(LEGACY_CERT_CODE_LABEL[raw] ?? raw).slice(0, 60)
    const key = normalizeCertName(label)
    if (key === '' || seen.has(key)) continue
    seen.add(key)
    out.push(label)
    if (out.length >= 40) break
  }
  return out
}

/** 공고(또는 상위 공고)의 인증 항목. 가점 시트 공고ID가 세부사업(P004-02)이면 그 세부사업에만 붙는다 */
export function noticeCertItems(program: Pick<Program, 'id'> & { parentId?: string | null }): ResolvedNoticeCertItem[] {
  const ids = new Set([program.id, program.parentId ?? program.id])
  return ITEMS.filter((item) => ids.has(item.programId)).map((item) => ({
    ...item,
    certLabels: [...new Set(item.certNos.map((no) => BY_NO.get(no)?.label).filter((l): l is string => Boolean(l)))],
  }))
}

/** 적합도에 쓰는 공고의 가점 인증 이름 (가점·우대 항목에 든 인증, 중복 제거) */
export function noticeBonusCertLabels(program: Pick<Program, 'id'> & { parentId?: string | null }): string[] {
  return [...new Set(noticeCertItems(program).filter((i) => i.kind === 'bonus').flatMap((i) => i.certLabels))]
}

/** 기업이 보유한 인증 이름 (미입력 null, 보유하지 않음 []) */
export function profileCertLabels(profile: Pick<CompanyProfile, 'certificationStatus' | 'certifications' | 'certificationOther'>): string[] | null {
  if (profile.certificationStatus === null) return null
  if (profile.certificationStatus === 'none') return []
  const other = (profile.certificationOther ?? '').split(/[,/]/).map((s) => s.trim()).filter(Boolean)
  return normalizeCertificationList([...profile.certifications, ...other])
}

/** 공고 가점 인증 중 기업이 보유한 것 */
export function heldBonusCerts(bonusLabels: string[], held: string[]): string[] {
  const heldKeys = new Set(held.map(normalizeCertName))
  return bonusLabels.filter((label) => heldKeys.has(normalizeCertName(label)))
}
