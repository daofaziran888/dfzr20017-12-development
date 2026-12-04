<template>
  <section class="sign-panel" data-testid="extension-sign-panel" aria-label="展期授权核验单签订协议">
    <header class="sign-panel-head">
      <div>
        <h3>用展期授权核验单签订协议</h3>
        <p class="sign-hint">
          合作经办人在知识产权列表定位核验单后，到这里选择原单签订。服务端把协议与
          <strong>实际采用的登记号、期限</strong>关联；同一核验单重复提交（如提交中断后重试）
          只返回原协议，不会另办一份有效展期。
        </p>
      </div>
      <button class="btn ghost" type="button" data-testid="sign-refresh" @click="reloadSheets()">刷新核验单</button>
    </header>

    <div class="sign-select-bar">
      <label class="sign-select-field">
        <span>选择展期授权核验单</span>
        <select v-model="selectedId" data-testid="sign-sheet-select" @change="onSelectChange">
          <option value="" disabled>请选择核验单</option>
          <option v-for="sheet in sheets" :key="sheet.id" :value="sheet.id">
            {{ sheet.核验单号 }} · {{ sheet.展期计划 }} · {{ sheet.status }}
          </option>
        </select>
      </label>
      <button class="btn" type="button" data-testid="sign-load" @click="loadCurrent">读取原单</button>
      <span v-if="routeSheetId" class="sign-route-hint">已从知识产权页带入核验单 #{{ routeSheetId }}</span>
    </div>

    <p v-if="message" class="sign-message" :class="{ 'sign-message-ok': lastOk }"
       data-testid="sign-message">{{ message }}</p>
    <p v-if="error" class="error-text sign-error" data-testid="sign-error">{{ error }}</p>

    <div v-if="sheet" class="sign-detail" data-testid="sign-detail" :data-sheet-id="sheet.id">
      <div class="sign-sheet-head">
        <code class="ext-reg-no">{{ sheet.核验单号 }}</code>
        <span class="ext-badge" :class="statusClass(sheet.status)">{{ sheet.status }}</span>
        <span v-if="sheet.实际批准用途" class="ext-badge"
              :class="sheet.实际批准用途 === '现场展售' ? 'ext-badge-onsite' : 'ext-badge-online'"
              data-testid="sign-actual-use">
          实际批准：{{ sheet.实际批准用途 }}
        </span>
      </div>

      <dl class="sign-meta">
        <div><dt>展期计划</dt><dd>{{ sheet.展期计划 }}</dd></div>
        <div><dt>约定日期</dt><dd>{{ sheet.约定日期 }}</dd></div>
        <div><dt>权利人 / 合作方</dt><dd>{{ sheet.权利人 || '—' }}</dd></div>
        <div><dt>协议编号</dt><dd data-testid="sign-agreement-no">{{ sheet.协议编号 || '尚未签订' }}</dd></div>
        <div><dt>采用登记号</dt><dd data-testid="sign-adopted-no">{{ sheet.采用登记号 || '未确定' }}</dd></div>
        <div><dt>采用期限</dt><dd data-testid="sign-adopted-term">{{ sheet.采用期限 || '—' }}</dd></div>
      </dl>

      <div class="sign-candidates">
        <h4>核验单授权对象（确切登记号快照，不随再次搜索或撤回其他产权改变）</h4>
        <div v-for="candidate in sheet.授权明细" :key="candidate.登记号"
             class="sign-candidate" :class="{ 'is-adopted': candidate.实际采用 }"
             :data-reg-no="candidate.登记号" data-testid="sign-candidate">
          <label class="sign-candidate-pick">
            <input type="radio" name="adoption" :value="candidate.登记号"
                   :checked="chosenNo === candidate.登记号"
                   :disabled="sheet.status === '已签订'"
                   data-testid="sign-choice"
                   @change="chosenNo = candidate.登记号" />
            <span class="sign-candidate-main">
              <code class="ext-reg-no">{{ candidate.登记号 }}</code>
              <span class="ext-badge"
                    :class="candidate.规范用途 === '现场展售' ? 'ext-badge-onsite'
                      : candidate.规范用途 === '线上分发' ? 'ext-badge-online' : 'ext-badge-cover'">
                {{ candidate.规范用途 || candidate.权利类型 }}
              </span>
              <span class="sign-candidate-type">{{ candidate.权利类型 }}</span>
              <span class="ext-badge"
                    :class="candidate.到期边界 === '当天到期' ? 'ext-badge-same' : 'ext-badge-cover'">
                期限至 {{ candidate.保护期限 }} · {{ candidate.到期边界 }}
              </span>
              <span class="sign-candidate-status">办理状态：{{ candidate.批准状态 || candidate.办理状态 }}</span>
            </span>
          </label>
        </div>
        <p v-if="sheet.授权明细.length > 1 && sheet.status !== '已签订'" class="sign-choice-tip">
          两项授权均有资格且同时进入办理；本轮合同只有一项经营用款，请选择本轮实际采用的登记号
          （02 现场展售 / 03 线上分发），签订后核验单即记录实际批准用途。
        </p>
      </div>

      <div class="sign-actions">
        <button class="btn primary" type="button" data-testid="sign-submit"
                :disabled="signing || !chosenNo" @click="doSign">
          {{ signing ? '提交中…' : sheet.status === '已签订' ? '查询原单 / 中断重试（幂等）' : '用该核验单签订协议' }}
        </button>
        <span v-if="!chosenNo && sheet.授权明细.length" class="sign-choice-hint">请先选择实际采用的登记号</span>
      </div>

      <div class="sign-prepare" data-testid="sign-prepare">
        <h4>签订后的用途筹备</h4>
        <p class="sign-hint">
          现场展售用途筹备展位；线上分发用途准备上传。未签订协议的经营用途不得领取用款。
        </p>
        <div class="sign-prepare-actions">
          <button class="btn" type="button" data-testid="prepare-booth"
                  :disabled="preparing || !isOnsite" @click="doPrepare('筹备展位')">
            🏛 筹备展位（现场展售）
          </button>
          <button class="btn" type="button" data-testid="prepare-upload"
                  :disabled="preparing || !isOnline" @click="doPrepare('准备上传')">
            ⬆ 准备上传（线上分发）
          </button>
          <button class="btn ghost" type="button" data-testid="prepare-complete"
                  :disabled="preparing || !sheet.筹备事项" @click="doComplete">
            标记筹备完成
          </button>
        </div>
        <p v-if="sheet.筹备事项" class="sign-prep-state" data-testid="sign-prep-state">
          当前筹备事项：<strong>{{ sheet.筹备事项 }}</strong>（{{ sheet.筹备状态 || '已开始' }}）
        </p>
        <p v-if="sheet.status !== '已签订'" class="sign-fund-blocked" data-testid="fund-block-hint">
          🔒 协议尚未签订，经营用途不得领取用款。
        </p>
      </div>

      <div class="sign-fund" data-testid="sign-fund">
        <h4>本轮唯一经营用款</h4>
        <div class="sign-fund-bar">
          <label class="sign-amount-field">
            <span>拨付金额（元）</span>
            <input v-model.number="fundAmount" type="number" min="0" step="1000"
                   data-testid="fund-amount" />
          </label>
          <button class="btn primary" type="button" data-testid="claim-fund"
                  :disabled="claiming || sheet.status !== '已签订'" @click="doClaim">
            {{ claiming ? '领取中…' : '领取经营用款' }}
          </button>
        </div>
        <p v-if="sheet.用款状态 === '已领取'" class="sign-fund-done" data-testid="fund-done">
          该核验单的经营用款已领取（同单重复领取不会重复拨付）。
        </p>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import {
  claimExtensionFund,
  getExtensionSheet,
  listExtensionSheets,
  prepareExtensionSheet,
  signExtensionSheet,
  type ExtSheet,
} from '@/api/extension'

const route = useRoute()
const routeSheetId = computed(() => {
  const raw = route.query.sheet
  return Array.isArray(raw) ? raw[0] ?? '' : raw ?? ''
})

const sheets = ref<ExtSheet[]>([])
const selectedId = ref<number | ''>('')
const sheet = ref<ExtSheet | null>(null)
const chosenNo = ref<string>('')
const message = ref('')
const error = ref('')
const lastOk = ref(true)
const signing = ref(false)
const preparing = ref(false)
const claiming = ref(false)
const fundAmount = ref<number>(60000)

const isOnsite = computed(() => (sheet.value?.实际批准用途 ?? '').includes('现场'))
const isOnline = computed(() => (sheet.value?.实际批准用途 ?? '').includes('线上'))

function statusClass(status: string): string {
  if (status === '已签订') return 'ext-badge-signed'
  if (status === '办理中') return 'ext-badge-processing'
  if (status === '已撤回') return 'ext-badge-expired'
  return 'ext-badge-draft'
}

async function reloadSheets(preselect?: number | string) {
  error.value = ''
  try {
    const page = await listExtensionSheets()
    sheets.value = page.items
    const wanted = preselect ?? routeSheetId.value
    if (wanted && sheets.value.some((item) => String(item.id) === String(wanted))) {
      selectedId.value = Number(wanted)
      await loadCurrent()
    } else if (!selectedId.value && sheets.value.length) {
      // 默认选中最近一张核验单，方便经办人直接办理。
      selectedId.value = sheets.value[sheets.value.length - 1].id
      await loadCurrent()
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '核验单列表读取失败'
  }
}

async function loadCurrent() {
  message.value = ''
  error.value = ''
  if (selectedId.value === '') {
    sheet.value = null
    return
  }
  try {
    sheet.value = await getExtensionSheet(selectedId.value)
    if (sheet.value.采用登记号) {
      chosenNo.value = sheet.value.采用登记号
    } else if (sheet.value.授权明细.length === 1) {
      chosenNo.value = sheet.value.授权明细[0].登记号
    } else {
      chosenNo.value = ''
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '核验单读取失败'
    sheet.value = null
  }
}

function onSelectChange() {
  void loadCurrent()
}

async function doSign() {
  if (!sheet.value || !chosenNo.value) return
  signing.value = true
  message.value = ''
  error.value = ''
  try {
    const result = await signExtensionSheet(sheet.value.id, { 登记号: chosenNo.value })
    lastOk.value = result.ok
    if (!result.ok) {
      error.value = result.message
    } else {
      message.value = result.message
      await loadCurrent()
      await reloadSheets(sheet.value.id)
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '签订协议失败'
  } finally {
    signing.value = false
  }
}

async function doPrepare(action: string) {
  if (!sheet.value) return
  preparing.value = true
  message.value = ''
  error.value = ''
  try {
    const result = await prepareExtensionSheet(sheet.value.id, { action })
    lastOk.value = result.ok
    if (!result.ok) error.value = result.message
    else message.value = result.message
    await loadCurrent()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '筹备动作失败'
  } finally {
    preparing.value = false
  }
}

async function doComplete() {
  if (!sheet.value) return
  preparing.value = true
  try {
    const action = sheet.value.筹备事项 ?? undefined
    const result = await prepareExtensionSheet(sheet.value.id, { action, complete: true })
    lastOk.value = result.ok
    if (!result.ok) error.value = result.message
    else message.value = result.message
    await loadCurrent()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '筹备完成标记失败'
  } finally {
    preparing.value = false
  }
}

async function doClaim() {
  if (!sheet.value) return
  claiming.value = true
  message.value = ''
  error.value = ''
  try {
    const result = await claimExtensionFund(sheet.value.id, Number(fundAmount.value) || 0)
    lastOk.value = result.ok
    if (!result.ok) {
      error.value = result.message
    } else {
      message.value = result.message
      await loadCurrent()
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '用款领取失败'
  } finally {
    claiming.value = false
  }
}

onMounted(() => {
  void reloadSheets()
})
</script>

<style scoped>
.sign-panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 18px;
  margin: 0 0 18px;
}
.sign-panel-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.sign-panel-head h3 { margin: 0 0 6px; font-size: 19px; color: #173c32; }
.sign-hint { margin: 0; color: var(--muted); font-size: 12.5px; line-height: 1.7; max-width: 980px; }
.sign-select-bar {
  display: flex;
  gap: 12px;
  align-items: flex-end;
  flex-wrap: wrap;
  margin: 14px 0 10px;
  padding: 14px;
  background: #f4f8f5;
  border: 1px solid var(--border);
  border-radius: 10px;
}
.sign-select-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); min-width: 320px; flex: 1; }
.sign-select-field select {
  min-height: 38px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  padding: 7px 10px;
  font: inherit;
  background: #fff;
}
.sign-route-hint { font-size: 12.5px; color: #175849; }
.sign-message { font-size: 13.5px; margin: 8px 0; padding: 8px 12px; border-radius: 8px; background: #eef3ef; color: #344e40; }
.sign-message-ok { background: #f0faf3; color: #176b3a; border: 1px solid #a9e0c0; }
.sign-error { margin: 8px 0; }
.sign-detail { border-top: 1px solid var(--border); padding-top: 14px; }
.sign-sheet-head { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.sign-meta {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 8px 18px;
  margin: 12px 0;
}
.sign-meta dt { font-size: 12px; color: var(--muted); }
.sign-meta dd { margin: 2px 0 0; font-size: 13.5px; }
.sign-candidates h4, .sign-prepare h4, .sign-fund h4 { font-size: 15px; margin: 14px 0 8px; color: #173c32; }
.sign-candidate {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 12px;
  margin-bottom: 8px;
  background: #fcfdfc;
}
.sign-candidate.is-adopted { border-color: #708c70; background: #f0faf3; box-shadow: inset 3px 0 0 #175849; }
.sign-candidate-pick { display: flex; gap: 10px; align-items: flex-start; cursor: pointer; }
.sign-candidate-pick input { margin-top: 5px; width: 16px; height: 16px; accent-color: #175849; }
.sign-candidate-main { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 13px; }
.sign-candidate-type { color: #344e40; }
.sign-candidate-status { width: 100%; color: var(--muted); font-size: 12px; }
.sign-choice-tip, .sign-choice-hint { font-size: 12.5px; color: #9a5b06; margin: 6px 0; }
.sign-actions { display: flex; gap: 12px; align-items: center; margin: 14px 0; flex-wrap: wrap; }
.sign-prepare, .sign-fund {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
  margin-top: 14px;
  background: #fcfdfc;
}
.sign-prepare-actions, .sign-fund-bar { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; }
.sign-amount-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.sign-amount-field input { min-height: 38px; width: 180px; border: 1px solid #9eafa4; border-radius: 6px; padding: 7px 10px; font: inherit; }
.sign-prep-state { font-size: 13px; margin: 10px 0 0; color: #344e40; }
.sign-fund-blocked { font-size: 13px; color: #b42318; margin: 10px 0 0; }
.sign-fund-done { font-size: 13px; color: #176b3a; margin: 10px 0 0; }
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
.ext-badge-draft { background: #eef2f0; color: #50665e; }
.ext-badge-processing { background: #e0f0ff; color: #1758a8; border-color: #b9d8f5; }
.ext-badge-signed { background: #dcf3e4; color: #176b3a; border-color: #a9e0c0; }
</style>
