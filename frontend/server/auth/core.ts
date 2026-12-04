/// <reference types="node" />
// Vercel이 함수를 빌드할 때 쓰는 tsconfig에는 Node 타입이 기본 포함되지 않아(TypeScript 6) 직접 참조한다.
/*
 * 관리자·테스트 계정 인증 — 서버 전용 순수 함수.
 *
 * - 이 파일은 Vercel 서버 함수(api/)와 Vite 개발 서버 미들웨어에서만 쓴다. 브라우저 번들에 포함하지 않는다.
 * - 아이디·비밀번호·세션 키는 환경변수에서만 읽는다. 코드 안의 기본값으로 대신하지 않는다.
 *   관리자 계정 DEMO_LOGIN_ID·DEMO_LOGIN_PASSWORD(환경변수 이름은 그대로, REVISION_04 §5.1), 테스트 계정 TEST_LOGIN_ID·TEST_LOGIN_PASSWORD,
 *   세션 키 AUTH_SESSION_SECRET. 계정은 아이디와 비밀번호가 둘 다 있을 때만 쓴다. 쓸 계정이 없거나 세션 키가 없으면 로그인을 막는다.
 * - 역할 (REVISION_05 §7.1): 운영자 계정 OPS_LOGIN_ID·OPS_LOGIN_PASSWORD = admin(관리자 영역 /admin),
 *   DEMO_LOGIN_*(ADMIN) = member(일반 사용자로 둔다), TEST_LOGIN_* = test(일반 기업 회원 권한),
 *   EFUTURE_LOGIN_*(USER) = test(시연용 기업 '이퓨쳐', 일반 기업 회원 권한. 기업 프로필만 다르다).
 * - 실제 지원 사례 시연 계정 USER2~USER8 (2026-12-04): 아이디는 아래 CASE_ACCOUNT_IDS, 비밀번호는 7개 계정이 함께 쓰는
 *   CASE_LOGIN_PASSWORD 환경변수. 역할 test, 프로필 이름 = 아이디 소문자(user2~user8). 환경변수가 없으면 이 7개 계정만 로그인할 수 없다.
 *   관리자 데이터를 다루는 서버 함수는 세션 주체의 역할을 다시 확인하고 관리자가 아니면 403을 돌려준다.
 */
import { createHash, createHmac, timingSafeEqual } from 'node:crypto'

export const SESSION_COOKIE_NAME = 'esm_session'
export const SESSION_TTL_SECONDS = 12 * 60 * 60
/** 세션 서명 키 최소 길이 (openssl rand -base64 32 결과는 44자) */
export const MIN_SECRET_LENGTH = 32

export type AuthEnv = Record<string, string | undefined>

/** admin: 운영자(OPS_LOGIN_*), member: 일반 사용자(DEMO_LOGIN_* = ADMIN), test: 시연·캡처용 테스트 계정 */
export type AccountRole = 'admin' | 'test' | 'member'

/** 시연 계정이 처음 로그인할 때 넣을 기업 프로필 (브라우저 src/data의 프로필 이름). 없으면 역할의 기본값 */
export type DemoProfileKey = 'efuture' | CaseProfileKey

export interface AuthAccount {
  loginId: string
  password: string
  role: AccountRole
  demoProfile?: DemoProfileKey
}

export interface AuthConfig {
  accounts: AuthAccount[]
  secret: string
}

export interface SessionPayload {
  sub: string
  iat: number
  exp: number
}

/** 실제 지원 사례 시연 계정 아이디 (비밀번호는 CASE_LOGIN_PASSWORD 하나를 함께 쓴다) */
export const CASE_ACCOUNT_IDS = ['USER2', 'USER3', 'USER4', 'USER5', 'USER6', 'USER7', 'USER8'] as const
export type CaseProfileKey = Lowercase<(typeof CASE_ACCOUNT_IDS)[number]>
export const CASE_PASSWORD_ENV = 'CASE_LOGIN_PASSWORD'

const ACCOUNT_ENV: { role: AccountRole; id: string; password: string; demoProfile?: DemoProfileKey }[] = [
  { role: 'admin', id: 'OPS_LOGIN_ID', password: 'OPS_LOGIN_PASSWORD' },
  { role: 'member', id: 'DEMO_LOGIN_ID', password: 'DEMO_LOGIN_PASSWORD' },
  { role: 'test', id: 'TEST_LOGIN_ID', password: 'TEST_LOGIN_PASSWORD' },
  // 시연용 기업 계정 '이퓨쳐' (역할 test, 관리자 권한 없음)
  { role: 'test', id: 'EFUTURE_LOGIN_ID', password: 'EFUTURE_LOGIN_PASSWORD', demoProfile: 'efuture' },
]

export function readAuthConfig(env: AuthEnv): AuthConfig | null {
  const secret = env.AUTH_SESSION_SECRET ?? ''
  if (secret.length < MIN_SECRET_LENGTH) return null
  const accounts: AuthAccount[] = []
  for (const names of ACCOUNT_ENV) {
    const loginId = env[names.id] ?? ''
    const password = env[names.password] ?? ''
    if (loginId === '' || password === '') continue
    // 아이디가 겹치면 먼저 설정된 계정만 쓴다 (운영자 → 데모 → 테스트 → 이퓨쳐 순)
    if (accounts.some((a) => a.loginId === loginId)) continue
    accounts.push({ loginId, password, role: names.role, ...(names.demoProfile ? { demoProfile: names.demoProfile } : {}) })
  }
  // 실제 지원 사례 시연 계정 USER2~USER8 (이미 다른 계정이 같은 아이디를 쓰면 그 계정을 둔다)
  const casePassword = env[CASE_PASSWORD_ENV] ?? ''
  if (casePassword !== '') {
    for (const loginId of CASE_ACCOUNT_IDS) {
      if (accounts.some((a) => a.loginId === loginId)) continue
      accounts.push({ loginId, password: casePassword, role: 'test', demoProfile: loginId.toLowerCase() as CaseProfileKey })
    }
  }
  if (accounts.length === 0) return null
  return { accounts, secret }
}

/** 세션 주체(sub)에 해당하는 현재 설정된 계정 */
export function findAccount(config: AuthConfig, loginId: string): AuthAccount | null {
  return config.accounts.find((a) => a.loginId === loginId) ?? null
}

function sha256(value: string): Buffer {
  return createHash('sha256').update(value, 'utf8').digest()
}

/** 길이와 관계없이 일정한 시간으로 비교한다 (두 값의 SHA-256을 비교). */
function constantTimeEqual(a: string, b: string): boolean {
  return timingSafeEqual(sha256(a), sha256(b))
}

/**
 * 아이디는 대소문자를 구분해 정확히 일치해야 한다. 모든 계정의 아이디·비밀번호를 끝까지 비교한 뒤 판정한다.
 * 맞는 계정이 없으면 null.
 */
export function verifyCredentials(config: AuthConfig, loginId: string, password: string): AuthAccount | null {
  let matched: AuthAccount | null = null
  for (const account of config.accounts) {
    const idMatches = constantTimeEqual(loginId, account.loginId)
    const passwordMatches = constantTimeEqual(password, account.password)
    if (idMatches && passwordMatches && matched === null) matched = account
  }
  return matched
}

function signature(body: string, secret: string): string {
  return createHmac('sha256', secret).update(body).digest('base64url')
}

export function createSessionToken(
  sub: string,
  secret: string,
  nowSeconds: number,
  ttlSeconds: number = SESSION_TTL_SECONDS,
): string {
  const payload: SessionPayload = { sub, iat: nowSeconds, exp: nowSeconds + ttlSeconds }
  const body = Buffer.from(JSON.stringify(payload), 'utf8').toString('base64url')
  return `${body}.${signature(body, secret)}`
}

function isSessionPayload(value: unknown): value is SessionPayload {
  if (typeof value !== 'object' || value === null) return false
  const record = value as Record<string, unknown>
  return (
    typeof record.sub === 'string' &&
    typeof record.iat === 'number' &&
    typeof record.exp === 'number' &&
    Number.isFinite(record.iat) &&
    Number.isFinite(record.exp)
  )
}

/**
 * 서명·만료·주체를 확인한다. 하나라도 맞지 않으면 null(비로그인)이다.
 * 주체(sub)가 현재 설정된 계정 아이디 중 어느 것과도 다르면 무효로 본다.
 */
export function verifySessionToken(
  token: string | undefined,
  config: AuthConfig,
  nowSeconds: number,
): SessionPayload | null {
  if (!token) return null
  const parts = token.split('.')
  const body = parts[0]
  const sig = parts[1]
  if (parts.length !== 2 || !body || !sig) return null

  const expected = Buffer.from(signature(body, config.secret))
  const actual = Buffer.from(sig)
  if (expected.length !== actual.length || !timingSafeEqual(expected, actual)) return null

  let payload: unknown
  try {
    payload = JSON.parse(Buffer.from(body, 'base64url').toString('utf8'))
  } catch {
    return null
  }
  if (!isSessionPayload(payload)) return null
  if (payload.exp <= nowSeconds) return null
  if (payload.iat > nowSeconds + 60) return null
  if (!findAccount(config, payload.sub)) return null
  return payload
}

export interface CookieOptions {
  secure: boolean
}

export function serializeSessionCookie(token: string, options: CookieOptions): string {
  const parts = [
    `${SESSION_COOKIE_NAME}=${token}`,
    'Path=/',
    'HttpOnly',
    'SameSite=Lax',
    `Max-Age=${SESSION_TTL_SECONDS}`,
  ]
  if (options.secure) parts.push('Secure')
  return parts.join('; ')
}

export function serializeClearedSessionCookie(options: CookieOptions): string {
  const parts = [
    `${SESSION_COOKIE_NAME}=`,
    'Path=/',
    'HttpOnly',
    'SameSite=Lax',
    'Max-Age=0',
    'Expires=Thu, 01 Jan 1970 00:00:00 GMT',
  ]
  if (options.secure) parts.push('Secure')
  return parts.join('; ')
}

export function parseCookies(header: string | null): Record<string, string> {
  const cookies: Record<string, string> = {}
  if (!header) return cookies
  for (const part of header.split(';')) {
    const index = part.indexOf('=')
    if (index <= 0) continue
    const name = part.slice(0, index).trim()
    const value = part.slice(index + 1).trim()
    if (name && !(name in cookies)) cookies[name] = value
  }
  return cookies
}

/** 배포(https) 환경에서는 Secure 쿠키를 쓴다. 로컬 http 개발 서버에서는 쓰지 않는다. */
export function shouldUseSecureCookie(request: Request, env: AuthEnv): boolean {
  if (env.VERCEL === '1') return true
  if (request.headers.get('x-forwarded-proto') === 'https') return true
  return new URL(request.url).protocol === 'https:'
}
