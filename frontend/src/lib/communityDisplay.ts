/*
 * 커뮤니티 표시용 도우미 (REVISION_02 §10.2).
 */

const pad = (n: number) => String(n).padStart(2, '0')

/** 등록일: 오늘 글은 'HH:mm', 이전 글은 'YYYY.MM.DD' (보는 사람의 현지 시각 기준) */
export function formatPostDate(iso: string, now: Date): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '-'
  const sameDay =
    date.getFullYear() === now.getFullYear() && date.getMonth() === now.getMonth() && date.getDate() === now.getDate()
  if (sameDay) return `${pad(date.getHours())}:${pad(date.getMinutes())}`
  return `${date.getFullYear()}.${pad(date.getMonth() + 1)}.${pad(date.getDate())}`
}

/**
 * 지원사업 후기 별점 (1~5, 2026-12-04 사용자 요청: 조회·추천 대신 별점, 값은 무작위).
 * 글 ID에서 만든 무작위 값이라 같은 글은 새로 열어도 같은 별점이다.
 */
export function reviewStars(postId: string): number {
  let hash = 2166136261
  for (const ch of postId) hash = Math.imul(hash ^ ch.charCodeAt(0), 16777619)
  return ((hash >>> 0) % 5) + 1
}
