/*
 * 실제 지원 사례 시연 계정 USER2~USER8(역할 test)의 기업 프로필 (2026-12-04).
 *
 * - 비밀 값이 아니다(비밀번호는 서버 환경변수 CASE_LOGIN_PASSWORD에만 있다).
 * - 출처: `테스트용 기업 정보/실제지원사례기업정보_1.xlsx`. '지원사업'이 적힌 행 중 가장 최근 행을 당기, 바로 앞 행을 전기로 썼다.
 *   금액 단위가 천 원이라 ×1,000 해서 원으로 넣었다. 영업이익 = (정상)영업손익, 부채총계 = 부채, 자본총계 = 자본 열.
 *   회사명·본사 시·군·구·설립일·종업원 수·업종(KSIC 중분류·업종명)·재무 6개 금액·수출금액도 같은 행에서 가져왔다.
 * - 수출액: 당기 행의 'T기 수출금액(천 원)'을 그 연도의 한국은행 연평균 원/달러 환율로 나눠 USD로 바꿨다(1달러 미만 반올림).
 *   측정 기간은 그 회계연도 12개월이다.
 *     · 2020년 1,180.1원: 한국은행 '2020년 국민계정(잠정)'(2021-06-09 발표)의 연평균 환율 (뉴시스 보도로 확인)
 *     · 2023년 1,305.41원 · 2024년 1,363.98원: 한국은행 경제통계시스템(ECOS) 원/달러 매매기준율 연평균 (헤럴드경제 보도로 확인)
 *     · 2025년 1,421.97원: 2025년 원/달러 연평균 (헤럴드경제 2025-12-30 보도로 확인)
 *   프레스티지바이오로직스(6월 결산)는 회계연도 2024/06(2023-07 ~ 2024-06)을 2024년 환율로 바꿨다.
 *   씨아이테크는 2024년 수출액이 엑셀에 없어 시연용 값 5,200,000 USD를 넣었다(세계일류상품 '연간 수출 500만 불 이상' 요건).
 * - 그 밖의 값(공장 소재지·주력 제품·HS 코드·수출 대상 국가·관심 분야·신청 전 확인·수출 의향 등)은 각 회사의 첨부 공고
 *   (`테스트용 기업 정보/*.pdf`) 자격과 최대한 맞도록 정한 시연용 값이다. 실제 회사 정보로 확인한 값이 아니다.
 * - 기업 형태는 모두 법인. 텔레칩스·휴메딕스는 3년 평균 매출이 중소기업 기준(업종별 최대 1,500억 원)을 넘어 중견기업으로 둔다.
 * - 사업자등록번호·대표자·상세 주소는 넣지 않는다(시·군·구까지만). 나의 사업 관리·서류함 임시 기록도 넣지 않는다.
 * - 판정·적합도 값은 두지 않고 화면이 현재 엔진으로 계산한다.
 */
import type { CompanyProfile, InterestArea, RegionCode } from '@/types/profile'
import type { CommonCheckKey } from '@/types/program'
import type { CommonCheckAnswer } from '@/types/selfCheck'
import { cloneProfile, createEmptyProfile } from '@/lib/profile'

export type CaseAccountKey = 'user2' | 'user3' | 'user4' | 'user5' | 'user6' | 'user7' | 'user8'

export const CASE_ACCOUNT_KEYS: CaseAccountKey[] = ['user2', 'user3', 'user4', 'user5', 'user6', 'user7', 'user8']

/** 연도별 원/달러 연평균 환율 (위 주석의 출처) */
export const CASE_USD_KRW_RATE: Record<number, number> = { 2020: 1180.1, 2023: 1305.41, 2024: 1363.98, 2025: 1421.97 }

interface CaseSource {
  companyName: string
  companySize: CompanyProfile['companySize']
  foundedAt: string
  hqRegion: RegionCode
  hqDistrict: string
  /** 공장 소재지 (시연용 값). null = 공장 없음 */
  factory: { region: RegionCode; district: string | null } | null
  employeeCount: number
  ksicCode: string
  industryName: string
  /** 당기 회계연도 (재무·매출 기준 연도) */
  year: number
  /** 원 단위 (엑셀 천 원 × 1,000) */
  revenueKrw: number
  revenuePrevKrw: number
  operatingIncomeKrw: number
  netIncomeKrw: number
  totalLiabilitiesKrw: number
  totalEquityKrw: number
  /** 당기 수출금액 (원). null = 엑셀에 없음 (exportUsd를 직접 둔다) */
  exportKrw: number | null
  exportUsd: number
  exportPeriodStart: string
  exportPeriodEnd: string
  productName: string
  hsCode: string
  exportCountries: string[]
  interestAreas: InterestArea[]
}

const thousand = (v: number) => v * 1000
const toUsd = (krw: number, year: number) => Math.round(krw / CASE_USD_KRW_RATE[year]!)

const SOURCES: Record<CaseAccountKey, CaseSource> = {
  // 맞춘 공고: 2024 세계일류상품 및 생산기업 (수출 500만 불 이상)
  user2: {
    companyName: '(주)씨아이테크',
    companySize: 'sme',
    foundedAt: '1967-01-17',
    hqRegion: 'seoul',
    hqDistrict: '송파구',
    factory: { region: 'gyeonggi', district: null },
    employeeCount: 155,
    ksicCode: 'C26',
    industryName: '영상 및 음향기기 제조업',
    year: 2024,
    revenueKrw: thousand(18_135_114),
    revenuePrevKrw: thousand(18_960_270),
    operatingIncomeKrw: thousand(-917_574),
    netIncomeKrw: thousand(4_550_995),
    totalLiabilitiesKrw: thousand(16_129_348),
    totalEquityKrw: thousand(50_393_381),
    exportKrw: null,
    exportUsd: 5_200_000, // 시연용 값 (엑셀에 2024년 수출액 없음)
    exportPeriodStart: '2024-01',
    exportPeriodEnd: '2024-12',
    productName: '영상·음향기기 (디지털 사이니지·방송용 영상장비)',
    hsCode: '8528',
    exportCountries: ['미국', '일본', '베트남'],
    interestAreas: ['market-research', 'buyer-matching', 'exhibition', 'marketing'],
  },
  // 맞춘 공고: 2025 K-Pet 수출박람회 한국관 (태국 방콕, 반려동물 연관 기업)
  user3: {
    companyName: '(주)오에스피',
    companySize: 'sme',
    foundedAt: '2004-06-16',
    hqRegion: 'chungnam',
    hqDistrict: '논산시',
    factory: { region: 'chungnam', district: '논산시' },
    employeeCount: 35,
    ksicCode: 'C10',
    industryName: '동물용 사료 및 조제식품 제조업',
    year: 2025,
    revenueKrw: thousand(10_615_032),
    revenuePrevKrw: thousand(15_101_071),
    operatingIncomeKrw: thousand(-1_398_198),
    netIncomeKrw: thousand(-3_184_180),
    totalLiabilitiesKrw: thousand(13_476_305),
    totalEquityKrw: thousand(32_208_862),
    exportKrw: thousand(1_742_000),
    exportUsd: toUsd(thousand(1_742_000), 2025),
    exportPeriodStart: '2025-01',
    exportPeriodEnd: '2025-12',
    productName: '반려동물 사료·간식 (펫푸드)',
    hsCode: '2309',
    exportCountries: ['태국', '베트남', '미국'],
    interestAreas: ['exhibition', 'buyer-matching', 'marketing', 'logistics'],
  },
  // 맞춘 공고: 2023 해외전시회 개별참가지원 (중소·중견) · 2022 소부장 으뜸기업
  user4: {
    companyName: '(주)텔레칩스',
    companySize: 'mid-sized',
    foundedAt: '1999-10-29',
    hqRegion: 'gyeonggi',
    hqDistrict: '성남시',
    factory: null, // 팹리스
    employeeCount: 494,
    ksicCode: 'C26',
    industryName: '반도체 제조업',
    year: 2023,
    revenueKrw: thousand(191_094_718),
    revenuePrevKrw: thousand(150_404_312),
    operatingIncomeKrw: thousand(17_556_187),
    netIncomeKrw: thousand(62_638_246),
    totalLiabilitiesKrw: thousand(128_191_238),
    totalEquityKrw: thousand(246_197_061),
    exportKrw: thousand(154_773_898),
    exportUsd: toUsd(thousand(154_773_898), 2023),
    exportPeriodStart: '2023-01',
    exportPeriodEnd: '2023-12',
    productName: '차량용 인포테인먼트 반도체 (SoC)',
    hsCode: '8542',
    exportCountries: ['미국', '독일', '일본', '중국'],
    interestAreas: ['exhibition', 'buyer-matching', 'marketing', 'ip'],
  },
  // 맞춘 공고: 2026 월드클래스플러스 (중견기업, 매출 1조 원 미만, 수출 비중 50% 미만)
  user5: {
    companyName: '(주)휴메딕스',
    companySize: 'mid-sized',
    foundedAt: '2003-02-07',
    hqRegion: 'gyeonggi',
    hqDistrict: '성남시',
    factory: { region: 'gyeonggi', district: null },
    employeeCount: 403,
    ksicCode: 'C21',
    industryName: '의약품 제조업',
    year: 2025,
    revenueKrw: thousand(170_052_787),
    revenuePrevKrw: thousand(161_872_958),
    operatingIncomeKrw: thousand(42_329_365),
    netIncomeKrw: thousand(51_785_617),
    totalLiabilitiesKrw: thousand(24_050_780),
    totalEquityKrw: thousand(299_588_034),
    exportKrw: thousand(36_403_000),
    exportUsd: toUsd(thousand(36_403_000), 2025),
    exportPeriodStart: '2025-01',
    exportPeriodEnd: '2025-12',
    productName: '히알루론산 필러·관절강 주사제',
    hsCode: '3004',
    exportCountries: ['중국', '태국', '브라질'],
    interestAreas: ['certification', 'ip', 'marketing', 'export-finance', 'legal-tax'],
  },
  // 맞춘 공고: 2020 수출바우처 1차 (중소기업)
  user6: {
    companyName: '서암기계공업(주)',
    companySize: 'sme',
    foundedAt: '1978-02-15',
    hqRegion: 'gwangju',
    hqDistrict: '광산구',
    factory: { region: 'gwangju', district: '광산구' },
    employeeCount: 130,
    ksicCode: 'C29',
    industryName: '일반 목적용 기계 제조업',
    year: 2020,
    revenueKrw: thousand(31_803_726),
    revenuePrevKrw: thousand(38_451_030),
    operatingIncomeKrw: thousand(-451_562),
    netIncomeKrw: thousand(520_315),
    totalLiabilitiesKrw: thousand(7_238_723),
    totalEquityKrw: thousand(61_507_839),
    exportKrw: thousand(9_272_011),
    exportUsd: toUsd(thousand(9_272_011), 2020),
    exportPeriodStart: '2020-01',
    exportPeriodEnd: '2020-12',
    productName: 'CNC 선반 (공작기계)',
    hsCode: '8458',
    exportCountries: ['미국', '독일', '인도'],
    interestAreas: ['exhibition', 'buyer-matching', 'certification', 'marketing', 'translation', 'logistics'],
  },
  // 맞춘 공고: 2024 IP 기반 해외진출지원 (수출 중소기업, 본사 인천)
  user7: {
    companyName: '(주)피코그램',
    companySize: 'sme',
    foundedAt: '2002-03-18',
    hqRegion: 'incheon',
    hqDistrict: '부평구',
    factory: { region: 'incheon', district: '부평구' },
    employeeCount: 116,
    ksicCode: 'C33',
    industryName: '그 외 기타 제품 제조업',
    year: 2024,
    revenueKrw: thousand(32_144_305),
    revenuePrevKrw: thousand(27_708_930),
    operatingIncomeKrw: thousand(2_836_751),
    netIncomeKrw: thousand(7_127_388),
    totalLiabilitiesKrw: thousand(35_007_279),
    totalEquityKrw: thousand(43_085_369),
    exportKrw: thousand(19_329_000),
    exportUsd: toUsd(thousand(19_329_000), 2024),
    exportPeriodStart: '2024-01',
    exportPeriodEnd: '2024-12',
    productName: '정수기 필터·정수기',
    hsCode: '8421',
    exportCountries: ['미국', '중국', '일본'],
    interestAreas: ['ip', 'certification', 'marketing', 'legal-tax'],
  },
  // 맞춘 공고: 2024 글로벌 강소기업 1,000+ (중소기업, 전년 수출 10만 불 이상)
  user8: {
    companyName: '프레스티지바이오로직스(주)',
    companySize: 'sme',
    foundedAt: '2015-06-02',
    hqRegion: 'chungbuk',
    hqDistrict: '청주시',
    factory: { region: 'chungbuk', district: '청주시' },
    employeeCount: 321,
    ksicCode: 'C21',
    industryName: '의약품 제조업',
    year: 2024, // 6월 결산: 회계연도 2024/06 (전기 2023/06)
    revenueKrw: thousand(2_169_042),
    revenuePrevKrw: thousand(1_730_264),
    operatingIncomeKrw: thousand(-33_429_985),
    netIncomeKrw: thousand(-29_373_786),
    totalLiabilitiesKrw: thousand(217_731_939),
    totalEquityKrw: thousand(71_682_122),
    exportKrw: thousand(1_479_424),
    exportUsd: toUsd(thousand(1_479_424), 2024),
    exportPeriodStart: '2023-07',
    exportPeriodEnd: '2024-06',
    productName: '바이오시밀러 (항체의약품 위탁생산)',
    hsCode: '3002',
    exportCountries: ['미국', '독일', '브라질'],
    interestAreas: ['certification', 'buyer-matching', 'exhibition', 'export-finance', 'local-registration'],
  },
}

/** 엑셀 수출금액(원). 씨아이테크는 null (시연용 USD 값) */
export const CASE_EXPORT_KRW: Record<CaseAccountKey, number | null> = Object.fromEntries(
  CASE_ACCOUNT_KEYS.map((key) => [key, SOURCES[key].exportKrw]),
) as Record<CaseAccountKey, number | null>

function buildProfile(s: CaseSource): CompanyProfile {
  return {
    ...createEmptyProfile(),
    // ① 기본정보
    companyName: s.companyName,
    companyType: 'corporation',
    companySize: s.companySize,
    foundedAt: s.foundedAt,
    hqRegion: s.hqRegion,
    hqDistrict: s.hqDistrict,
    hasFactory: s.factory !== null,
    factoryRegion: s.factory?.region ?? null,
    factoryDistrict: s.factory?.district ?? null,
    employeeCount: s.employeeCount,
    // ② 기업 규모·재무 (당기 / 전기)
    industryInputMode: 'ksic',
    ksicCode: s.ksicCode,
    industryName: s.industryName,
    revenueKrw: s.revenueKrw,
    revenueYear: s.year,
    finBaseYear: s.year,
    revenuePrevKrw: s.revenuePrevKrw,
    operatingIncomeKrw: s.operatingIncomeKrw,
    netIncomeKrw: s.netIncomeKrw,
    totalLiabilitiesKrw: s.totalLiabilitiesKrw,
    totalEquityKrw: s.totalEquityKrw,
    // ③ 수출 현황
    exportUsdLastYear: s.exportUsd,
    exportPeriodStart: s.exportPeriodStart,
    exportPeriodEnd: s.exportPeriodEnd,
    exportCountries: [...s.exportCountries],
    // ④ 주력 제품 (HS 코드 확정)
    productName: s.productName,
    hsCodeStatus: 'confirmed',
    hsCode: s.hsCode,
    // ⑥ 관심 분야
    interestAreas: [...s.interestAreas],
    interestUnsure: false,
    // ⑦ 신청 전 확인 — 결격 사유 없음, 수출 의향·참여 조건 수용·자부담 납부 가능
    preApplyChecks: { B01: 'no', B02: 'no', B03: 'no', B04: 'no', B05: 'no', B08: 'no' },
    preApplyCheckedAt: null,
    intentExport: true,
    intentCommit: true,
    selfPaymentReady: true,
  }
}

export function createCaseProfile(key: CaseAccountKey): CompanyProfile {
  return cloneProfile(buildProfile(SOURCES[key]))
}

/** 공통 확인(자기 신고): 휴·폐업·체납·신용불량·참여제한 없음 (이퓨쳐와 같다) */
export function createCaseCommonChecks(): Partial<Record<CommonCheckKey, CommonCheckAnswer>> {
  return { closure: 'no', 'tax-arrears': 'no', credit: 'no', sanction: 'no' }
}
