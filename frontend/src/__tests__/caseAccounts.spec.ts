/*
 * 실제 지원 사례 시연 계정 USER2~USER8 (역할 test): 로그인하면 계정별 프로필이 들어간다 (2026-12-04)
 */
import { describe, expect, it } from 'vitest'
import { assessProfile, PROFILE_STORAGE_KEY } from '@/lib/profile'
import { diagnoseExportStage } from '@/lib/engine/diagnosis'
import { financeArchetype } from '@/lib/engine/fitV1'
import { evaluateAll } from '@/lib/engine/evaluateAll'
import { SITE_TODAY } from '@/lib/siteClock'
import { CASE_ACCOUNT_KEYS, createCaseCommonChecks, createCaseProfile } from '@/data/caseAccountProfiles'
import { applyAccountScope } from '@/stores/accountScope'
import { useProfileStore } from '@/stores/profileStore'
import { useApplicationStore } from '@/stores/applicationStore'
import { useTrackingStore } from '@/stores/trackingStore'
import { loadPublishedSnapshot } from '@/repositories/publishedProgramRepository'
import { normalizeProgram } from '@/lib/programQuery'

describe('USER2~USER8 시연 계정', () => {
  it('로그인하면 계정별 프로필(입력 완료)이 그 계정 전용 키에 들어가고, 임시 기록은 비어 있다', async () => {
    localStorage.clear()
    applyAccountScope(null)
    const programs = (await loadPublishedSnapshot()).notices.map((raw) => normalizeProgram(raw))
    const rows: string[] = []
    const archetypes: Record<string, string | null> = {}
    for (const key of CASE_ACCOUNT_KEYS) {
      const id = key.toUpperCase()
      applyAccountScope({ id, role: 'test', profile: key })
      const profile = useProfileStore().state.profile
      const expected = createCaseProfile(key)
      expect(profile).toEqual(expected)
      expect(assessProfile(profile).status).toBe('complete')
      expect(localStorage.getItem(`${PROFILE_STORAGE_KEY}:account:${id}`)).not.toBeNull()
      expect(useApplicationStore().records.value).toEqual([])
      expect(useTrackingStore().documents.value).toEqual([])

      const stage = diagnoseExportStage(profile, { asOf: SITE_TODAY })?.stage ?? null
      const archetype = financeArchetype(profile, stage)
      const set = evaluateAll(programs, profile, { asOf: SITE_TODAY, selfChecks: { common: createCaseCommonChecks(), programs: {} } })
      const counts = { eligible: 0, 'needs-check': 0, ineligible: 0 }
      for (const e of set.byId.values()) if (e.eligibility) counts[e.eligibility.status] += 1
      rows.push(`${id} | ${profile.companyName} | ${stage} | ${archetype.clusterName ?? `(${archetype.reason})`} | ${counts.eligible} · ${counts['needs-check']} · ${counts.ineligible}`)
      archetypes[key] = archetype.archetype
    }
    expect(archetypes.user8).toBeNull() // 프레스티지바이오로직스: 영업이익률 −100% 미만이라 사전 분리
    console.info(`[USER2~8]\n${rows.join('\n')}`)
  })
})
