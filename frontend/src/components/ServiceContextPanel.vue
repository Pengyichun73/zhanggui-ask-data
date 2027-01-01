<script setup lang="ts">
import type { Citation } from '../types'
import { contextCitation, type ServiceContext } from '../services/service-context'
import { citationPages } from '../services/citations'

defineProps<{ snapshot?: ServiceContext; busy: boolean }>()
defineEmits<{ citation: [citation: Citation]; refresh: [] }>()
const eligibilityLabels = { eligible: '满足当前配置规则', ineligible: '不满足当前配置规则', undetermined: '暂无法确定' }
const missingLabels: Record<string, string> = { status_code: '订单状态', delivered_time: '签收日期' }
</script>

<template>
  <div class="source-body service-context-body">
    <p class="context-disclaimer">本次只读查询快照，并非实时设备状态。技术答复不代表维修结论。</p>
    <section v-if="!snapshot" class="context-section" role="status">
      <h3>本轮上下文待核对</h3>
      <p>{{ busy ? '当前任务或状态读取尚未结束，暂不展示旧快照。' : '本轮尚无可用快照，或问题版本已变化。旧记录不能作为当前业务事实。' }}</p>
      <button class="button secondary" :disabled="busy" @click="$emit('refresh')">重新读取状态</button>
      <small>只核对当前状态，不重新提交查询。</small>
    </section>
    <template v-else>
      <section class="context-section"><h3>本次问题</h3><p>{{ snapshot.query }}</p><small>读取时间：<time>{{ snapshot.observed_at }}</time></small></section>
      <section class="context-section"><h3>查询时授权客户</h3><p class="mono-text">客户编号：{{ snapshot.customer_id }}</p><span v-if="snapshot.demo" class="context-warning">演示业务数据</span><small>仅当前查询所选客户，不代表全部授权客户。</small></section>
      <section class="context-section"><h3>订单与商品</h3><p class="mono-text">{{ snapshot.order_id }}</p><p>记录状态：{{ snapshot.order_status }}</p><ul class="context-list"><li v-for="item in snapshot.items" :key="item.line_id"><strong>{{ item.name }}</strong><span class="mono-text">SKU：{{ item.sku_id }}</span><span v-if="item.quantity !== null">数量：{{ item.quantity }}</span><small v-if="item.line_id === snapshot.selected_line_id">本次选中商品</small></li></ul></section>
      <section class="context-section"><h3>型号与适用手册</h3><template v-if="snapshot.product"><p v-if="snapshot.product.demo_mapping" class="context-warning">演示型号映射，不代表原订单实物核验</p><p>{{ snapshot.product.name }}</p><p class="mono-text">{{ snapshot.product.model_code }}</p><small>型号关联依据：{{ snapshot.product.basis }}</small><ul class="context-list"><li v-for="manual in snapshot.manuals" :key="`${manual.document_id}:${manual.revision_id}`"><strong>{{ manual.title }}</strong><small>资料关联依据：{{ manual.basis }}</small></li></ul></template><p v-else>本轮未返回可用的型号与适用资料关联，不能推断真实设备型号。</p></section>
      <section v-if="snapshot.evidence.length" class="context-section"><h3>本轮引用</h3><button v-for="item in snapshot.evidence" :key="item.evidence_id" class="context-evidence" @click="$emit('citation', contextCitation(item, snapshot.run_id))"><strong>{{ item.title }}</strong><span>{{ item.section }}</span><small>{{ citationPages(contextCitation(item, snapshot.run_id)) }} · 查看来源</small></button><small>打开引用将切换当前侧栏，不新增一列。</small></section>
      <section class="context-section"><h3>物流记录</h3><p v-if="snapshot.logistics === null">本轮未返回物流查询结果。</p><p v-else-if="!snapshot.logistics.length">本轮未查到物流记录，不能据此推断发货或签收。</p><ul v-else class="context-list"><li v-for="(record, index) in snapshot.logistics" :key="index"><p>{{ record.tracking || '未提供物流轨迹' }}</p></li></ul></section>
      <section class="context-section"><h3>售后资格</h3><template v-if="snapshot.eligibility"><strong>{{ eligibilityLabels[snapshot.eligibility.eligibility] }}</strong><ul class="context-list"><li v-for="reason in snapshot.eligibility.reasons" :key="reason">{{ reason }}</li></ul><p v-if="snapshot.eligibility.missing_inputs.length">待核对：{{ snapshot.eligibility.missing_inputs.map(value => missingLabels[value] ?? value).join('、') }}</p><small>检查时间：{{ snapshot.eligibility.evaluated_at }}（{{ snapshot.eligibility.time_zone }}）</small><p>仅当前配置规则检查，未提交售后申请，并非保修承诺。</p></template><p v-else>本轮未返回售后资格检查结果。</p></section>
      <section v-if="snapshot.warnings.length" class="context-section"><h3>本轮限制与提示</h3><ul class="context-list"><li v-for="message in snapshot.warnings" :key="message">{{ message }}</li></ul></section>
    </template>
  </div>
</template>

<style scoped>
.service-context-body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-content: start;
  gap: 12px;
  overflow-wrap: anywhere;
  overscroll-behavior: contain;
  font-variant-numeric: tabular-nums;
}
.context-disclaimer { margin: 0; padding: 10px 12px; background: var(--color-warning-bg); border: 1px solid var(--color-warning-border); border-radius: 8px; font-size: 12px; color: var(--color-warning); }
.context-section { padding: 12px 14px; background: var(--color-surface-subtle); border: 1px solid var(--color-border); border-radius: 8px; display: grid; gap: 6px; }
.context-section h3 { margin: 0; font-size: 13px; font-weight: 600; color: var(--color-text); }
.context-section p { margin: 0; font-size: 13px; color: var(--color-secondary); }
.context-section small { font-size: 12px; color: var(--color-secondary); }
.context-warning { display: inline-block; width: fit-content; padding: 2px 8px; border-radius: 999px; background: var(--color-warning-bg); border: 1px solid var(--color-warning-border); color: var(--color-warning); font-size: 11px; font-weight: 600; }
.context-list { margin: 0; padding-left: 16px; display: grid; gap: 4px; font-size: 12.5px; color: var(--color-secondary); }
.context-evidence { display: grid; gap: 2px; text-align: left; padding: 8px 10px; background: var(--color-surface); border: 1px solid var(--color-border-strong); border-radius: 6px; cursor: pointer; }
.context-list li > :is(strong, span, small) { display: block; }
.context-section .context-evidence { min-height: 44px; color: var(--color-text); }
.context-evidence:hover { border-color: var(--color-primary-border); background: var(--color-selected); }
</style>
