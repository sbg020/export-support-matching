/*
 * 2026-12-04: 전체 공고 한 쪽 10개 · 공고 카드 오른쪽 위 자격·점수, 지원사업 후기 별점, 글쓰기 안내 문구
 */
import { describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { routes } from '@/router'
import { draftProgram } from '@/__tests__/fixtures'
import type { Program } from '@/types/program'
import { reviewStars } from '@/lib/communityDisplay'
import { SAMPLE_INFO_POSTS, SAMPLE_REVIEW_POSTS } from '@/data/communitySamples'
import CommunityPostList from '@/components/community/CommunityPostList.vue'
import ProgramBrowser from '@/components/programs/ProgramBrowser.vue'

const PROGRAMS: Program[] = Array.from({ length: 23 }, (_, i) =>
  draftProgram({ id: `T${String(i + 1).padStart(2, '0')}`, title: `시험 공고 ${i + 1}` }),
)

vi.mock('@/composables/useProgramList', () => ({
  useProgramList: () => ({
    status: ref('ready'),
    items: ref(PROGRAMS),
    total: ref(PROGRAMS.length),
    showLoading: ref(false),
    reload: () => undefined,
    sourceConnected: true,
  }),
}))

const makeRouter = () => createRouter({ history: createMemoryHistory(), routes })

describe('전체 공고 쪽 나눔', () => {
  it('한 쪽에 10개, 쪽 번호로 넘기고 마지막 쪽은 남은 3개', async () => {
    const router = makeRouter()
    await router.push('/programs')
    const wrapper = mount(ProgramBrowser, { global: { plugins: [router] }, attachTo: document.body })
    await flushPromises()
    expect(wrapper.findAll('article')).toHaveLength(10)
    const pager = wrapper.get('nav[aria-label="공고 목록 쪽"]')
    expect(pager.findAll('[aria-label$="쪽"]').map((b) => b.text())).toEqual(['1', '2', '3'])
    await pager.get('[aria-label="3쪽"]').trigger('click')
    expect(wrapper.findAll('article')).toHaveLength(3)
    expect(wrapper.get('[aria-current="page"]').text()).toBe('3')

    // 카드: 오른쪽 위에 자격·점수만 두고, '신청 자격'·'적합도' 칸 제목은 화면에 보이지 않는다
    const card = wrapper.get('article')
    expect(card.find('.program-card__header .program-card__judgement').exists()).toBe(true)
    expect(card.findAll('.program-card__label')).toHaveLength(0)
    wrapper.unmount()
  })
})

describe('지원사업 후기 별점', () => {
  it('별점은 1~5이고 같은 글은 늘 같은 값이다', () => {
    const values = SAMPLE_REVIEW_POSTS.map((p) => reviewStars(p.id))
    expect(values.every((v) => v >= 1 && v <= 5)).toBe(true)
    expect(new Set(values).size).toBeGreaterThan(1)
    expect(SAMPLE_REVIEW_POSTS.map((p) => reviewStars(p.id))).toEqual(values)
  })

  it('후기 목록은 조회·추천 대신 별 5개(노란 별 = 점수), 정보방은 조회·추천 그대로', async () => {
    const router = makeRouter()
    const reviews = mount(CommunityPostList, { props: { board: 'reviews', posts: SAMPLE_REVIEW_POSTS.slice(0, 3) }, global: { plugins: [router] } })
    expect(reviews.findAll('thead th').map((th) => th.text())).toContain('별점')
    expect(reviews.text()).not.toContain('조회 · 추천')
    const first = reviews.get('tbody .star-rating')
    expect(first.findAll('svg')).toHaveLength(5)
    expect(first.findAll('.is-on')).toHaveLength(reviewStars(SAMPLE_REVIEW_POSTS[0]!.id))
    expect(first.attributes('aria-label')).toBe(`별점 5점 만점에 ${reviewStars(SAMPLE_REVIEW_POSTS[0]!.id)}점`)

    const info = mount(CommunityPostList, { props: { board: 'info', posts: SAMPLE_INFO_POSTS.slice(0, 3) }, global: { plugins: [router] } })
    expect(info.findAll('thead th').map((th) => th.text())).toContain('조회 · 추천')
    expect(info.find('.star-rating').exists()).toBe(false)
  })
})
