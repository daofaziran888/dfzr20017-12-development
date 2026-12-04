/** 展期授权核验单：查询可展期产权、生成核验单、签订协议、筹备与用款闸门。 */
import { request } from './client'

export interface ExtRightRow {
  id?: number
  登记号: string
  权利类型: string
  权利人: string
  保护期限: string
  到期日?: string
  到期边界?: string
  边界标记?: string
  授权用途?: string
  规范用途?: string | null
  覆盖约定日期?: boolean
  可展期?: boolean
  当天到期?: boolean
  前一天已到期?: boolean
  status?: string
  [key: string]: unknown
}

export interface ExtBoundary {
  agreed_date: string
  rule?: string
  same_day_expiry: Array<{ 登记号: string; 权利人: string; 权利类型: string; 保护期限: string }>
  previous_day_expired: Array<{ 登记号: string; 权利人: string; 权利类型: string; 保护期限: string }>
}

export interface ExtAvailableResult {
  ok: boolean
  items: ExtRightRow[]
  total: number
  excluded_total?: number
  agreed_date: string
  约定日期: string
  boundary: ExtBoundary
}

export interface ExtCandidate {
  rights_id?: number
  登记号: string
  权利类型: string
  权利人: string
  保护期限: string
  到期边界?: string
  授权用途?: string
  规范用途?: string | null
  覆盖约定日期?: boolean
  status?: string
  办理状态?: string
  批准状态?: string
  实际采用?: boolean
  筛选提示?: string
}

export interface ExtSheet {
  id: number
  核验单号: string
  单号?: string
  单据类型?: string
  展期计划: string
  约定日期: string
  权利人: string
  权利类型筛选?: string
  status: string
  pending?: boolean
  登记号: string[]
  授权登记号?: string[]
  授权明细: ExtCandidate[]
  候选用途?: string[]
  实际批准用途: string | null
  实际采用用途?: string | null
  采用登记号: string | null
  采用权利类型?: string | null
  采用期限?: string | null
  agreement_id: number | null
  协议编号?: string | null
  筹备事项?: string | null
  筹备状态?: string | null
  筹备记录?: Array<{ 事项: string; 状态: string; 用途?: string; 登记号?: string }>
  用款状态?: string
  备注说明?: string
  created_at?: string
  updated_at?: string
}

export interface ExtActionResult {
  ok: boolean
  message: string
  entry?: ExtSheet | Record<string, unknown> | null
}

export interface ExtSheetList {
  items: ExtSheet[]
  total: number
  page?: number
  size?: number
}

async function parseJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `接口返回 ${response.status}`
    try {
      const body = await response.json()
      if (body && typeof body.detail === 'string') detail = body.detail
      if (body && typeof body.message === 'string') detail = body.message
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

export interface ExtQueryParams {
  约定日期?: string
  权利类型?: string
  权利人?: string
  展期计划?: string
}

export async function queryExtendable(params: ExtQueryParams): Promise<ExtAvailableResult> {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value && value.trim()) query.set(key, value.trim())
  })
  const response = await request(`/api/extension/available?${query.toString()}`)
  return parseJson<ExtAvailableResult>(response)
}

export async function listExtensionSheets(): Promise<ExtSheetList> {
  const response = await request('/api/extension/sheets')
  return parseJson<ExtSheetList>(response)
}

export async function getExtensionSheet(id: number | string): Promise<ExtSheet> {
  const response = await request(`/api/extension/sheets/${id}`)
  return parseJson<ExtSheet>(response)
}

export interface CreateSheetPayload {
  展期计划?: string
  约定日期: string
  权利人?: string
  权利类型?: string
  登记号: string[]
  备注说明?: string
  idempotency_key?: string
}

export async function createExtensionSheet(
  payload: CreateSheetPayload,
): Promise<ExtActionResult> {
  const response = await request('/api/extension/sheets', {
    method: 'POST',
    body: JSON.stringify({ values: payload }),
  })
  return parseJson<ExtActionResult>(response)
}

export async function submitExtensionSheet(id: number): Promise<ExtActionResult> {
  const response = await request(`/api/extension/sheets/${id}/submit`, {
    method: 'POST',
    body: JSON.stringify({}),
  })
  return parseJson<ExtActionResult>(response)
}

export async function signExtensionSheet(
  id: number,
  choice: { 登记号?: string; 用途?: string } = {},
): Promise<ExtActionResult> {
  const response = await request(`/api/extension/sheets/${id}/sign`, {
    method: 'POST',
    body: JSON.stringify(choice),
  })
  return parseJson<ExtActionResult>(response)
}

export async function prepareExtensionSheet(
  id: number,
  body: { action?: string; complete?: boolean } = {},
): Promise<ExtActionResult> {
  const response = await request(`/api/extension/sheets/${id}/prepare`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return parseJson<ExtActionResult>(response)
}

export async function claimExtensionFund(
  id: number,
  amount?: number,
): Promise<ExtActionResult> {
  const response = await request(`/api/extension/sheets/${id}/claim-fund`, {
    method: 'POST',
    body: JSON.stringify({ 拨付金额: amount ?? 0 }),
  })
  return parseJson<ExtActionResult>(response)
}
