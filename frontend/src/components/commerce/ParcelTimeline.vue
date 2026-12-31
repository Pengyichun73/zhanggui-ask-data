<script setup lang="ts">
import type { SandboxParcel } from '../../services/commerce'

defineProps<{ parcel: SandboxParcel }>()
</script>

<template>
  <section class="parcel">
    <strong>{{ { forward: '正向配送', return: '退件', replacement: '补发' }[parcel.leg] }}</strong>
    · {{ parcel.carrier_name }} · {{ parcel.logistics_id }}
    <p v-if="parcel.anomaly_code" role="alert">物流异常，解除后仍停留在原节点。{{ parcel.anomaly_note }}</p>
    <ol v-if="parcel.nodes.length">
      <li v-for="(node, index) in parcel.nodes" :key="index">
        <b>{{ node.title }}</b>
        <time :datetime="node.time">{{ new Date(node.time).toLocaleString('zh-CN') }}</time>
        {{ node.detail }}
      </li>
    </ol>
    <p v-else>暂无可核实的轨迹。</p>
  </section>
</template>

<style scoped>
.parcel { overflow-wrap: anywhere; font-size: 13px; }
ol { display: flex; flex-wrap: wrap; gap: 10px; padding: 0; list-style: none; margin: 10px 0 0; }
li { border-left: 2px solid var(--color-primary); padding-left: 10px; min-width: 145px; }
time { display: block; color: var(--color-secondary); font-size: 12px; }
p[role="alert"] { color: var(--color-danger); }
</style>
