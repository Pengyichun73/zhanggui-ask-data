<template>
  <aside class="preview-pane" aria-label="商品选型与来源核验示意">
    <div class="brand-lockup">
      <img src="/zhanggui-icon.png" width="32" height="32" alt="" />
      掌柜智元
    </div>
    <div class="preview-intro">
      <h2>比较型号，核对参数出处</h2>
      <p>从目录挑选候选型号，逐项比较关键规格，再打开对应的资料核对原文。</p>
    </div>
    <figure>
      <div class="preview-workbench" aria-hidden="true">
        <div class="comparison">
          <div class="strip-title">规格对比</div>
          <div class="columns">
            <span>候选型号</span><span>对比型号</span>
          </div>
          <div v-for="row in 4" :key="row" class="spec-line" :class="{ selected: row === 2 }">
            <i></i><i></i>
          </div>
        </div>
        <div class="evidence">
          <div class="strip-title">对应资料</div>
          <svg viewBox="0 0 160 192" fill="none">
            <path d="M16 4H112L144 36V188H16Z" fill="var(--color-surface)" stroke="var(--color-border-strong)" />
            <path d="M112 4V36H144M32 36H88" stroke="var(--color-primary)" stroke-width="3" />
            <path d="M32 59H124M32 72H114M32 85H88M32 145H122M32 158H96" stroke="var(--color-border-strong)" stroke-width="3" />
            <rect x="26" y="98" width="108" height="32" rx="4" fill="var(--color-selected)" stroke="var(--color-primary)" />
            <path d="M33 109H116M33 119H94" stroke="var(--color-primary)" stroke-width="3" />
          </svg>
        </div>
      </div>
      <figcaption>流程示意 · 可查看的商品与资料以登录后的授权范围为准。</figcaption>
    </figure>
  </aside>
</template>

<style scoped>
.preview-pane {
  min-width: 0;
  display: grid;
  align-content: center;
  gap: clamp(28px, 4vw, 56px);
  padding: clamp(28px, 4vw, 60px);
  background: var(--color-surface-subtle);
  border-right: 1px solid var(--color-border);
  color: var(--color-text);
}
.brand-lockup {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 18px;
  font-weight: 650;
}
.preview-intro h2 {
  margin: 0 0 12px;
  font-size: clamp(26px, 2.3vw, 34px);
  line-height: 1.3;
}
.preview-intro p {
  margin: 0;
  max-width: 26em;
  color: var(--color-secondary);
  font-size: 16px;
  line-height: 1.65;
}
figure { margin: 0; }
.preview-workbench {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr);
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 12px;
  overflow: hidden;
  box-shadow: var(--shadow-card);
}
.strip-title {
  padding: 14px 16px;
  font-size: 14px;
  font-weight: 600;
  border-bottom: 1px solid var(--color-border);
}
.columns, .spec-line {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  padding: 0 16px;
  align-items: center;
  min-height: 40px;
  border-bottom: 1px solid var(--color-border);
}
.columns { color: var(--color-secondary); background: var(--color-table-header); font-size: 13px; }
.spec-line:last-child { border-bottom: 0; }
.spec-line i {
  width: 75%;
  height: 5px;
  border-radius: 3px;
  background: var(--color-border-strong);
}
.spec-line:nth-child(odd) i { width: 58%; }
.spec-line.selected { background: var(--color-selected); }
.spec-line.selected i { background: var(--color-primary); }
.spec-line.selected i + i { width: 46%; }
.evidence { border-left: 1px solid var(--color-border); }
.evidence svg { display: block; width: min(86%, 146px); margin: 12px auto; }
figcaption { margin-top: 12px; font-size: 13px; color: var(--color-text-muted); }
</style>
