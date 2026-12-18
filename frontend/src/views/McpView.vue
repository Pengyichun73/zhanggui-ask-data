<script setup lang="ts">
import Icon from '../components/Icon.vue'
</script>

<template>
  <section class="page-view mcp-page">
    <div class="page-heading"><div><span class="eyebrow plain">MCP 接入</span><h1>工具接入控制台</h1><p>集中查看业务工具的接入与调用边界，业务权限仍由后端控制。</p></div><span class="badge">尚未接入</span></div>
    <section class="panel mcp-state" aria-labelledby="mcp-status-heading">
      <Icon name="file-text" :size="24" />
      <div><h2 id="mcp-status-heading">当前版本未提供 MCP 管理接口</h2><p>服务状态、工具目录与调用结果暂不可读取。这不代表服务已停止，也不代表连接检测失败。</p><p class="muted small">此页不会连接开发环境中的 MCP，不会自动启动服务或发起模型调用。</p></div>
    </section>
    <section class="panel mcp-capabilities" aria-labelledby="mcp-controls-heading">
      <h2 id="mcp-controls-heading">接入操作</h2>
      <p id="mcp-unavailable-reason" class="muted">后端提供受控接口与操作权限后才能启用。当前没有可复制的业务接入配置。</p>
      <div class="inline-actions wrap" aria-describedby="mcp-unavailable-reason"><button class="button secondary" type="button" disabled>启用 MCP 接入</button><button class="button secondary" type="button" disabled>停用 MCP 接入</button><button class="button secondary" type="button" disabled>检测连通性</button><button class="button secondary" type="button" disabled>复制接入配置</button></div>
      <p class="muted small">接入开关不用于启停整个项目；当前所有操作均未开放。</p>
    </section>
    <div class="mcp-sections">
      <section class="panel mcp-capabilities"><h2>受控工具目录</h2><p>尚无可读取的工具定义。</p><p class="muted small">后续按工具权限和本人资源归属控制访问。AI 查询可能生成任务记录并产生费用，不能与普通目录读取混为一类；业务写入不会随接入自动开放。</p></section>
      <section class="panel mcp-capabilities"><h2>请求与响应</h2><p>选择已获授权的工具后，才能根据真实参数定义填写请求。</p><p class="muted small">当前不提供任意地址代理或自由请求发送，不展示合成成功响应。请勿在输入框或会话中粘贴服务密钥。</p></section>
    </div>
    <p class="page-footnote">现有商品查询、知识问答与客服入口不依赖此页启停。</p>
  </section>
</template>

<style scoped>
.mcp-state, .mcp-capabilities { padding: var(--space-24); }
.mcp-state { display: flex; align-items: flex-start; gap: var(--space-16); }
.mcp-state > div { min-width: 0; }
.mcp-state p, .mcp-capabilities p { margin-block: var(--space-12); }
.mcp-sections { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr)); gap: var(--space-16); }
.mcp-sections > section { min-width: 0; }
</style>
