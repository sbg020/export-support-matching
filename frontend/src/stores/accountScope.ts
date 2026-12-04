/*
 * 계정별 저장 범위 적용 (revision_03 테스트 계정).
 *
 * 서버 DB가 없어 기업 프로필과 직접 확인 답은 이 브라우저(localStorage)에만 저장한다.
 * - 테스트 계정(역할 test)으로 로그인하면 그 계정 전용 키를 쓴다. 그 키가 비어 있을 때만 테스트 프로필
 *   (src/data/testAccountProfile.ts)을 넣는다. 시연 중에 고친 값은 다시 로그인해도 덮어쓰지 않는다.
 * - 비로그인과 관리자 계정(그 밖의 계정 포함)은 기존 키를 그대로 쓴다. 테스트 계정은 기존 키를 읽거나 바꾸지 않는다.
 * - 초기화(resetTestAccountData)는 테스트 계정 키만 테스트 프로필 값으로 다시 덮어쓴다.
 * - 시연 계정은 서버가 준 프로필 이름(user.profile)으로 넣을 프로필을 고른다. 'efuture' = 시연용 기업 '이퓨쳐'(USER).
 *   임시 기록(나의 사업 관리·서류함)은 계정마다 따로 둔다: TEST = testAccountRecords.ts, 이퓨쳐 = efutureAccountRecords.ts.
 *   'user2'~'user8' = 실제 지원 사례 시연 계정 USER2~USER8 (caseAccountProfiles.ts). 임시 기록은 넣지 않는다(빈 목록).
 * - 임시 기록 표시 키는 v2다(2026-11-28 기록 보완). v2 표시가 없으면 한 번 새 기록으로 바꾸고 표시를 남긴다.
 */
import type { CompanyProfile } from '@/types/profile'
import type { CommonCheckKey } from '@/types/program'
import type { CommonCheckAnswer } from '@/types/selfCheck'
import { createEfutureCommonChecks, createEfutureProfile } from '@/data/efutureAccountProfile'
import { createTestAccountCommonChecks, createTestAccountProfile } from '@/data/testAccountProfile'
import { createTestAccountDocuments, createTestAccountRecords } from '@/data/testAccountRecords'
import { createEfutureDocuments, createEfutureRecords } from '@/data/efutureAccountRecords'
import { CASE_ACCOUNT_KEYS, createCaseCommonChecks, createCaseProfile } from '@/data/caseAccountProfiles'
import type { ApplicationRecord, DocumentRecord } from '@/types/tracking'
import { getLocalStorage } from '@/lib/storage'
import { scopeOfUser, scopedStorageKey, type StorageScope } from '@/lib/storageScope'
import { useProfileStore } from './profileStore'
import { useSelfChecks } from './selfCheckStore'
import { useApplicationStore } from './applicationStore'
import { useTrackingStore } from './trackingStore'

interface AccountSeed {
  profile: () => CompanyProfile
  commonChecks: () => Partial<Record<CommonCheckKey, CommonCheckAnswer>>
  /** 나의 사업 관리 임시 기록 */
  records: () => ApplicationRecord[]
  /** 서류함 임시 기록 */
  documents: () => DocumentRecord[]
}

const TEST_SEED: AccountSeed = {
  profile: createTestAccountProfile,
  commonChecks: createTestAccountCommonChecks,
  records: createTestAccountRecords,
  documents: createTestAccountDocuments,
}

/** 서버가 준 시연 프로필 이름 → 넣을 값. 이름이 없거나 모르는 이름이면 TEST 프로필 */
const DEMO_SEEDS: Record<string, AccountSeed> = {
  efuture: {
    profile: createEfutureProfile,
    commonChecks: createEfutureCommonChecks,
    records: createEfutureRecords,
    documents: createEfutureDocuments,
  },
  ...Object.fromEntries(
    CASE_ACCOUNT_KEYS.map((key): [string, AccountSeed] => [
      key,
      { profile: () => createCaseProfile(key), commonChecks: createCaseCommonChecks, records: () => [], documents: () => [] },
    ]),
  ),
}

/** 지금 범위의 시연 값 (초기화에 쓴다) */
let activeSeed: AccountSeed | null = null

export function seedOfUser(user: { role: string; profile?: string } | null): AccountSeed | null {
  if (user?.role !== 'test') return null
  return (user.profile ? DEMO_SEEDS[user.profile] : undefined) ?? TEST_SEED
}

/** 테스트 계정 임시 기록(나의 사업 관리·서류함)을 넣었는지 표시하는 키. v1 기록은 빈칸이 많아 v2에서, v2의 N055는 정답세트 P214로 대체되어(2026-12-01) v3에서 한 번 바꾼다 */
export const TEST_SEED_FLAG_KEY = 'esm.testSeed.v3'

/**
 * 테스트 계정으로 처음 로그인할 때(또는 v3 표시가 없을 때) 한 번만 임시 기록을 넣는다.
 * 표시 키가 있으면(이미 넣었으면) 아무것도 하지 않는다. 그 뒤 사용자가 지우거나 바꾼 기록을 다시 살려내지 않는다.
 */
function seedTestAccountRecordsOnce(scope: StorageScope, seed: AccountSeed): void {
  const storage = getLocalStorage()
  if (!storage) return
  const flagKey = scopedStorageKey(TEST_SEED_FLAG_KEY, scope)
  try {
    if (storage.getItem(flagKey) !== null) return
  } catch {
    return
  }
  const applications = useApplicationStore()
  const tracking = useTrackingStore()
  applications.replaceAll(seed.records())
  tracking.replaceAll(seed.documents())
  try {
    storage.setItem(flagKey, JSON.stringify({ records: true, documents: true }))
  } catch {
    // 표시를 못 남기면 다음 로그인에 다시 확인한다 (기록이 있으면 넣지 않는다)
  }
}

/** 로그인 상태가 바뀔 때마다 부른다. 같은 범위면 아무것도 하지 않는다 */
export function applyAccountScope(user: { id: string; role: string; profile?: string } | null): void {
  const scope = scopeOfUser(user)
  const seed = scope.kind === 'test-account' ? seedOfUser(user) : null
  activeSeed = seed
  useProfileStore().activateScope(scope, seed ? seed.profile : null)
  useSelfChecks().activateScope(scope, seed ? seed.commonChecks : null)
  useApplicationStore().activateScope(scope)
  useTrackingStore().activateScope(scope)
  if (seed) seedTestAccountRecordsOnce(scope, seed)
}

/** 테스트 계정의 기업 프로필과 직접 확인 답을 그 계정의 처음 값(TEST·이퓨쳐·USER2~8)으로 다시 덮어쓴다. 테스트 계정이 아니면 false */
export function resetTestAccountData(): boolean {
  const profile = useProfileStore()
  if (profile.state.scope.kind !== 'test-account') return false
  const seed = activeSeed ?? TEST_SEED
  profile.replaceProfile(seed.profile())
  profile.resetMeta()
  profile.saveToDevice()
  useSelfChecks().replaceAll({ common: seed.commonChecks(), programs: {} })
  return true
}
