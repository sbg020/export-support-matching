/*
 * 공고 비교 결과를 PDF로 저장한다 (브라우저에서 만든다, 서버로 보내지 않음).
 * 화면의 비교 영역을 그림으로 옮긴 뒤 A4 가로 쪽에 나눠 담는다. 한글 글꼴을 따로 넣지 않아도 화면과 같게 보인다.
 * 라이브러리는 버튼을 누를 때만 불러온다(첫 화면 번들에 넣지 않음).
 */
import { SITE_TODAY } from '@/lib/siteClock'

export function comparePdfFileName(date: string = SITE_TODAY): string {
  return `공고비교_${date.split('-').join('')}.pdf`
}

/**
 * 쪽을 나눌 수 있는 덩어리 아래 경계 (표 행, 요약 카드, 접힌 항목, 참고).
 * 표 머리글과 그룹 제목 줄 바로 뒤에서는 나누지 않는다 (제목만 쪽 끝에 남지 않게).
 */
const BREAK_SELECTOR = 'tbody tr:not(.compare-table__group), .summary-card, .compare-summary, .compare-summary__basis, .compare-scroll, .compare-folded > *, .compare-notes, .compare-cards > li'

/**
 * 다음 쪽 시작 위치. y에서 sliceH만큼 담을 수 있을 때, 그 안에서 가장 아래쪽 덩어리 경계(breaks)를 고른다.
 * 쪽의 절반보다 위에 있는 경계만 있으면 쓰지 않고 그대로 자른다 (빈 쪽이 많아지지 않게).
 */
export function pickPageBreak(y: number, sliceH: number, total: number, breaks: readonly number[]): number {
  const limit = y + sliceH
  if (limit >= total) return total
  const candidates = breaks.filter((b) => b > y + sliceH * 0.5 && b <= limit)
  return candidates.length > 0 ? Math.max(...candidates) : limit
}

/** 비교 영역(element)을 PDF Blob으로 만든다 */
export async function buildComparePdf(element: HTMLElement): Promise<Blob> {
  const [{ default: html2canvas }, { jsPDF }] = await Promise.all([import('html2canvas-pro'), import('jspdf')])
  // 가로로 스크롤되는 표도 전부 담도록, 가장 넓은 내용 폭으로 펼쳐서 그린다
  // 화면낭독기 전용 글(visually-hidden)처럼 아주 작은 요소는 빼고, 실제로 가로 스크롤되는 영역만 본다
  const isScroller = (el: HTMLElement) => el.clientWidth > 40 && !el.classList.contains('visually-hidden') && el.scrollWidth > el.clientWidth + 1
  const scrollers = [...element.querySelectorAll<HTMLElement>('*')].filter(isScroller)
  const wide = Math.max(element.clientWidth, ...scrollers.map((el) => el.scrollWidth + (element.clientWidth - el.clientWidth)))
  // 덩어리 아래 경계: PDF용으로 펼친 복제 화면에서 잰다 (CSS px, 비교 영역 위쪽 기준)
  let breaksCss: number[] = []
  let clonedHeight = 0
  const canvas = await html2canvas(element, {
    scale: 1.6,
    backgroundColor: '#ffffff',
    useCORS: true,
    logging: false,
    width: wide,
    windowWidth: Math.max(wide, document.documentElement.clientWidth),
    ignoreElements: (el) => el.hasAttribute('data-pdf-ignore'),
    onclone: (doc) => {
      const root = element.id ? doc.getElementById(element.id) : null
      if (!root) return
      root.style.width = `${wide}px`
      root.style.maxWidth = 'none'
      for (const el of root.querySelectorAll<HTMLElement>('*')) {
        if (el.classList.contains('visually-hidden') || el.clientWidth <= 40) continue
        const overflowX = doc.defaultView?.getComputedStyle(el).overflowX
        if (overflowX === 'auto' || overflowX === 'scroll' || overflowX === 'hidden') el.style.overflow = 'visible'
      }
      const rootRect = root.getBoundingClientRect()
      clonedHeight = rootRect.height
      breaksCss = [...root.querySelectorAll<HTMLElement>(BREAK_SELECTOR)]
        .filter((el) => !el.closest('[data-pdf-ignore]'))
        .map((el) => el.getBoundingClientRect().bottom - rootRect.top)
    },
  })

  const pdf = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' })
  const pageW = pdf.internal.pageSize.getWidth()
  const pageH = pdf.internal.pageSize.getHeight()
  const margin = 10
  const usableW = pageW - margin * 2
  const usableH = pageH - margin * 2 - 6
  const pxPerMm = canvas.width / usableW
  const sliceH = Math.floor(usableH * pxPerMm)
  const cssToCanvas = clonedHeight > 0 ? canvas.height / clonedHeight : 1
  const breaks = [...new Set(breaksCss.map((b) => Math.round(b * cssToCanvas)))].sort((a, b) => a - b)

  for (let y = 0, page = 0; y < canvas.height; page += 1) {
    const next = pickPageBreak(y, sliceH, canvas.height, breaks)
    const h = next - y
    const part = document.createElement('canvas')
    part.width = canvas.width
    part.height = h
    part.getContext('2d')!.drawImage(canvas, 0, y, canvas.width, h, 0, 0, canvas.width, h)
    if (page > 0) pdf.addPage()
    // JPEG로 담아 파일 크기를 줄인다 (흰 바탕이라 투명도가 필요 없다)
    pdf.addImage(part.toDataURL('image/jpeg', 0.86), 'JPEG', margin, margin, usableW, h / pxPerMm, undefined, 'FAST')
    pdf.setFontSize(8)
    pdf.setTextColor(120)
    pdf.text(`Export Compass · ${SITE_TODAY} · ${page + 1}`, pageW - margin, pageH - 5, { align: 'right' })
    y = next
  }
  return pdf.output('blob')
}

/** PDF를 만들어 내려받는다 */
export async function downloadComparePdf(element: HTMLElement, fileName = comparePdfFileName()): Promise<void> {
  const blob = await buildComparePdf(element)
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = fileName
  document.body.appendChild(a)
  a.click()
  a.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
