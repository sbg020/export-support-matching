/*
 * 기업 인증 (2026-12-04): 인증 목록 검색 · 이름 정리 · 공고 인증 항목 · 적합도 기업 인증 요소(10%)
 */
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import data from '@/data/published/certifications.json'
import {
  CERTIFICATION_OPTIONS_MASTER,
  canonicalCertLabel,
  noticeBonusCertLabels,
  noticeCertItems,
  normalizeCertificationList,
  profileCertLabels,
  searchCertifications,
} from '@/lib/certifications'
import { computeFitV1Factors } from '@/lib/engine/fitV1'
import { createEmptyMeta, createEmptyProfile, deserializeProfile } from '@/lib/profile'
import { createTestAccountProfile } from '@/data/testAccountProfile'
import { diagnoseExportStage } from '@/lib/engine/diagnosis'
import { draftProgram } from '@/__tests__/fixtures'
import type { CompanyProfile } from '@/types/profile'
import CertificationSearchInput from '@/components/form/CertificationSearchInput.vue'

function certFactor(profile: CompanyProfile, id: string, parentId: string | null = null) {
  const program = draftProgram({ id, parentId, supportCategories: ['C13'] })
  return computeFitV1Factors(profile, program, { diagnosis: diagnoseExportStage(profile), asOf: '2026-10-20' }).find(
    (f) => f.key === 'certification',
  )!
}

const withCerts = (certifications: string[]): CompanyProfile => ({
  ...createTestAccountProfile(),
  certificationStatus: 'has',
  certifications,
  certificationOther: null,
})

describe('인증 목록 (DB → certifications.json)', () => {
  it('엑셀 전체 인증 목록 72개와 공고 인증 항목 54개(삭제 1건 제외)가 들어 있다', () => {
    expect(data.certifications).toHaveLength(72)
    expect(data.noticeItems).toHaveLength(54)
    expect(data.noticeItems.some((i) => i.rowId === 'P004-B06')).toBe(false)
  })

  it('검색 목록은 같은 인증을 한 번만 보여 주고, 조건 설명 행은 뺀다', () => {
    const labels = CERTIFICATION_OPTIONS_MASTER.map((o) => o.label)
    expect(new Set(labels).size).toBe(labels.length)
    expect(labels.filter((l) => l === '벤처기업')).toHaveLength(1)
    expect(labels).toContain('경북PRIDE기업')
    expect(labels).not.toContain('경북PRIDE')
    expect(labels).toContain('G-PASS 인증')
    expect(labels).not.toContain('같은 인증 타 기관 중복 지원')
  })

  it('자동완성: 앞부분이 맞는 이름을 먼저, 별칭으로도 찾고, 이미 고른 인증은 뺀다', () => {
    expect(searchCertifications('이노')[0]?.label).toBe('이노비즈')
    expect(searchCertifications('벤처').map((o) => o.label)).toContain('벤처기업')
    expect(searchCertifications('haccp')[0]?.label).toBe('HACCP')
    expect(searchCertifications('프라이드')[0]?.label).toBe('경북PRIDE기업')
    expect(searchCertifications('이노', ['이노비즈']).map((o) => o.label)).not.toContain('이노비즈')
    expect(searchCertifications('   ')).toEqual([])
  })

  it('직접 입력은 목록 이름으로 맞추고, 목록에 없으면 입력한 그대로 둔다', () => {
    expect(canonicalCertLabel(' 이노비즈(기술혁신형 중소기업) ')).toBe('이노비즈')
    expect(canonicalCertLabel('haccp 인증')).toBe('HACCP')
    expect(canonicalCertLabel('할랄 인증')).toBe('할랄 인증')
  })

  it('예전 프로필(선택지 코드·직접 입력 칸)은 이름 목록으로 옮긴다', () => {
    expect(normalizeCertificationList(['venture', 'innobiz', '벤처기업', ''])).toEqual(['벤처기업', '이노비즈'])
    const stored = deserializeProfile(
      JSON.stringify({
        version: 1,
        profile: { ...createEmptyProfile(), certificationStatus: 'has', certifications: ['women'], certificationOther: 'HACCP, 할랄 인증' },
        meta: createEmptyMeta(),
      }),
    )
    expect(stored?.profile.certifications).toEqual(['여성기업', 'HACCP', '할랄 인증'])
    expect(stored?.profile.certificationOther).toBeNull()
  })
})

describe('공고 인증 항목', () => {
  it('P122: 가점 4개 행, 가점 인증 11개', () => {
    const items = noticeCertItems({ id: 'P122' })
    expect(items.map((i) => i.rowId)).toEqual(['P122-B01', 'P122-B02', 'P122-B03', 'P122-B04'])
    expect(items[0]!.certLabels).toEqual(['이노비즈', '메인비즈', '벤처기업'])
    expect(noticeBonusCertLabels({ id: 'P122' })).toHaveLength(11)
  })

  it('P057의 필수 자격(경북PRIDE기업)은 세부사업 P057-01·02에도 붙는다', () => {
    const items = noticeCertItems({ id: 'P057-01', parentId: 'P057' })
    expect(items.map((i) => [i.rowId, i.kind])).toEqual([['P057-R01', 'required']])
    expect(noticeBonusCertLabels({ id: 'P057-01', parentId: 'P057' })).toEqual([])
  })

  it('필수 자격·인증 조건만 있는 공고는 가점 인증이 없다', () => {
    expect(noticeCertItems({ id: 'P103' })[0]?.kind).toBe('condition')
    expect(noticeBonusCertLabels({ id: 'P103' })).toEqual([])
  })
})

describe('적합도 기업 인증 요소 (10%)', () => {
  it('가점 인증 5개 공고(P125): 1개 보유 2점, 4개 보유 8점, 0개 0점', () => {
    expect(noticeBonusCertLabels({ id: 'P125' })).toEqual(['여성기업', '장애인기업', '사회적기업', '벤처기업', '김제시 청년기업'])
    const one = certFactor(withCerts(['벤처기업']), 'P125')
    expect(one.weight).toBe(0.1)
    expect(one.value).toBeCloseTo(0.2)
    expect(Math.round(one.value! * 10)).toBe(2)
    const four = certFactor(withCerts(['벤처기업', '여성기업', '장애인기업', '김제시 청년기업']), 'P125')
    expect(Math.round(four.value! * 10)).toBe(8)
    expect(four.reason).toBe('공고 가점 인증 5개 중 4개 보유: 여성기업, 장애인기업, 벤처기업, 김제시 청년기업')
    expect(certFactor({ ...withCerts([]), certificationStatus: 'none' }, 'P125').value).toBe(0)
  })

  it('기업 인증을 요구하지 않는 공고는 10점 만점', () => {
    const f = certFactor({ ...createTestAccountProfile(), certificationStatus: null, certifications: [] }, 'NOPE-1')
    expect(f.value).toBe(1)
    expect(f.reason).toContain('만점')
  })

  it('기업 인증을 입력하지 않으면 가점 인증이 있는 공고에서 0점', () => {
    const f = certFactor({ ...createTestAccountProfile(), certificationStatus: null, certifications: [] }, 'P125')
    expect(f.value).toBe(0)
    expect(f.reason).toContain('입력하지 않아')
  })

  it('TEST 계정은 HACCP를 이름으로 갖고 있다', () => {
    expect(profileCertLabels(createTestAccountProfile())).toEqual(['HACCP'])
  })
})

describe('인증 검색 입력', () => {
  it('글자를 입력하면 목록이 열리고, ↓·Enter로 고르면 칩으로 추가된다', async () => {
    const model = ref<string[]>([])
    const wrapper = mount(CertificationSearchInput, {
      props: { id: 'c', modelValue: model.value, 'onUpdate:modelValue': (v: string[]) => (model.value = v) },
      attachTo: document.body,
    })
    const input = wrapper.get('input')
    await input.setValue('이노')
    expect(input.attributes('aria-expanded')).toBe('true')
    expect(wrapper.findAll('[role="option"]')[0]!.text()).toContain('이노비즈')
    await input.trigger('keydown', { key: 'ArrowDown' })
    await input.trigger('keydown', { key: 'Enter' })
    await nextTick()
    expect(model.value).toEqual(['이노비즈'])
    wrapper.unmount()
  })

  it('목록에 없는 이름은 Enter로 그대로 추가된다', async () => {
    const model = ref<string[]>(['HACCP'])
    const wrapper = mount(CertificationSearchInput, {
      props: { id: 'c2', modelValue: model.value, 'onUpdate:modelValue': (v: string[]) => (model.value = v) },
    })
    const input = wrapper.get('input')
    await input.setValue('할랄 인증')
    expect(wrapper.text()).toContain("'할랄 인증' 직접 입력")
    await input.trigger('keydown', { key: 'Enter' })
    expect(model.value).toEqual(['HACCP', '할랄 인증'])
  })
})
