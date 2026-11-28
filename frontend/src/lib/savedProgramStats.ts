/*
 * 나의 사업 관리 '관심' 탭 요약 숫자 (순수 함수).
 * 접수 중·마감 임박은 공고의 접수 기간과 데이터 기준일로만 센다(시스템 날짜를 쓰지 않는다).
 * 신청 가능은 화면 공통 판정 결과(신청 가능 탭)로 센다.
 */
import type { IsoDate } from '@/types/common'
import type { Program } from '@/types/program'
import { daysBetween } from '@/lib/engine/opportunityCost'

/** 마감 임박: 기준일부터 마감까지 이 일수 이하 */
export const DEADLINE_SOON_DAYS = 14

/** 기준일에 접수 중인지. 접수상태가 '마감'이거나 기간 밖이면 false, 근거가 없으면 false */
export function isOpenOn(program: Program, asOf: IsoDate): boolean {
  if (program.receptionStatus === 'closed') return false
  if (program.applyEnd && program.applyEnd.slice(0, 10) < asOf) return false
  if (program.applyStart && program.applyStart.slice(0, 10) > asOf) return false
  return program.receptionStatus === 'open' || Boolean(program.applyEnd)
}

/** 기준일 기준 마감이 DEADLINE_SOON_DAYS일 안에 있는지 (오늘 마감 포함) */
export function isDeadlineSoon(program: Program, asOf: IsoDate): boolean {
  if (!program.applyEnd) return false
  const days = daysBetween(asOf, program.applyEnd)
  return days !== null && days >= 0 && days <= DEADLINE_SOON_DAYS
}

export interface SavedProgramStats {
  open: number
  deadlineSoon: number
  eligible: number
}

export function savedProgramStats(
  programs: readonly Program[],
  asOf: IsoDate,
  isEligible: (programId: string) => boolean,
): SavedProgramStats {
  return {
    open: programs.filter((p) => isOpenOn(p, asOf)).length,
    deadlineSoon: programs.filter((p) => isDeadlineSoon(p, asOf)).length,
    eligible: programs.filter((p) => isEligible(p.id)).length,
  }
}
