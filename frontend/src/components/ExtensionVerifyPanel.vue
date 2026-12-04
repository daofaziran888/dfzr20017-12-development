<template>
  <section class="ext-panel" data-testid="extension-verify-panel" aria-label="展期授权核验">
    <header class="ext-panel-head">
      <div>
        <h3>展期授权核验单</h3>
        <p class="ext-hint">
          先按<strong>约定日期</strong>、<strong>权利类型</strong>、<strong>权利人</strong>筛选能覆盖展期日期的已核准产权登记；
          勾选结果按确切登记号固化为核验单，再到「合作交流」工作台用核验单签订协议。
          边界规则：保护期限等于约定日期为「当天到期」，仍可展期；早一天为「前一天已到期」，不可入选。
        </p>
      </div>
      <button class="btn ghost" type="button" data-testid="ext-refresh-sheets" @click="loadSheets">
        刷新核验单
      </button>
    </header>

    <form class="ext-query-form" @submit.prevent="runQuery">
      <label class="ext-field">
        <span>约定日期</span>
        <input v-model="query.约定日期" type="date" data-testid="ext-date" />
      </label>
      <label class="ext-field">
        <span>权利类型</span>
        <input v-model="query.权利类型" list="ext-use-options" placeholder="如 现场展售 / 线上分发"
               data-testid="ext-type" />
        <datalist id="ext-use-options">
          <option value="现场展售"></option>
          <option value="线上分发"></option>
        </datalist>
      </label>
      <label class="ext-field">
        <span>权利人</span>
        <input v-model="query.权利人" placeholder="按权利人检索" data-testid="ext-holder" />
      </label>
      <label class="ext-field ext-field-plan">
        <span>展期计划（选填）</span>
        <input v-model="planName" placeholder="如 苏绣冬日展期计划" data-testid="ext-plan" />
      </label>
      <div class="ext-form-actions">
        <button class="btn primary" type="submit" data-testid="ext-query" :disabled="querying">
          {{ querying ? '查询中…' : '查询可展期授权' }}
        </button>
        <button class="btn" type="button" data-testid="ext-quick-onsite"
                @click="quickFilter('现场展售')">现场展售</button>
        <button class="btn" type="button" data-testid="ext-quick-online"
                @click="quickFilter('线上分发')">线上分发</button>
        <button class="btn ghost" type="button" @click="resetQuery">重置</button>
      </div>
    </form>

    <p v-if="message" class="ext-message" data-testid="ext-message">{{ message }}</p>
    <p v-if="error" class="error-text ext-error" data-testid="ext-error">{{ error }}</p>

    <div v-if="result" class="ext-boundary-summary" data-testid="ext-boundary">
      <span>约定日期 <strong>{{ result.agreed_date }}</strong>：命中当天到期
        <b data-testid="ext-same-day-count">{{ result.boundary.same_day_expiry.length }}</b> 条；
        前一天已到期
        <b data-testid="ext-prev-day-count">{{ result.boundary.previous_day_expired.length }}</b> 条。
      </span>
      <span v-for="item in result.boundary.same_day_expiry" :key="`same-${item.登记号}`"
            class="ext-badge ext-badge-same" :data-reg-no="item.登记号">
        当天到期：{{ item.登记号 }}
      </span>
      <span v-for="item in result.boundary.previous_day_expired" :key="`prev-${item.登记号}`"
            class="ext-badge ext-badge-expired" :data-reg-no="item.登记号">
        前一天已到期：{{ item.登记号 }}
      </span>
    </div>

    <div class="table-scroll ext-result-scroll">
      <table class="data-table ext-result-table">
        <thead>
          <tr>
            <th class="ext-col-check">勾选</th>
            <th>登记号（确切）</th>
            <th>权利类型</th>
            <th>规范用途</th>
            <th>权利人</th>
            <th>保护期限</th>
            <th>到期边界</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in result?.items ?? []" :key="row.登记号"
              data-testid="ext-result-row" :data-reg-no="row.登记号">
            <td class="ext-col-check">
              <input type="checkbox" data-testid="ext-pick" :data-reg-no="row.登记号"
                     :checked="selected.includes(row.登记号)"
                     @change="onToggle(row.登记号, $event)"
                     :aria-label="`勾选 ${row.登记号}`" />
            </td>
            <td><code class="ext-reg-no">{{ row.登记号 }}</code></td>
            <td>{{ row.权利类型 ?? '—' }}</td>
            <td>
              <span v-if="row.规范用途" class="ext-badge"
                    :class="row.规范用途 === '现场展售' ? 'ext-badge-onsite' : 'ext-badge-online'">
                {{ row.规范用途 }}
              </span>
              <span v-else>—</span>
            </td>
            <td>{{ row.权利人 ?? '—' }}</td>
            <td>{{ row.保护期限 ?? '—' }}</td>
            <td>
              <span class="ext-badge"
                    :class="row.到期边界 === '当天到期' ? 'ext-badge-same'
                      : row.到期边界 === '前一天已到期' || row.到期边界 === '已到期' ? 'ext-badge-expired'
                      : 'ext-badge-cover'">
                {{ row.到期边界 ?? '—' }}
              </span>
            </td>
          </tr>
          <tr v-if="result && !result.items.length">
            <td colspan="7" class="empty-state">
              没有同时符合约定日期、权利类型和权利人的可展期产权登记，请调整筛选条件
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="ext-create-bar">
      <span class="ext-selected-count">已勾选 <strong data-testid="ext-selected-count">{{ selected.length }}</strong> 个确切登记号</span>
      <button class="btn primary" type="button" data-testid="ext-create-sheet"
              :disabled="!selected.length || creating" @click="createSheet">
        {{ creating ? '正在生成核验单…' : '生成展期授权核验单' }}
      </button>
    </div>

    <div v-if="createdSheet" class="ext-created-card" data-testid="ext-created-card">
      <div class="ext-created-title">
        ✅ 核验单已生成：<code>{{ createdSheet.核验单号 }}</code>
        <span class="ext-badge ext-badge-status">{{ createdSheet.status }}</span>
      </div>
      <p>授权对象已按确切登记号固化：
        <span v-for="no in createdSheet.登记号" :key="no" class="ext-reg-chip">{{ no }}</span>
      </p>
      <p class="ext-hint">下一步：到「合作交流」工作台，选择这张核验单签订展期协议；
        服务端会把协议与实际采用的登记号、期限关联。</p>
      <button class="btn primary" type="button" data-testid="ext-goto-sign"
              :data-sheet-id="createdSheet.id" @click="goSign(createdSheet.id)">
        前往合作工作台签订协议 →
      </button>
    </div>

    <div class="ext-sheets">
      <h4>产权列表中的展期授权核验单</h4>
      <div v-if="!sheets.length" class="empty-state ext-sheets-empty">
        暂无核验单；勾选上方查询结果后生成，核验单会保留在这里供合作经办人定位。
      </div>
      <article v-for="sheet in sheets" :key="sheet.id" class="ext-sheet-card"
               data-testid="ext-sheet-card" :data-sheet-id="sheet.id">
        <div class="ext-sheet-card-head">
          <code class="ext-reg-no">{{ sheet.核验单号 }}</code>
          <span class="ext-badge ext-badge-status" :class="statusClass(sheet.status)">{{ sheet.status }}</span>
          <span v-if="sheet.实际批准用途" class="ext-badge"
                :class="sheet.实际批准用途 === '现场展售' ? 'ext-badge-onsite' : 'ext-badge-online'"
                data-testid="ext-sheet-actual-use">
            实际批准：{{ sheet.实际批准用途 }}
          </span>
        </div>
        <dl class="ext-sheet-meta">
          <div><dt>展期计划</dt><dd>{{ sheet.展期计划 }}</dd></div>
          <div><dt>约定日期</dt><dd>{{ sheet.约定日期 }}</dd></div>
          <div><dt>权利人</dt><dd>{{ sheet.权利人 || '—' }}</dd></div>
          <div><dt>采用登记号</dt><dd>{{ sheet.采用登记号 || '未确定' }}</dd></div>
          <div><dt>协议编号</dt><dd>{{ sheet.协议编号 || '未签订' }}</dd></div>
          <div><dt>筹备事项</dt><dd>{{ sheet.筹备事项 || '—' }}<span v-if="sheet.筹备状态">（{{ sheet.筹备状态 }}）</span></dd></div>
        </dl>
        <div class="ext-sheet-numbers">
          <span class="ext-sheet-numbers-label">授权登记号（快照）：</span>
          <span v-for="no in sheet.登记号" :key="no" class="ext-reg-chip"
                :data-testid="`ext-sheet-no-${sheet.id}`">{{ no }}</span>
        </div>
        <div class="ext-sheet-actions">
          <button class="btn primary" type="button" :data-testid="`ext-open-sign-${sheet.id}`"
                  @click="goSign(sheet.id)">
            {{ sheet.status === '已签订' ? '查看协议 / 继续办理' : '用该核验单签订协议' }}
          </button>
        </div>
      </article>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import {
  createExtensionSheet,
  listExtensionSheets,
  queryExtendable,
  type ExtAvailableResult,
  type ExtSheet,
} from '@/api/extension'

const router = useRouter()

// 与种子示例场景一致的默认约定日期，打开页面即可看到 02/03 两份备选授权。
const query = ref({ 约定日期: '2026-12-18', 权利类型: '', 权利人: '' })
const planName = ref('')
const result = ref<ExtAvailableResult | null>(null)
const selected = ref<string[]>([])
const sheets = ref<ExtSheet[]>([])
const querying = ref(false)
const creating = ref(false)
const message = ref('')
const error = ref('')
const createdSheet = ref<ExtSheet | null>(null)

function statusClass(status: string): string {
  if (status === '已签订') return 'ext-badge-signed'
  if (status === '办理中') return 'ext-badge-processing'
  if (status === '已撤回') return 'ext-badge-expired'
  return 'ext-badge-draft'
}

function quickFilter(use: string) {
  query.value.权利类型 = use
  void runQuery()
}

function resetQuery() {
  query.value = { 约定日期: '', 权利类型: '', 权利人: '' }
  planName.value = ''
  selected.value = []
  result.value = null
  message.value = ''
  error.value = ''
}

function onToggle(no: string, event: Event) {
  const checked = (event.target as HTMLInputElement).checked
  if (checked) {
    if (!selected.value.includes(no)) selected.value.push(no)
  } else {
    selected.value = selected.value.filter((item) => item !== no)
  }
}

async function runQuery() {
  error.value = ''
  message.value = ''
  if (!query.value.约定日期) {
    error.value = '请先选择展期约定日期，系统才能按边界判断是否覆盖'
    return
  }
  querying.value = true
  try {
    result.value = await queryExtendable({
      约定日期: query.value.约定日期,
      权利类型: query.value.权利类型,
      权利人: query.value.权利人,
    })
    if (!result.value.items.length) {
      message.value = '没有符合条件的可展期登记；注意当天到期仍可展期，前一天已到期不可。'
    } else {
      message.value = `查询到 ${result.value.total} 条可展期产权登记，请勾选后生成核验单。`
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '可展期授权查询失败'
  } finally {
    querying.value = false
  }
}

async function loadSheets() {
  try {
    const page = await listExtensionSheets()
    sheets.value = page.items
  } catch (err) {
    error.value = err instanceof Error ? err.message : '核验单列表读取失败'
  }
}

async function createSheet() {
  if (!selected.value.length) return
  creating.value = true
  error.value = ''
  message.value = ''
  try {
    const response = await createExtensionSheet({
      展期计划: planName.value || undefined,
      约定日期: query.value.约定日期,
      权利人: query.value.权利人 || undefined,
      权利类型: query.value.权利类型 || undefined,
      登记号: [...selected.value],
    })
    if (!response.ok || !response.entry) {
      error.value = response.message || '核验单生成失败'
      return
    }
    createdSheet.value = response.entry as ExtSheet
    message.value = response.message
    selected.value = []
    await loadSheets()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '核验单生成失败'
  } finally {
    creating.value = false
  }
}

function goSign(sheetId: number) {
  void router.push({ path: '/cooperation', query: { sheet: String(sheetId) } })
}

onMounted(() => {
  void loadSheets()
  void runQuery()
})
</script>

<style scoped>
.ext-panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 18px;
  margin: 0 0 18px;
}
.ext-panel-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
}
.ext-panel-head h3 {
  margin: 0 0 6px;
  font-size: 19px;
  color: #173c32;
}
.ext-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.7;
  max-width: 980px;
}
.ext-query-form {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-end;
  margin: 14px 0 10px;
  padding: 14px;
  background: #f4f8f5;
  border: 1px solid var(--border);
  border-radius: 10px;
}
.ext-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--muted);
}
.ext-field input {
  min-height: 38px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 7px 10px;
  font: inherit;
  min-width: 170px;
}
.ext-field-plan { min-width: 220px; }
.ext-form-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}
.ext-message { color: #175849; font-size: 13px; margin: 6px 0; }
.ext-error { margin: 6px 0; }
.ext-boundary-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  font-size: 12.5px;
  color: var(--muted);
  margin: 8px 0 10px;
}
.ext-result-scroll { max-height: 420px; }
.ext-col-check { width: 44px; text-align: center; }
.ext-reg-no {
  font-family: 'IBM Plex Mono', ui-monospace, monospace;
  font-size: 12.5px;
  background: #eef3ef;
  padding: 2px 6px;
  border-radius: 4px;
  white-space: nowrap;
}
.ext-badge {
  display: inline-block;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 12px;
  line-height: 1.7;
  white-space: nowrap;
  border: 1px solid transparent;
}
.ext-badge-cover { background: #e6ede7; color: #344e40; border-color: #c4d4c9; }
.ext-badge-same { background: #fff4e0; color: #9a5b06; border-color: #f0d29a; }
.ext-badge-expired { background: #fdecec; color: #b42318; border-color: #f3c2bd; }
.ext-badge-onsite { background: #e8f0fe; color: #1f4fb0; border-color: #c3d6f7; }
.ext-badge-online { background: #f1e8fe; color: #6929c4; border-color: #d9c6f7; }
.ext-badge-status { background: #e6ede7; color: #344e40; }
.ext-badge-draft { background: #eef2f0; color: #50665e; }
.ext-badge-processing { background: #e0f0ff; color: #1758a8; border-color: #b9d8f5; }
.ext-badge-signed { background: #dcf3e4; color: #176b3a; border-color: #a9e0c0; }
.ext-create-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin: 12px 0;
  flex-wrap: wrap;
}
.ext-selected-count { font-size: 13.5px; color: #344e40; }
.ext-created-card {
  border: 1px solid #a9e0c0;
  background: #f0faf3;
  border-radius: 10px;
  padding: 14px 16px;
  margin: 10px 0 18px;
}
.ext-created-title { font-size: 15px; color: #176b3a; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.ext-reg-chip {
  display: inline-block;
  margin: 2px 6px 2px 0;
  padding: 2px 8px;
  border-radius: 6px;
  background: #fff;
  border: 1px solid #c4d4c9;
  font-family: 'IBM Plex Mono', ui-monospace, monospace;
  font-size: 12px;
  color: #192e27;
}
.ext-sheets h4 { margin: 18px 0 10px; font-size: 16px; color: #173c32; }
.ext-sheets-empty { padding: 18px; border: 1px dashed var(--border); border-radius: 10px; }
.ext-sheet-card {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
  margin-bottom: 12px;
  background: #fcfdfc;
}
.ext-sheet-card-head { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.ext-sheet-meta {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 6px 18px;
  margin: 10px 0;
}
.ext-sheet-meta dt { font-size: 12px; color: var(--muted); }
.ext-sheet-meta dd { margin: 2px 0 0; font-size: 13.5px; }
.ext-sheet-numbers { font-size: 13px; margin: 6px 0; }
.ext-sheet-numbers-label { color: var(--muted); }
.ext-sheet-actions { margin-top: 8px; }
</style>
