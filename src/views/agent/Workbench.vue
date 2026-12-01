<template>
  <OnlineWorkbench v-if="userStore.isOnline" />
  <div v-else class="workbench">
    <!-- 首屏 hero：对齐 demo，一句日期 + 一枚大额权益 + 三项迷你指标 -->
    <section class="wb-hero">
      <div class="wb-hero-main">
        <div class="wb-hero-kicker">
          {{ dateLine }} ·
          <b class="wb-scope-tag" :class="isLive ? 'is-live' : 'is-sim'">
            {{ isLive ? `实盘 · ${liveChannelLabel} 快照` : '模拟盘 · 纸面账本' }}
          </b>
        </div>
        <div class="wb-hero-kpi font-numeric">
          {{ heroEquityText }}
        </div>
        <div class="wb-hero-sub">
          {{ heroSub }}
        </div>
      </div>
      <div class="wb-hero-side">
        <div class="wb-mini">
          <span>持仓</span>
          <b class="font-numeric">{{ displayPositionCount }}</b>
        </div>
        <div class="wb-mini">
          <span>最大单只</span>
          <b class="font-numeric">{{ maxWeightText }}</b>
        </div>
        <div class="wb-mini">
          <span>信任</span>
          <b class="font-numeric">{{ trust ? trust.current_level : '—' }}</b>
        </div>
      </div>
      <div class="wb-hero-actions">
        <!-- 左侧导航的「待确认」红色徽标数就是这里：首屏必须给一个能点到底部清单的入口，
             否则徽标说有 5 条、页面上却只剩一张 hero 卡，用户会以为丢了（2026-12-01 反馈）。
             实盘视图不加载模拟建议，这里连带不渲染，避免模拟文案串进实盘。 -->
        <el-button
          v-if="!isLive && advices.length"
          size="small"
          @click="jumpToDecisions"
        >
          待你处理 ({{ advices.length }})
        </el-button>
        <el-button
          size="small"
          :icon="Refresh"
          :loading="loading"
          @click="load"
        >
          刷新
        </el-button>
        <el-button size="small" @click="router.push('/agent/alerts').catch(() => {})">
          告警中心{{ visibleP0.length ? ` (${visibleP0.length})` : '' }}
        </el-button>
        <el-button
          size="small"
          type="primary"
          :icon="ChatDotRound"
          @click="focusAgent('帮我梳理一下当前账户与策略的整体情况，并给出今天优先要做的事')"
        >
          和策略智能体对话
        </el-button>
      </div>
    </section>

    <el-alert
      v-if="engineWarming"
      class="wb-engine"
      type="info"
      :closable="false"
      show-icon
      title="正在启动本机引擎"
      description="首次启动要装 Python 依赖，通常 10–30 秒；连上后会自动恢复，不用去改环境设置。"
    />

    <el-alert
      v-if="engineError && !engineWarming"
      class="wb-engine"
      type="error"
      :closable="false"
      show-icon
      title="本机量化引擎未连接"
      :description="engineHelp"
    />

    <!-- P0 告警横幅：打断，不藏在卡片里。已恢复的行情告警不进横幅（记录仍在告警中心） -->
    <div v-if="visibleP0.length" class="wb-p0">
      <span class="wb-p0-tag">P0</span>
      <span class="wb-p0-msg">{{ visibleP0[0].message }}</span>
      <span v-if="(visibleP0[0].repeat_count || 1) > 1" class="wb-p0-more">同规则重复 {{ visibleP0[0].repeat_count }} 次</span>
      <span v-else-if="visibleP0.length > 1" class="wb-p0-more">+{{ visibleP0.length - 1 }}</span>
      <span v-if="p0NotifyState === 'denied'" class="wb-p0-note">桌面通知被拒</span>
      <button class="wb-p0-btn primary" type="button" @click="router.push('/agent/alerts').catch(() => {})">
        去处理
      </button>
      <button class="wb-p0-btn" type="button" @click="ackP0(visibleP0[0])">确认</button>
    </div>
    <p v-else-if="p0Error" class="wb-note error">
      P0 告警读取失败：{{ p0Error }}
    </p>
    <p v-else-if="hidingRecoveredAlert" class="wb-note">
      有 {{ p0Alerts.length }} 条行情告警已恢复（行情现在可用），已从首屏收起；记录保留在告警中心。
    </p>

    <!-- 本机脉搏：本机账本聚合的净值 + 今天的委托分布（单机模式只读本机，不连云端） -->
    <div class="wb-pulse">
      <div class="wb-pulse-head">
        <span class="wb-pulse-title">本机账本</span>
        <span class="wb-pulse-hint">本机引擎 · 不经过云端</span>
      </div>
      <LivePulsePanel source="local" :mode="isLive ? 'LIVE' : 'SIM'" />
    </div>

    <!-- 实盘视图：只展示券商只读快照与 mode=live 的运行，不加载模拟账本/建议/回测 -->
    <template v-if="isLive">
      <div class="wb-live-scope">
        <span class="wb-live-scope-tag">实盘视图</span>
        <span>只展示券商只读快照与实盘运行；本页不下单，所有委托由策略运行经风控闸门发出。</span>
      </div>

      <div class="wb-demo-grid">
        <section class="wb-card">
          <header class="wb-card-head">
            <span class="wb-card-title">实盘策略运行</span>
            <span class="wb-card-hint">{{ runningRuns.length ? `${runningRuns.length} 个在跑` : '本机引擎' }}</span>
          </header>
          <div v-if="runsError" class="wb-empty error">{{ runsError }}</div>
          <ul v-else-if="runningRuns.length" class="wb-list wb-list--compact">
            <li v-for="r in runningRuns.slice(0, 4)" :key="r.id" class="wb-strategy">
              <span class="wb-strategy-name">{{ r.strategyName }}</span>
              <span class="wb-strategy-origin">实盘 · {{ r.channel }}</span>
              <span class="wb-strategy-tag ok">{{ runPhaseText(r) }}</span>
            </li>
          </ul>
          <div v-else class="wb-empty">
            当前没有运行中的实盘策略
            <el-button link type="primary" @click="go('/agent/runs')">去策略运行</el-button>
          </div>
        </section>

        <section class="wb-card">
          <header class="wb-card-head">
            <span class="wb-card-title">券商持仓</span>
            <span class="wb-card-hint">只读快照 · {{ displayPositionCount }} 只</span>
          </header>
          <ul v-if="displayPositions.length" class="wb-list wb-list--compact">
            <li v-for="p in displayPositions.slice(0, 4)" :key="p.symbol" class="wb-strategy">
              <span class="wb-strategy-name font-numeric">{{ p.symbol }}</span>
              <span class="wb-strategy-origin font-numeric">{{ p.qty }} 股</span>
              <span class="wb-strategy-version font-numeric">{{ p.avgCost === null ? '成本 —' : p.avgCost.toFixed(2) }}</span>
            </li>
          </ul>
          <div v-else class="wb-empty">
            {{ liveLoading ? '券商账户读取中…' : (liveError || '券商未返回持仓') }}
          </div>
        </section>

        <section class="wb-card">
          <header class="wb-card-head">
            <span class="wb-card-title">实盘通道</span>
            <span class="wb-strategy-tag" :class="liveChannelReady ? 'ok' : 'warn'">{{ liveChannelText }}</span>
          </header>
          <div class="wb-health"><span>本机引擎</span><b :class="engineOnline ? 'ok' : 'muted'">{{ engineOnline ? '已连接' : engineWarming ? '启动中' : '未连接' }}</b></div>
          <div class="wb-health"><span>行情源</span><b class="font-numeric" :class="marketOnline ? 'ok' : 'muted'">{{ marketOnline ? 'FQGate 在线' : '不可用' }}</b></div>
          <div class="wb-health wb-health--link" :title="capsChipHint" @click="openDataCapabilities">
            <span>数据能力</span>
            <b class="font-numeric" :class="capsChipTone">{{ capsChipText }}</b>
          </div>
          <div class="wb-health"><span>执行会话</span><b class="font-numeric">{{ traderSessions ? traderSessions + ' 会话' : '未连接' }}</b></div>
          <div class="wb-health"><span>快照时间</span><b class="font-numeric">{{ liveSnapshotTime }}</b></div>
        </section>
      </div>

      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">实盘账户明细</span>
          <span class="wb-card-hint">券商只读快照 · 无下单入口</span>
        </header>
        <div class="wb-metrics">
          <div class="wb-metric">
            <span class="wb-metric-value font-numeric">{{ fmtMoney(liveField('totalAsset')) }}</span>
            <span class="wb-metric-label">总资产</span>
          </div>
          <div class="wb-metric">
            <span class="wb-metric-value font-numeric">{{ fmtMoney(liveField('availableAmount')) }}</span>
            <span class="wb-metric-label">可用资金</span>
          </div>
          <div class="wb-metric">
            <span class="wb-metric-value font-numeric">{{ fmtMoney(liveField('marketValue')) }}</span>
            <span class="wb-metric-label">持仓市值</span>
          </div>
          <div class="wb-metric">
            <span class="wb-metric-value font-numeric">{{ fmtMoney(liveField('dayProfit')) }}</span>
            <span class="wb-metric-label">当日盈亏</span>
          </div>
          <div class="wb-metric">
            <span class="wb-metric-value font-numeric">{{ fmtMoney(liveField('totalProfit')) }}</span>
            <span class="wb-metric-label">累计盈亏</span>
          </div>
        </div>
        <p v-if="liveAccount?.account.partial" class="wb-note">
          券商快照字段不完整：{{ (liveAccount.account.missingFields || []).join('、') || '部分指标不可用' }}
        </p>
      </section>

      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">实盘持仓风险</span>
          <span class="wb-card-hint">仅券商快照口径</span>
        </header>
        <div v-if="liveRiskView" class="wb-metrics">
          <div v-for="m in liveRiskView.metrics" :key="m.label" class="wb-metric">
            <span class="wb-metric-value" :class="'tone-' + m.tone">{{ m.value }}</span>
            <span class="wb-metric-label">{{ m.label }}</span>
          </div>
        </div>
        <div v-else class="wb-empty">{{ liveRiskEmpty }}</div>
        <p v-if="liveRiskView" class="wb-note">{{ liveRiskView.note }}</p>
      </section>

      <section class="wb-card wb-live-actions">
        <header class="wb-card-head">
          <span class="wb-card-title">实盘操作入口</span>
          <span class="wb-card-hint">工作台只读</span>
        </header>
        <p class="wb-note">这里不提供买入、卖出、改量按钮。要启动或停止实盘策略，去策略运行；要看资金账户全量快照，去交易账本。</p>
        <div class="wb-live-buttons">
          <el-button size="small" type="primary" @click="go('/agent/runs')">去策略运行</el-button>
          <el-button size="small" @click="go('/agent/trading-hub')">查看券商账本</el-button>
          <el-button size="small" @click="go('/agent/alerts')">告警中心</el-button>
          <el-button size="small" @click="go('/agent/channels')">检查交易通道</el-button>
        </div>
      </section>

      <el-alert
        class="wb-tip"
        type="warning"
        :closable="false"
        show-icon
        title="当前只展示实盘数据"
        description="模拟账本、模拟建议、策略信任与历史回测收益在实盘视图下不加载、不显示；读不到券商数据时显示「不可用」，不用其他账户的数字补位。"
      />
    </template>

    <!-- 模拟视图：纸面账本 / 模拟运行 / 本机回测 / 模拟建议 -->
    <template v-else>
    <!-- demo 三卡：策略运行 / 持仓 / 引擎健康 -->
    <div class="wb-demo-grid">
      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">策略运行</span>
          <span class="wb-card-hint">{{ runningRuns.length ? `${runningRuns.length} 个在跑` : '本机引擎' }}</span>
        </header>
        <div v-if="runsError" class="wb-empty error">{{ runsError }}</div>
        <ul v-else-if="runningRuns.length" class="wb-list wb-list--compact">
          <li v-for="r in runningRuns.slice(0, 4)" :key="r.id" class="wb-strategy">
            <span class="wb-strategy-name">{{ r.strategyName }}</span>
            <span class="wb-strategy-origin">模拟</span>
            <span class="wb-strategy-tag ok">{{ runPhaseText(r) }}</span>
          </li>
        </ul>
        <div v-else class="wb-empty">
          没有运行中的{{ isLive ? '实盘' : '模拟' }}策略
          <el-button link type="primary" @click="router.push('/agent/runs').catch(() => {})">
            去策略运行
          </el-button>
        </div>
      </section>

      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">持仓</span>
          <span class="wb-card-hint">按成本价 · {{ displayPositionCount }} 只</span>
        </header>
        <ul v-if="displayPositions.length" class="wb-list wb-list--compact">
          <li v-for="p in displayPositions.slice(0, 4)" :key="p.symbol" class="wb-strategy">
            <span class="wb-strategy-name font-numeric">{{ p.symbol }}</span>
            <span class="wb-strategy-origin font-numeric">{{ p.qty }} 股</span>
            <span class="wb-strategy-version font-numeric">{{ p.avgCost === null ? '成本 —' : p.avgCost.toFixed(2) }}</span>
          </li>
        </ul>
        <div v-else class="wb-empty">
          模拟盘当前空仓
        </div>
      </section>

      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">引擎健康</span>
          <span class="wb-strategy-tag" :class="engineOnline ? 'ok' : 'warn'">
            {{ engineOnline ? '运行中' : engineIdle ? '待启动' : engineWarming ? '启动中' : '未连接' }}
          </span>
        </header>
        <div class="wb-health"><span>行情源</span><b class="font-numeric" :class="marketOnline ? 'ok' : 'muted'">{{ marketOnline ? 'FQGate 在线' : '不可用' }}</b></div>
        <div class="wb-health wb-health--link" :title="capsChipHint" @click="openDataCapabilities">
          <span>数据能力</span>
          <b class="font-numeric" :class="capsChipTone">{{ capsChipText }}</b>
        </div>
        <div class="wb-health"><span>执行通道</span><b class="font-numeric">{{ traderSessions ? traderSessions + ' 会话' : '未连接' }}</b></div>
        <div class="wb-health"><span>信任等级</span><b class="font-numeric">{{ trust ? trust.current_level : '—' }}</b></div>
      </section>
    </div>

    <!-- demo 净值曲线 + 回测概览（真实数据：本机策略最近一次成功回测）
         回测收益属于模拟口径，实盘视图不展示，避免与实盘快照混看 -->
    <div v-if="!isLive" class="wb-demo-grid2">
      <section class="wb-card wb-chart-card">
        <header class="wb-card-head">
          <div class="wb-chart-title">
            <span class="wb-card-title">净值曲线</span>
            <span v-if="latestBacktest" class="wb-chart-sub">
              {{ latestBacktest.strategyName }} · {{ shortDate(latestBacktest.record.created_at) }}
              <template v-if="latestBacktest.record.market_source"> · {{ marketSourceText(latestBacktest.record.market_source) }}</template>
            </span>
          </div>
          <span v-if="latestResult" class="wb-chart-badge" :class="signClass(curveChangePct)">
            {{ fmtPct(curveChangePct) }}
          </span>
        </header>

        <div v-if="latestResult" class="wb-chart-kpis">
          <div class="wb-chart-kpi">
            <em>回测收益</em>
            <b class="font-numeric" :class="signClass(latestResult.return_pct)">{{ fmtPct(latestResult.return_pct) }}</b>
          </div>
          <div class="wb-chart-kpi">
            <em>最大回撤</em>
            <b class="font-numeric down">{{ curveDrawdownPct === null ? '—' : `-${curveDrawdownPct.toFixed(2)}%` }}</b>
          </div>
          <div class="wb-chart-kpi">
            <em>年化</em>
            <b class="font-numeric" :class="signClass(latestResult.annualized_return)">{{ fmtPct(latestResult.annualized_return) }}</b>
          </div>
          <div class="wb-chart-kpi">
            <em>夏普</em>
            <b class="font-numeric">{{ fmtRatio(latestResult.sharpe_ratio) }}</b>
          </div>
          <div class="wb-chart-kpi">
            <em>胜率</em>
            <b class="font-numeric">{{ winRatePct(latestResult.trades?.win_rate) === null ? '—' : `${winRatePct(latestResult.trades?.win_rate)!.toFixed(1)}%` }}</b>
          </div>
        </div>

        <div v-if="curvePoints.length >= 2" class="wb-chart">
          <div class="wb-chart-axis-y font-numeric">
            <span v-for="g in [...curveGrid].reverse()" :key="`y-${g.y}`">{{ fmtCompact(g.value) }}</span>
          </div>
          <div class="wb-chart-plot" @mousemove="onCurveMove" @mouseleave="curveHover = null">
            <svg class="wb-curve" viewBox="0 0 620 132" preserveAspectRatio="none">
              <defs>
                <linearGradient id="wbCurveFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stop-color="var(--kk-brand)" stop-opacity="0.30" />
                  <stop offset="100%" stop-color="var(--kk-brand)" stop-opacity="0.02" />
                </linearGradient>
              </defs>
              <line
                v-for="g in curveGrid"
                :key="`g-${g.y}`"
                x1="0"
                :y1="g.y"
                x2="620"
                :y2="g.y"
                class="wb-curve-grid"
              />
              <polygon :points="curveAreaPoints" fill="url(#wbCurveFill)" />
              <polyline :points="curvePolyline" class="wb-curve-line" />
              <line v-if="curveHover" :x1="curveHover.x" y1="0" :x2="curveHover.x" :y2="132" class="wb-curve-hline" />
              <circle v-if="curveHover" :cx="curveHover.x" :cy="curveHover.y" r="3.4" class="wb-curve-dot" />
            </svg>
            <div v-if="curveHover" class="wb-curve-tip" :style="{ left: `${curveHover.left}%` }">
              <b class="font-numeric">{{ fmtMoney(curveHover.value) }}</b>
              <span class="font-numeric">{{ curveHover.date }}</span>
            </div>
          </div>
        </div>
        <div v-else class="wb-empty">
          还没有成功的回测记录，去策略页跑一次再回来
        </div>

        <div v-if="curvePoints.length >= 2" class="wb-chart-axis-x font-numeric">
          <span>{{ curveSeries[0]?.date }}</span>
          <span>{{ curveSeries[curveSeries.length - 1]?.date }}</span>
        </div>
        <div v-if="latestBacktest" class="wb-chart-foot">
          <span class="font-numeric">{{ curveRangeLabel }}</span>
          <button class="wb-link" type="button" @click="goBacktest(latestBacktest.record.strategy_id)">到回测页看明细 →</button>
        </div>
      </section>

      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">回测概览</span>
          <span class="wb-card-hint">{{ latestBacktest ? relTime(latestBacktest.record.created_at) : '—' }}</span>
        </header>
        <div v-if="latestBacktest" class="wb-metric-grid">
          <div class="wb-metric">
            <em>年化收益</em>
            <b class="font-numeric" :class="signClass(latestResult?.annualized_return)">{{ fmtPct(latestResult?.annualized_return) }}</b>
          </div>
          <div class="wb-metric">
            <em>最大回撤</em>
            <b class="font-numeric down">{{ latestResult?.max_drawdown_pct === undefined || latestResult?.max_drawdown_pct === null ? '—' : `-${Math.abs(Number(latestResult.max_drawdown_pct)).toFixed(2)}%` }}</b>
          </div>
          <div class="wb-metric">
            <em>夏普 / 卡玛</em>
            <b class="font-numeric">{{ fmtRatio(latestResult?.sharpe_ratio) }} / {{ fmtRatio(latestResult?.calmar_ratio) }}</b>
          </div>
          <div class="wb-metric">
            <em>胜率</em>
            <b class="font-numeric">{{ winRatePct(latestResult?.trades?.win_rate) === null ? '—' : `${winRatePct(latestResult?.trades?.win_rate)!.toFixed(1)}%` }}</b>
          </div>
        </div>
        <div v-if="latestBacktest" class="wb-health"><span>策略</span><b>{{ latestBacktest.strategyName }}</b></div>
        <div v-if="latestBacktest" class="wb-health"><span>回测区间</span><b class="font-numeric">{{ curveRangeLabel }}</b></div>
        <div v-if="latestBacktest" class="wb-health"><span>成交笔数</span><b class="font-numeric">{{ latestResult?.trades?.total ?? '—' }}</b></div>
        <div v-if="!latestBacktest" class="wb-empty">暂无数据</div>
      </section>
    </div>

    <section class="wb-card">
      <header class="wb-card-head">
        <span class="wb-card-title">最近回测</span>
        <span class="wb-card-hint">本机运行 · {{ recentBacktests.length }} 条</span>
      </header>
      <table v-if="recentBacktests.length" class="wb-table wb-table-bt">
        <thead>
          <tr>
            <th>策略</th>
            <th>回测时间</th>
            <th class="r">收益</th>
            <th class="r">最大回撤</th>
            <th class="r">夏普</th>
            <th class="r">胜率</th>
            <th class="r"></th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="b in recentBacktests"
            :key="b.record.id"
            class="wb-row-clickable"
            @click="goBacktest(b.record.strategy_id)"
          >
            <td class="wb-cell-name">{{ b.strategyName }}</td>
            <td class="font-numeric muted">{{ relTime(b.record.created_at) }}</td>
            <td class="r font-numeric" :class="signClass(b.result.return_pct)">{{ fmtPct(b.result.return_pct) }}</td>
            <td class="r font-numeric down">{{ b.result.max_drawdown_pct === undefined || b.result.max_drawdown_pct === null ? '—' : `-${Math.abs(Number(b.result.max_drawdown_pct)).toFixed(2)}%` }}</td>
            <td class="r font-numeric">{{ fmtRatio(b.result.sharpe_ratio) }}</td>
            <td class="r font-numeric">{{ winRatePct(b.result.trades?.win_rate) === null ? '—' : `${winRatePct(b.result.trades?.win_rate)!.toFixed(1)}%` }}</td>
            <td class="r wb-cell-go">明细 →</td>
          </tr>
        </tbody>
      </table>
      <div v-else class="wb-empty">还没有回测记录</div>
    </section>

    <!-- demo 之外的决策区折叠在底部：待你处理/持仓风险/策略库/复盘仍在，不丢功能 -->
    <details
      ref="decisionFold"
      class="wb-decision-fold"
      open
    >
      <summary>
        <span>决策与风控 · {{ advices.length }} 条待你处理</span>
        <!-- 两态提示：默认展开，收起后才说「展开」，别一直挂着「收起 / 展开」让人猜现状 -->
        <span class="wb-fold-hint wb-fold-hint--open">收起</span>
        <span class="wb-fold-hint wb-fold-hint--closed">展开</span>
      </summary>

    <div class="wb-grid">
      <!-- 1. 待你处理 -->
      <section class="wb-card wb-card--wide">
        <header class="wb-card-head">
          <span class="wb-card-title">
            待你处理 <em v-if="advices.length">({{ advices.length }})</em>
          </span>
          <span class="wb-card-hint">本机建议 · 五要素齐备才可确认</span>
        </header>

        <div
          v-if="loading"
          class="wb-empty"
        >
          读取中…
        </div>
        <div
          v-else-if="todoError"
          class="wb-empty error"
        >
          {{ todoError }}
        </div>
        <div
          v-else-if="!advices.length"
          class="wb-empty"
        >
          今天没有待处理的建议
        </div>
        <ul
          v-else
          class="wb-list wb-list--scroll wb-list--full"
        >
          <li
            v-for="item in advices"
            :key="item.id"
            class="wb-advice"
          >
            <!-- W2-1：五要素卡；缺字段就只显示「信息不足，无法确认」，确认按钮随之禁用 -->
            <ConfirmCard
              :advice="item"
              :view="cardView(item)"
            />
            <div class="wb-advice-actions">
              <el-button
                size="small"
                type="primary"
                :loading="decidingId === item.id"
                :disabled="!cardView(item).ready || cardView(item).blockers.length > 0 || (decidingId !== null && decidingId !== item.id)"
                :title="confirmDisabledTip(item)"
                @click="decide(item, 'accept')"
              >
                确认
              </el-button>
              <el-button
                size="small"
                :disabled="decidingId !== null"
                title="改量会保留原建议并作废，按新数量生成一条待确认建议"
                @click="startRevise(item)"
              >
                改量
              </el-button>
              <el-button
                size="small"
                :disabled="decidingId !== null"
                @click="startReject(item)"
              >
                拒绝
              </el-button>
            </div>

            <!-- 拒绝原因：三个可选原因落到 reject_reason，台账可筛（W2-2） -->
            <div
              v-if="rejectingId === item.id"
              class="wb-inline"
            >
              <span class="wb-inline-label">拒绝原因</span>
              <el-button
                size="small"
                :loading="decidingId === item.id"
                @click="decide(item, 'reject', 'too_expensive')"
              >
                太贵
              </el-button>
              <el-button
                size="small"
                :loading="decidingId === item.id"
                @click="decide(item, 'reject', 'disagree_logic')"
              >
                不同意逻辑
              </el-button>
              <el-button
                size="small"
                :loading="decidingId === item.id"
                @click="decide(item, 'reject', 'already_bought')"
              >
                已自己买
              </el-button>
              <el-button
                size="small"
                text
                :disabled="decidingId === item.id"
                @click="rejectingId = null"
              >
                取消
              </el-button>
            </div>

            <!-- 改量：不原地改 qty，原建议作废 + 生成新建议（W2-2） -->
            <div
              v-if="revisingId === item.id"
              class="wb-inline"
            >
              <span class="wb-inline-label">数量改为</span>
              <input
                v-model.number="reviseQty"
                class="wb-inline-input"
                type="number"
                min="1"
                step="100"
              >
              <el-button
                size="small"
                type="primary"
                :loading="revising === item.id"
                :disabled="!Number.isFinite(reviseQty) || reviseQty <= 0"
                @click="submitRevise(item)"
              >
                提交改量
              </el-button>
              <el-button
                size="small"
                text
                :disabled="revising === item.id"
                @click="revisingId = null"
              >
                取消
              </el-button>
            </div>
          </li>
        </ul>

        <!-- 回执卡（W2-4）：结果不明时只给"查询委托"，不给重新下单 -->
        <ReceiptCard
          v-if="receipt"
          class="wb-receipt"
          :receipt="receipt"
          :refreshing="receiptBusy"
          @refresh="refreshReceipt"
        />

        <!-- 拒绝记录：默认收起，展开后可筛选三种原因（W2-2 DoD「可在台账筛出」的轻量落地） -->
        <details class="wb-rejected wb-more">
          <summary class="wb-rejected-head">
            <span class="wb-rejected-title">拒绝记录（{{ rejected.length }}）</span>
            <span class="wb-more-hint">展开查看</span>
          </summary>
          <div class="wb-rejected-filters">
            <button
              v-for="chip in rejectChips"
              :key="chip.value"
              class="wb-chip"
              :class="{ 'wb-chip--active': rejectFilter === chip.value }"
              @click="setRejectFilter(chip.value)"
            >
              {{ chip.label }}
            </button>
          </div>
          <div
            v-if="rejectError"
            class="wb-empty error"
          >
            {{ rejectError }}
          </div>
          <div
            v-else-if="!rejected.length"
            class="wb-empty"
          >
            {{ rejectFilter ? '这个原因下还没有拒绝记录' : '还没有拒绝记录' }}
          </div>
          <ul
            v-else
            class="wb-rejected-list"
          >
            <li
              v-for="item in rejected"
              :key="item.id"
              class="wb-rejected-row"
            >
              <span class="wb-rejected-time">{{ shortTime(item.decided_at || item.created_at) }}</span>
              <span class="wb-rejected-symbol">{{ item.symbol }}</span>
              <span class="wb-rejected-side">{{ item.side === 'buy' ? '买入' : '卖出' }} {{ item.qty }} 股</span>
              <span class="wb-rejected-reason">{{ rejectReasonLabel(item.reject_reason) }}</span>
            </li>
          </ul>
        </details>
      </section>

      <!-- 2. 持仓风险 -->
      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">持仓风险</span>
          <span class="wb-card-hint">本机持仓</span>
        </header>

        <!-- W1-4：三项指标由 quant-desk `/api/risk/overview` 用同一份持仓快照算，
             前端只负责展示口径；今日浮亏在行情不可用时显示「不可用」，不补 0。 -->
        <div
          v-if="riskView"
          class="wb-metrics"
        >
          <div
            v-for="m in riskView.metrics"
            :key="m.label"
            class="wb-metric"
          >
            <span
              class="wb-metric-value"
              :class="'tone-' + m.tone"
            >{{ m.value }}</span>
            <span class="wb-metric-label">{{ m.label }}</span>
          </div>
        </div>
        <div
          v-else
          class="wb-metrics"
        >
          <div class="wb-metric">
            <span class="wb-metric-value">{{ risk.source === 'none' ? '不可用' : risk.count }}</span>
            <span class="wb-metric-label">持仓只数</span>
          </div>
          <div class="wb-metric">
            <span class="wb-metric-value">{{ risk.maxWeightPct === null ? '—' : risk.maxWeightPct + '%' }}</span>
            <span class="wb-metric-label">最大单只占比</span>
          </div>
          <div class="wb-metric">
            <!-- none 是「读不到」，不是「没有」：写成「无」等于告诉用户持仓被清零了 -->
            <span class="wb-metric-value">{{ risk.source === 'paper' ? '模拟盘' : '不可用' }}</span>
            <span class="wb-metric-label">数据来源</span>
          </div>
        </div>
        <p class="wb-note">
          {{ riskView ? riskView.note : risk.note }}
        </p>
        <p
          v-if="riskView && riskView.metrics.some((m) => m.hint)"
          class="wb-note wb-note--hints"
        >
          <span
            v-for="m in riskView.metrics"
            :key="m.label"
          >{{ m.label }}：{{ m.hint }}</span>
        </p>
      </section>

      <!-- 3. 策略库 -->
      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">
            策略库
            <em v-if="strategies.length">
              (本机 {{ localStrategyCount }}<span v-if="userStore.isStandalone"> · 共享需在线</span><span v-else> · 共享 {{ sharedStrategyCount }}</span>)
            </em>
          </span>
          <button
            class="wb-link"
            @click="go('/agent/strategy')"
          >
            去策略开发
          </button>
        </header>

        <div
          v-if="loading"
          class="wb-empty"
        >
          读取中…
        </div>
        <div
          v-else-if="strategyError"
          class="wb-empty error"
        >
          {{ strategyError }}
        </div>
        <div
          v-else-if="!strategies.length"
          class="wb-empty"
        >
          两个库都还没有策略
          <el-button
            link
            type="primary"
            @click="focusAgent(strategyPrompt)"
          >
            描述一个想法，让 Agent 起草
          </el-button>
        </div>
        <ul
          v-else
          class="wb-list wb-list--compact"
        >
          <li
            v-for="s in strategies.slice(0, 4)"
            :key="s.key"
            class="wb-strategy"
          >
            <span class="wb-strategy-name">{{ s.name }}</span>
            <span class="wb-strategy-origin">{{ s.origin === 'local' ? '本机' : '共享' }}</span>
            <span
              class="wb-strategy-tag"
              :class="strategyStatusText(s.status).tone"
            >
              {{ strategyStatusText(s.status).text }}
            </span>
            <span
              v-if="s.version !== null"
              class="wb-strategy-version"
            >v{{ s.version }}</span>
          </li>
        </ul>
      </section>

      <!-- 4. 最近复盘 -->
      <section class="wb-card">
        <header class="wb-card-head">
          <span class="wb-card-title">最近复盘</span>
          <span class="wb-card-hint">本机台账</span>
          <button
            class="wb-link"
            @click="router.push('/agent/ledger').catch(() => {})"
          >
            看全部台账 →
          </button>
        </header>

        <div
          v-if="loading"
          class="wb-empty"
        >
          读取中…
        </div>
        <div
          v-else-if="statsError"
          class="wb-empty error"
        >
          {{ statsError }}
        </div>
        <template v-else>
          <p class="wb-stats-line">
            {{ adviceStatsLine(stats) }}
          </p>
          <p class="wb-note">
            台账页按「全部日期」列出记录，这张卡只统计上面的时间窗；两边数字不一样是口径不同，不是算错。
          </p>
          <div
            v-if="trust"
            class="wb-trust"
          >
            <div class="wb-trust-head">
              <span>信任 {{ trust.current_level }} → {{ trust.target_level }}</span>
              <span class="wb-trust-progress">样本 {{ trust.samples }}/{{ trust.samples_needed }}</span>
            </div>
            <ul
              v-if="trust.blockers.length"
              class="wb-trust-blockers"
            >
              <li
                v-for="b in trust.blockers.slice(0, 2)"
                :key="b"
              >
                {{ b }}
              </li>
            </ul>
            <p
              v-else
              class="wb-note"
            >
              已满足升级条件，可在设置里确认升级。
            </p>
          </div>
        </template>
      </section>
    </div>

    <div class="wb-quick">
      <div class="wb-quick-title">
        快捷指令
      </div>
      <div class="wb-quick-list">
        <el-button
          v-for="q in quickPrompts"
          :key="q.label"
          round
          size="small"
          @click="focusAgent(q.prompt)"
        >
          {{ q.label }}
        </el-button>
      </div>
    </div>

    <el-alert
      class="wb-tip"
      type="info"
      :closable="false"
      show-icon
      title="当前只展示模拟盘数据"
      description="建议、策略、持仓与复盘读的是本机 quant-desk 的纸面账本与本机回测；券商账户、实盘委托与实盘持仓在模拟视图下不加载、不显示。行情不可用时只显示「不可用」。"
    />
    </details>
    </template>

    <ConfirmPinDialog
      v-model="pinDialog.visible"
      :mode="pinDialog.mode"
      :action-text="pinDialog.actionText"
      :busy="pinDialog.busy"
      :server-error="pinDialog.error"
      @submit="onConfirmSubmit"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ChatDotRound, Refresh } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'
import { useChatStore } from '@/stores/chat'
import { useEngineStatus } from '@/composables/useEngineStatus'
import {
  LocalApiError,
  decideLocalAdvice,
  getLocalAdviceStats,
  getLocalAdviceReceipt,
  getLocalChannelAccount,
  getLocalConfirmState,
  getLocalHealth,
  getLocalPaperSummaryTyped,
  getLocalRiskOverview,
  getLocalTraderPosition,
  getLocalTrust,
  listLocalAdvice,
  listLocalRuns,
  listLocalStrategyBacktests,
  reviseLocalAdvice,
  type LocalAdvice,
  type LocalAdviceStats,
  type LocalBacktestRecord,
  type LocalBacktestResult,
  type LocalChannelAccount,
  type LocalPaperSummary,
  type LocalTradeChannel,
  type LocalReceipt,
  type LocalRun,
  type LocalTrust,
} from '@/api/modules/local'
import {
  listLibraryStrategies,
  type LibraryStrategy,
} from '@/api/modules/strategy-library'
import {
  adviceStatsLine,
  positionRisk,
  rejectReasonLabel,
  riskOverviewView,
  strategyStatusText,
  type PositionRisk,
  type RiskOverviewView,
} from '@/utils/personal-workbench'
import { resolveLiveChannel } from '@/utils/live-channel'
import { channelLabelText } from '@/utils/channel-label'
import {
  confirmCardView,
  type ConfirmCardAccount,
  type ConfirmCardLimits,
  type ConfirmCardView,
} from '@/utils/confirm-card'
import ConfirmCard from './components/ConfirmCard.vue'
import ConfirmPinDialog from './components/ConfirmPinDialog.vue'
import LivePulsePanel from './components/LivePulsePanel.vue'
import OnlineWorkbench from './components/OnlineWorkbench.vue'
import ReceiptCard from './components/ReceiptCard.vue'
import { useP0Alerts } from '@/composables/useP0Alerts'
import { useCapabilitySummary } from '@/composables/useCapabilitySummary'
import { useTradingModeStore } from '@/stores/trading-mode'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()
const chatStore = useChatStore()

// 页末「决策与风控」折叠区（待你处理/持仓风险/策略库/复盘），首屏按钮靠它定位
const decisionFold = ref<HTMLDetailsElement | null>(null)

// 数据能力常驻 chip：只读矩阵（60 秒 TTL，不触发探测），点击去设置页看明细
const {
  summary: capsSummary,
  ensure: ensureCaps
} = useCapabilitySummary()
const capsChipText = computed(() => {
  const s = capsSummary.value
  return s ? `${s.ok}/${s.total}` : '—'
})
const capsChipTone = computed(() => {
  const s = capsSummary.value
  if (!s) return 'muted'
  if (s.ok === s.total) return 'ok'
  return s.ok > 0 ? 'warn' : 'err'
})
const capsChipHint = computed(() => {
  const s = capsSummary.value
  if (!s) return '数据能力还未探测'
  return `可用 ${s.ok} 项 · 缺失 ${s.missing} 项 · 规划中 ${s.planned} 项`
})

function openDataCapabilities() {
  void router.push({ path: '/agent/settings', query: { focus: 'data-capability' } })
}

const DATA_CAPS_WARN_KEY = 'kkq.dataCaps.firstWarn'

/** 首次发现缺失只提示一次：之后靠 chip 常驻，不再弹窗 */
function warnMissingCapsOnce() {
  if (localStorage.getItem(DATA_CAPS_WARN_KEY)) return
  const s = capsSummary.value
  if (!s || !s.missing) return
  localStorage.setItem(DATA_CAPS_WARN_KEY, '1')
  ElMessage({
    type: 'warning',
    duration: 6000,
    showClose: true,
    message: `本机有 ${s.missing} 项数据能力不可用：依赖它们的策略会在回测/启动前被提示，点顶部「数据能力」可查看怎么补。`
  })
}

const displayName = computed(() => userStore.nickname || userStore.username || '交易员')
const greeting = computed(() => {
  const h = new Date().getHours()
  if (h < 6) return '凌晨好'
  if (h < 12) return '早上好'
  if (h < 14) return '中午好'
  if (h < 18) return '下午好'
  return '晚上好'
})

const loading = ref(true)
/** P0 告警横幅（W4-1）：打断视线，不进网格；轮询 60s，同一告警只弹一次桌面通知 */
const {
  alerts: p0Alerts,
  error: p0Error,
  notifyState: p0NotifyState,
  ack: ackP0,
} = useP0Alerts()

/**
 * 告警台账是**历史记录**，而横幅讲的是"现在要处理什么"。
 * 行情网关恢复后，那条"行情网关 离线"的旧告警仍会以 P0 顶在首屏，和右上角
 * 「行情正常」的实时 chip 自相矛盾（真机反馈：下面显示行情在线，却一直提示网关离线）。
 * 所以这里按实时状态把已恢复的行情告警从横幅里摘掉，记录本身仍完整保留在告警中心。
 */
const visibleP0 = computed(() =>
  marketOnline.value
    ? p0Alerts.value.filter((a) => !/行情|网关|fqgate|market/i.test(a.message || ''))
    : p0Alerts.value
)
const hidingRecoveredAlert = computed(() => visibleP0.value.length !== p0Alerts.value.length)
const decidingId = ref<string | null>(null)
/** 拒绝原因选择行展开的 advice id（W2-2） */
const rejectingId = ref<string | null>(null)
/** 改量输入行展开的 advice id 与输入值（W2-2） */
const revisingId = ref<string | null>(null)
const reviseQty = ref<number>(0)
const revising = ref<string | null>(null)
const advices = ref<LocalAdvice[]>([])
const strategies = ref<LibraryStrategy[]>([])
/** 策略库两个来源各自条数（本机可回测 / 共享只读），卡片头部直接标出来 */
const localStrategyCount = ref(0)
const sharedStrategyCount = ref(0)
const stats = ref<LocalAdviceStats | null>(null)
const trust = ref<LocalTrust | null>(null)
/** 头部 chips：行情/执行通道/信任（demo 首屏右上角三枚状态点） */
const engine = useEngineStatus()
/** 冷启动 30s 宽限期：这段时间连不上是「启动中」，不弹「引擎未连接」错误横幅 */
const engineWarming = engine.warming
/** 在线模式下本机引擎按需启动：没响应是「还没被叫起来」，首屏不渲染成故障。
 *  若本机请求真的失败（engineError 有值）就不算 idle，红色横幅照常出现，别把失败藏起来。 */
const engineIdle = computed(
  () => userStore.isOnline && !engine.health.value && !engineWarming.value && !engineError.value,
)
// B5：行情/引擎状态跟随全局单例刷新，不再每页独立轮询 /api/health
watch(
  () => engine.lastUpdatedAt.value,
  () => {
    const h = engine.health.value
    engineOnline.value = h !== null
    marketOnline.value = Boolean(h?.market?.online)
    if (h?.market?.base_url) marketBase.value = String(h.market.base_url).replace(/^http:\/\//, '')
    traderSessions.value = Array.isArray(h?.trader?.sessions) ? h.trader.sessions.length : 0
  }
)
const engineOnline = ref(false)
const marketOnline = ref(false)
const marketBase = ref('')
const traderSessions = ref(0)

/** 实盘/模拟是全局偏好：工作台的 hero、持仓、策略卡必须跟着换口径 */
const tradingMode = useTradingModeStore()
const isLive = computed(() => tradingMode.isLive)
const liveAccount = ref<LocalChannelAccount | null>(null)
const liveError = ref('')
const liveLoading = ref(false)
/** 风险概览的 source 必须与当前模式一致；不一致就当不可用，不拿另一边的数字补位 */
const liveRiskReady = ref(false)

/** 实盘通道摘要：只从全局引擎单例读，不在工作台另起轮询 */
const liveChannelSummary = computed(() => {
  const rows = (engine.channels.value as LocalTradeChannel[] | null) ?? []
  const supported = rows.filter((c) => c.spec?.desktop_supported !== false)
  if (!supported.length) return { ready: false, text: '未探测到通道' }
  const ready = supported.filter((c) => c.pregate?.live_allowed || c.pregate?.status === 'ready')
  return ready.length
    ? { ready: true, text: `就绪 ${ready.length}/${supported.length}` }
    : { ready: false, text: '暂无就绪通道' }
})
const liveChannelReady = computed(() => liveChannelSummary.value.ready)
const liveChannelText = computed(() => liveChannelSummary.value.text)
const liveSnapshotTime = computed(() => {
  const raw = liveAccount.value?.account.observedAtUtc
  if (!raw) return '—'
  const d = new Date(raw)
  return Number.isNaN(d.getTime())
    ? String(raw)
    : d.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit' })
})
function liveField(key: 'totalAsset' | 'availableAmount' | 'marketValue' | 'dayProfit' | 'totalProfit'): number | null {
  const v = liveAccount.value?.account[key]
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

/** 模拟盘账户摘要：hero 权益、持仓卡共用同一份，不重复请求 */
const paperSummary = ref<LocalPaperSummary | null>(null)
/** 运行中的策略（/api/runs） */
const runs = ref<LocalRun[]>([])
const runsError = ref('')
/** 最近回测：每个本机策略取最近一条成功记录，跨策略按时间倒序 */
const backtests = ref<Array<{ strategyName: string; record: LocalBacktestRecord; result: LocalBacktestResult }>>([])
const backtestError = ref('')

const runningRuns = computed(() =>
  runs.value.filter((r) => {
    if (!(r.status === 'running' || r.phase === 'waiting_open')) return false
    // 实盘只看 live run，模拟只看 sim；否则切到实盘还显示模拟策略在跑
    return isLive.value ? r.mode === 'live' : r.mode !== 'live'
  })
)

const paperPositions = computed(() =>
  Object.entries(paperSummary.value?.positions ?? {}).map(([symbol, p]) => ({
    symbol,
    qty: Number(p.qty ?? 0),
    avgCost: Number.isFinite(Number(p.avg_cost)) ? Number(p.avg_cost) : null,
  }))
)
const paperPositionCount = computed(() => paperPositions.value.length)

function strAt(row: Record<string, unknown>, ...keys: string[]): string {
  for (const k of keys) {
    const v = row[k]
    if (v !== null && v !== undefined && String(v).trim() !== '') return String(v)
  }
  return ''
}
function numAt(row: Record<string, unknown>, ...keys: string[]): number | null {
  for (const k of keys) {
    const n = Number(row[k])
    if (Number.isFinite(n)) return n
  }
  return null
}

/** 券商持仓字段各渠道命名不一，按多键名兼容；缺数量就跳过这一行 */
const livePositions = computed(() =>
  (liveAccount.value?.account.positions ?? [])
    .map((raw) => {
      const row = raw as Record<string, unknown>
      const symbol = strAt(row, 'symbol', 'code', 'stockCode', 'secCode')
      const qty = numAt(row, 'qty', 'quantity', 'volume', 'holdQty', 'position') ?? 0
      return {
        symbol: symbol || '—',
        qty,
        avgCost: numAt(row, 'avgCost', 'avg_cost', 'costPrice', 'cost', 'openPrice'),
      }
    })
    .filter((p) => p.qty > 0 || p.symbol !== '—')
)
const livePositionCount = computed(
  () => liveAccount.value?.account.positionRowCount ?? livePositions.value.length
)

const displayPositions = computed(() => (isLive.value ? livePositions.value : paperPositions.value))
const displayPositionCount = computed(() => (isLive.value ? livePositionCount.value : paperPositionCount.value))

const liveTotalAsset = computed<number | null>(() => {
  const n = liveAccount.value?.account.totalAsset
  return typeof n === 'number' && Number.isFinite(n) ? n : null
})

/** 模拟按成本价口径（现金 + 持仓成本），实盘按券商 totalAsset；都没有就显示「—」，不补 0 */
const heroEquity = computed<number | null>(() => {
  if (isLive.value) return liveTotalAsset.value
  const s = paperSummary.value
  if (!s) return null
  const cash = Number(s.cash)
  if (!Number.isFinite(cash)) return null
  const holdingCost = paperPositions.value.reduce((sum, p) => sum + p.qty * (p.avgCost ?? 0), 0)
  return cash + holdingCost
})
const heroEquityText = computed(() => (heroEquity.value === null ? '—' : fmtMoney(heroEquity.value)))
const heroSub = computed(() => {
  if (isLive.value) {
    if (liveLoading.value) return '券商账户读取中…'
    if (liveError.value) return liveError.value
    const a = liveAccount.value?.account
    if (!a) return '未读到券商账户'
    const avail = typeof a.availableAmount === 'number' ? fmtMoney(a.availableAmount) : '—'
    const market = typeof a.marketValue === 'number' ? fmtMoney(a.marketValue) : '—'
    const day = typeof a.dayProfit === 'number' ? fmtMoney(a.dayProfit) : '—'
    return `可用 ${avail} · 持仓市值 ${market} · 当日盈亏 ${day}`
  }
  const s = paperSummary.value
  if (!s) return '模拟账户读取中…'
  return `初始资金 ${fmtMoney(Number(s.initial_cash))} · 持仓 ${paperPositionCount.value} 只 · 交易日 ${s.trading_days ?? 0}`
})
const maxWeightText = computed(() => {
  const fromView = riskView.value?.metrics?.find((m) => m.label.includes('集中度'))
  if (fromView) return fromView.value
  return risk.value.maxWeightPct === null ? '—' : `${risk.value.maxWeightPct.toFixed(1)}%`
})

const recentBacktests = computed(() => backtests.value.slice(0, 5))
const latestBacktest = computed(() => backtests.value[0] ?? null)

/** 从工作台点回测行进「回测」页，带着策略 id 预选 */
function goBacktest(strategyId?: string) {
  if (!strategyId) return
  void router.push({ path: '/agent/backtest', query: { strategyId } })
}
const latestResult = computed(() => latestBacktest.value?.result ?? null)

/** 净值曲线：取最近一次成功回测的 equity_curve，抽稀到 60 点后压进 620×132 视图 */
const curveSeries = computed(() => {
  const raw = (latestResult.value as Record<string, unknown> | null)?.['equity_curve']
  if (!Array.isArray(raw)) return [] as Array<{ date: string; value: number }>
  const rows = raw
    .map((r) => ({ date: String((r as { date?: unknown }).date ?? ''), value: Number((r as { value?: unknown }).value) }))
    .filter((r) => Number.isFinite(r.value))
  if (rows.length < 2) return []
  const step = Math.max(1, Math.ceil(rows.length / 60))
  return rows.filter((_, i) => i % step === 0 || i === rows.length - 1)
})

/** 绘图区：顶部留 8、底部留 10，给网格线和端点留出余量 */
const CURVE_TOP = 8
const CURVE_BOTTOM = 122
const CURVE_MAX_Y = 132
const curveBounds = computed<{ min: number; max: number; span: number }>(() => {
  const rows = curveSeries.value
  if (rows.length < 2) return { min: 0, max: 0, span: 1 }
  const min = Math.min(...rows.map((r) => r.value))
  const max = Math.max(...rows.map((r) => r.value))
  return { min, max, span: max - min || Math.abs(max) * 0.01 || 1 }
})
const curvePoints = computed(() => {
  const rows = curveSeries.value
  if (rows.length < 2) return [] as Array<{ x: number; y: number; date: string; value: number }>
  const { min, span } = curveBounds.value
  return rows.map((r, i) => ({
    x: 1 + (i / (rows.length - 1)) * 618,
    y: CURVE_BOTTOM - ((r.value - min) / span) * (CURVE_BOTTOM - CURVE_TOP),
    date: r.date,
    value: r.value,
  }))
})
const curvePolyline = computed(() => curvePoints.value.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' '))
/** 面积填充：沿曲线走一遍，再贴底折回起点，给曲线一点体积感 */
const curveAreaPoints = computed(() => {
  const pts = curvePoints.value
  if (!pts.length) return ''
  const line = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')
  return `${line} ${pts[pts.length - 1].x.toFixed(1)},${CURVE_MAX_Y} ${pts[0].x.toFixed(1)},${CURVE_MAX_Y}`
})
/** 四条水平网格线：min / 1/3 / 2/3 / max */
const curveGrid = computed(() => {
  const { min, span } = curveBounds.value
  return [0, 0.33, 0.66, 1].map((t) => {
    const value = min + span * t
    return { y: CURVE_BOTTOM - t * (CURVE_BOTTOM - CURVE_TOP), value }
  })
})
const curveFirstValue = computed(() => curveSeries.value[0]?.value ?? null)
const curveLastValue = computed(() => curveSeries.value[curveSeries.value.length - 1]?.value ?? null)
const curveRangeLabel = computed(() => {
  const rows = curveSeries.value
  if (!rows.length) return '—'
  return `${rows[0].date} → ${rows[rows.length - 1].date}`
})
/** 区间收益：优先用回测给的 return_pct（全量曲线口径），没有才用抽稀后的首末值现算 */
const curveChangePct = computed<number | null>(() => {
  const pct = latestResult.value?.return_pct
  if (typeof pct === 'number' && Number.isFinite(pct)) return pct
  const first = curveFirstValue.value
  const last = curveLastValue.value
  if (first === null || last === null || first === 0) return null
  return (last / first - 1) * 100
})
/** 曲线内最大回撤（只看抽稀后的点，用作图上辅助值；正式数字仍用回测给的 max_drawdown_pct） */
const curveDrawdownPct = computed<number | null>(() => {
  const dd = latestResult.value?.max_drawdown_pct
  if (typeof dd === 'number' && Number.isFinite(dd)) return Math.abs(dd)
  const rows = curveSeries.value
  if (rows.length < 2) return null
  let peak = rows[0].value
  let worst = 0
  for (const r of rows) {
    peak = Math.max(peak, r.value)
    if (peak > 0) worst = Math.min(worst, (r.value / peak - 1) * 100)
  }
  return Math.abs(worst)
})
/** 悬停：鼠标位置换算成最近的点，图上画十字线 + 浮层显示该点日期与权益 */
const curveHover = ref<{ x: number; y: number; left: number; date: string; value: number } | null>(null)
function onCurveMove(e: MouseEvent) {
  const pts = curvePoints.value
  if (pts.length < 2) return
  const rect = (e.currentTarget as HTMLElement).getBoundingClientRect()
  const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width))
  const idx = Math.round(ratio * (pts.length - 1))
  const p = pts[idx]
  curveHover.value = { x: p.x, y: p.y, left: ratio * 100, date: p.date, value: p.value }
}

function fmtMoney(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return '—'
  return `¥ ${Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}
function fmtPct(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return '—'
  const n = Number(v)
  return `${n > 0 ? '+' : ''}${n.toFixed(2)}%`
}
function fmtRatio(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return '—'
  return Number(v).toFixed(2)
}
/** 纵轴刻度用紧凑写法：几十万写成「12.5万」，避免坐标轴被一长串数字撑爆 */
function fmtCompact(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return '—'
  const n = Number(v)
  const abs = Math.abs(n)
  if (abs >= 1e8) return `${(n / 1e8).toFixed(2)}亿`
  if (abs >= 1e4) return `${(n / 1e4).toFixed(1)}万`
  return n.toFixed(0)
}
/** 回测/运行的相对时间：今天/昨天说人话，更早给日期 */
function relTime(iso: string): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10)
  const now = new Date()
  const startOfDay = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
  const days = Math.round((startOfDay(now) - startOfDay(d)) / 86_400_000)
  if (days <= 0) return `今天 ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  if (days === 1) return '昨天'
  if (days < 7) return `${days} 天前`
  return shortDate(iso)
}
/** 涨跌语义色：正数走 finance-up，负数走 finance-down（跟表格与曲线同一套口径） */
function signClass(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return 'muted'
  return Number(v) > 0 ? 'up' : Number(v) < 0 ? 'down' : 'muted'
}
/** 单条回测的胜率：trades.win_rate 可能是 0~1 也可能是百分比，统一成 0~100 */
function winRatePct(v: number | null | undefined): number | null {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return null
  const n = Number(v)
  return n > 0 && n <= 1 ? n * 100 : n
}
function shortDate(iso: string): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
function marketSourceText(src: string | null | undefined): string {
  if (!src) return ''
  if (src === 'offline_sample') return '离线样例'
  if (src === 'local_store') return '本地缓存日线'
  if (src === 'local_store_fallback') return '本地缓存（网关不可用）'
  if (src === 'trader_fallback') return '受控端兜底'
  return src
}
function runPhaseText(r: LocalRun): string {
  if (r.phase === 'waiting_open') return '等开盘'
  if (r.status === 'running') return '运行中'
  if (r.status === 'error') return '异常'
  return '已停止'
}

/** 实盘账户（只读快照）：通道跟着正在跑的实盘 run 走，不再写死 FQGate；模拟下不发这次调用 */
const liveChannel = computed(() => resolveLiveChannel(runs.value))
const liveChannelLabel = computed(() => channelLabelText(liveChannel.value))

async function loadLiveAccount(generation = loadGeneration) {
  if (!isLive.value) {
    liveAccount.value = null
    liveError.value = ''
    return
  }
  liveLoading.value = true
  liveError.value = ''
  try {
    const res = await getLocalChannelAccount(liveChannel.value)
    if (generation !== loadGeneration) return
    if (!res.ok) throw new Error(res.message || `${liveChannelLabel.value}账户不可用`)
    liveAccount.value = res
  } catch (e) {
    if (generation !== loadGeneration) return
    liveAccount.value = null
    liveError.value = `实盘账户读取失败（${liveChannelLabel.value}）：${errorText(e)}`
  } finally {
    // 过期请求不得清掉新请求的 loading 态
    if (generation === loadGeneration) liveLoading.value = false
  }
}

/** 运行记录两种模式共用，展示时按 mode 过滤（实盘只看 live，模拟只看 sim） */
async function loadRuns(generation = loadGeneration) {
  const [runsRes] = await Promise.allSettled([listLocalRuns()])
  if (generation !== loadGeneration) return
  if (runsRes.status === 'fulfilled') {
    runs.value = runsRes.value.items ?? []
    runsError.value = ''
  } else {
    runs.value = []
    runsError.value = errorText(runsRes.reason)
  }
}

/** 历史回测只属于模拟视图：实盘态不请求、不展示，避免被读成实盘收益 */
async function loadBacktests(generation = loadGeneration) {
  const locals = strategies.value.filter((s) => s.origin === 'local' && s.local?.id).slice(0, 8)
  backtests.value = []
  backtestError.value = ''
  if (!locals.length) return
  const settled = await Promise.allSettled(locals.map((s) => listLocalStrategyBacktests(s.local!.id)))
  if (generation !== loadGeneration) return
  const rows: Array<{ strategyName: string; record: LocalBacktestRecord; result: LocalBacktestResult }> = []
  settled.forEach((res, i) => {
    if (res.status !== 'fulfilled') return
    const hit = (res.value.items ?? []).find((it) => {
      const r = it.result as LocalBacktestResult | undefined
      return r && !r.error && (r.status ?? 'ok') === 'ok'
    })
    if (hit) rows.push({ strategyName: locals[i].name, record: hit, result: hit.result })
  })
  rows.sort((a, b) => (b.record.created_at || '').localeCompare(a.record.created_at || ''))
  backtests.value = rows
  if (!rows.length && settled.some((s) => s.status === 'rejected')) {
    backtestError.value = '回测历史读取失败（引擎可能未启动）'
  }
}

const dateLine = computed(() => {
  const now = new Date()
  const week = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][now.getDay()]
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${week} · ${pad(now.getHours())}:${pad(now.getMinutes())}`
})
/**
 * 引擎错误的说明要多一句"上游"——用户把 FQGate 和 guling-trader 都启动了却还看到
 * "未连接"，是因为这两个都是 quant-desk 的上游，中间这层没起来就读不到任何数据。
 */
const engineHelp = computed(
  () => `${engineError.value} —— FQGate 与 guling-trader 是本机引擎的上游：只启动它们、不启动 quant-desk，前端读不到行情与账户。`
)
const risk = ref<PositionRisk>({ source: 'none', count: 0, maxWeightPct: null, note: '尚未读取持仓' })
const riskView = ref<RiskOverviewView | null>(null)
const riskFallbackReason = ref('')
/** 实盘风险只在服务端明确返回 live 快照时才出数；否则显示原因，不退回模拟口径 */
const liveRiskView = computed(() => (liveRiskReady.value ? riskView.value : null))
const liveRiskEmpty = computed(
  () => riskFallbackReason.value || '券商未返回实盘持仓，风险指标不可用（不显示模拟盘数据）'
)
/** 确认卡上下文：账户（模拟盘台账）+ 风控闸门配置 */
const confirmAccount = ref<ConfirmCardAccount | null>(null)
const confirmLimits = ref<ConfirmCardLimits | null>(null)
/** 模拟盘台账里每个标的的持仓（确认卡按标的取） */
const paperSymbols = ref<Record<string, { qty: number; avg_cost: number | null }>>({})

const engineError = ref('')
const todoError = ref('')
const strategyError = ref('')
const statsError = ref('')

const strategyPrompt = '我有一个交易想法，帮我写成可回测的策略，并说明它在赌什么。'

const quickPrompts = [
  { label: '写一个策略', prompt: '帮我写一个均线突破策略：5 日上穿 20 日买入，跌破 5 日卖出，单笔仓位 20%，回测最近一年。' },
  { label: '检查我的持仓风险', prompt: '检查我当前持仓的风险敞口、集中度和最大回撤，指出最需要处理的三个点。' },
  { label: '解释今日信号', prompt: '解释今天策略产生的信号为什么触发，并说明这些信号对应的下单逻辑。' },
  { label: '优化回测参数', prompt: '基于最近一次回测结果，给出两组可验证的参数优化方案，并说明预期影响。' },
]

const confirmCache = new Map<string, ConfirmCardView>()
/** 五要素卡：缺字段就降级成「信息不足，无法确认」，不渲染半张卡 */
function cardView(advice: LocalAdvice): ConfirmCardView {
  const hit = confirmCache.get(advice.id)
  if (hit) return hit
  const created = confirmCardView(advice, {
    account: accountFor(advice.symbol),
    trust: trust.value,
    limits: confirmLimits.value,
  })
  confirmCache.set(advice.id, created)
  return created
}

function numOrNull(value: unknown): number | null {
  const n = typeof value === 'string' ? Number(value) : value
  return typeof n === 'number' && Number.isFinite(n) ? n : null
}

/** 确认按钮为什么不可点：缺字段 / 风控会拒，都写清楚 */
function confirmDisabledTip(advice: LocalAdvice): string {
  const card = cardView(advice)
  if (!card.ready) return card.note
  if (card.blockers.length) return `风控会拒绝：${card.blockers.join('；')}`
  return '确认后进入执行队列；执行通道离线时只进审计，不会真正提交'
}

/** 确认卡需要的账户与风控口径：读不到就当缺，不用 0 或默认值补 */
async function loadConfirmContext(generation = loadGeneration) {
  const [healthRes, paperRes] = await Promise.allSettled([
    getLocalHealth(),
    getLocalPaperSummaryTyped(),
  ])
  if (generation !== loadGeneration) return

  if (healthRes.status === 'fulfilled') {
    const risk = (healthRes.value.risk ?? {}) as Record<string, unknown>
    const symbols = Array.isArray(risk.allowed_symbols) ? risk.allowed_symbols.map(String) : []
    confirmLimits.value = {
      max_order_value: numOrNull(risk.max_order_value),
      max_qty: numOrNull(risk.max_qty),
      daily_cap: numOrNull(risk.daily_cap),
      daily_used: numOrNull(risk.used_value),
      allowed_symbols: symbols,
      dry_run: Boolean(risk.dry_run),
      trader_online: Boolean(healthRes.value.trader?.online),
    }
  } else {
    confirmLimits.value = null
  }

  if (paperRes.status === 'fulfilled') {
    const paper = paperRes.value
    paperSummary.value = paper
    const cash = numOrNull(paper.cash)
    const holdings = Object.entries(paper.positions ?? {})
    const holdingValue = holdings.reduce((sum, [, p]) => {
      const qty = numOrNull(p.qty) ?? 0
      const cost = numOrNull(p.avg_cost) ?? 0
      return sum + qty * cost
    }, 0)
    confirmAccount.value = {
      source: 'paper',
      cash,
      total_value: cash === null ? null : cash + holdingValue,
      // holding_qty/avg_cost 是"整户"信息，按标的查放在下面的 accountFor()
      holding_qty: 0,
      holding_avg_cost: null,
    }
    paperSymbols.value = Object.fromEntries(
      holdings.map(([symbol, p]) => [symbol, {
        qty: numOrNull(p.qty) ?? 0,
        avg_cost: numOrNull(p.avg_cost),
      }])
    )
  } else {
    confirmAccount.value = null
    paperSymbols.value = {}
  }
  confirmCache.clear()
}

function accountFor(symbol: string): ConfirmCardAccount | null {
  const base = confirmAccount.value
  if (!base) return null
  const holding = paperSymbols.value[symbol]
  return {
    ...base,
    holding_qty: holding?.qty ?? 0,
    holding_avg_cost: holding?.avg_cost ?? null,
  }
}

function errorText(reason: unknown): string {
  return reason instanceof Error ? reason.message : String(reason ?? '未知错误')
}

/**
 * 持仓风险：三项出自服务端同一份持仓快照，但 source 必须与当前模式一致。
 * 后端在交易端离线时会回退到 paper；实盘视图下这种回退只能算「不可用」，
 * 不能拿模拟数字冒充券商快照。接口整体挂掉时退回前端估算，同样只读当前模式。
 */
async function loadRisk(generation = loadGeneration) {
  riskView.value = null
  liveRiskReady.value = false
  riskFallbackReason.value = ''

  try {
    const raw = await getLocalRiskOverview()
    if (generation !== loadGeneration) return
    const source = String(raw?.source ?? 'none')
    const expected = isLive.value ? 'live' : 'paper'
    if (source !== expected) {
      riskFallbackReason.value = isLive.value
        ? `券商快照不可用（${source === 'none' ? raw?.live_error || '券商未返回持仓' : '服务端返回模拟盘口径'}），实盘风险指标不可用`
        : `当前只展示模拟盘，但服务端返回 ${source} 口径，模拟风险指标不可用`
      return
    }
    riskView.value = riskOverviewView(raw)
    liveRiskReady.value = isLive.value
    return
  } catch (e) {
    if (generation !== loadGeneration) return
    riskFallbackReason.value = `指标接口不可用（${errorText(e)}），以下为前端估算`
  }

  if (isLive.value) {
    let liveRaw: { ok?: boolean; data?: unknown } | null = null
    let liveErrorText = ''
    try {
      liveRaw = await getLocalTraderPosition()
    } catch (e) {
      liveErrorText = errorText(e)
    }
    if (generation !== loadGeneration) return
    risk.value = positionRisk(liveRaw, null, liveErrorText)
    if (risk.value.source !== 'live') {
      risk.value = { source: 'none', count: 0, maxWeightPct: null, note: liveErrorText || '券商未返回实盘持仓' }
    }
  } else {
    let paper = null
    try {
      paper = await getLocalPaperSummaryTyped()
    } catch {
      // 模拟盘读不到就明确显示不可用，不去读券商持仓补位
    }
    if (generation !== loadGeneration) return
    risk.value = positionRisk(null, paper)
  }
  risk.value.note = `${riskFallbackReason.value}；${risk.value.note}`
}

/** 拒绝记录筛选（W2-2）：三个用户原因 + 系统原因（改量作废） */
const rejectChips: Array<{ label: string; value: string }> = [
  { label: '全部', value: '' },
  { label: '太贵', value: 'too_expensive' },
  { label: '不同意逻辑', value: 'disagree_logic' },
  { label: '已自己买', value: 'already_bought' },
  { label: '改量作废', value: 'qty_adjusted' },
]
const rejectFilter = ref('')
const rejected = ref<LocalAdvice[]>([])
const rejectError = ref('')

function shortTime(iso?: string | null): string {
  if (!iso) return '—'
  const m = iso.match(/T?(\d{2}:\d{2})/)
  return m ? m[1] : iso
}

async function loadRejected(generation = loadGeneration) {
  rejectError.value = ''
  try {
    const res = await listLocalAdvice({
      status: 'rejected',
      ...(rejectFilter.value ? { reject_reason: rejectFilter.value } : {}),
    })
    if (generation !== loadGeneration) return
    rejected.value = res.items.slice(0, 8)
  } catch (e) {
    if (generation !== loadGeneration) return
    rejected.value = []
    rejectError.value = `拒绝记录读取失败：${errorText(e)}`
  }
}

function setRejectFilter(value: string) {
  rejectFilter.value = value
  void loadRejected()
}

/** 切到实盘时清掉模拟态残留，避免切换瞬间闪出另一边的数字或按钮 */
function clearSimData() {
  advices.value = []
  strategies.value = []
  localStrategyCount.value = 0
  sharedStrategyCount.value = 0
  stats.value = null
  trust.value = null
  backtests.value = []
  backtestError.value = ''
  rejected.value = []
  rejectError.value = ''
  receipt.value = null
  rejectingId.value = null
  revisingId.value = null
  paperSummary.value = null
  paperSymbols.value = {}
  confirmAccount.value = null
  confirmLimits.value = null
}

/** 模拟态数据：只有 !isLive 时才调用，实盘态一条都不请求 */
async function loadSimData(generation = loadGeneration) {
  const [todo, strat, stat, trustRes] = await Promise.allSettled([
    listLocalAdvice({ status: 'proposed' }),
    listLibraryStrategies(),
    getLocalAdviceStats('week'),
    getLocalTrust(),
    loadConfirmContext(generation),
    loadRejected(generation),
  ])
  if (generation !== loadGeneration) return

  if (todo.status === 'fulfilled') {
    advices.value = todo.value.items
  } else {
    advices.value = []
    todoError.value = errorText(todo.reason)
    engineError.value = todoError.value
  }

  if (strat.status === 'fulfilled') {
    // 聚合两库：本机 quant-desk（可回测）+ 企业 kk-quant 共享库（只读）
    strategies.value = strat.value.items
    localStrategyCount.value = strat.value.localCount
    sharedStrategyCount.value = strat.value.sharedCount
    if (strat.value.errors.length) {
      // 只有某一个库失败时不算整体失败：把原因挂在旁边，另一个库照常显示
      strategyError.value = strat.value.errors.join('；')
    }
  } else {
    strategies.value = []
    localStrategyCount.value = 0
    sharedStrategyCount.value = 0
    strategyError.value = errorText(strat.reason)
    engineError.value = engineError.value || strategyError.value
  }

  if (stat.status === 'fulfilled') {
    stats.value = stat.value
  } else {
    stats.value = null
    statsError.value = errorText(stat.reason)
    engineError.value = engineError.value || statsError.value
  }

  trust.value = trustRes.status === 'fulfilled' ? trustRes.value : null
  void loadBacktests(generation)
}

/**
 * 加载代次：每次 load() 自增。切模式会重新 load，旧代次的异步结果必须丢弃，
 * 否则慢响应会在切换后写回另一边的 ref（例如模拟建议串进实盘视图）。
 */
let loadGeneration = 0

async function load() {
  const generation = ++loadGeneration
  const fresh = () => generation === loadGeneration
  loading.value = true
  engineError.value = ''
  todoError.value = ''
  strategyError.value = ''
  statsError.value = ''
  confirmCache.clear()

  // 引擎状态 / 风险口径 / 运行记录是两种模式共用的基础设施，按当前模式取各自口径
  const [healthRes] = await Promise.allSettled([
    getLocalHealth(),
    loadRisk(generation),
    loadRuns(generation),
  ])
  if (!fresh()) return
  if (healthRes.status === 'fulfilled') {
    const h = healthRes.value
    // 引擎活着才谈得上"行情/执行通道"；引擎没起来时上游 FQGate/guling 启动了也读不到，
    // chips 必须说"引擎未连接"，否则用户会以为是自己那两个软件没被识别
    engineOnline.value = true
    marketOnline.value = Boolean(h.market?.online)
    marketBase.value = String(h.market?.base_url ?? '').replace(/^http:\/\//, '')
    traderSessions.value = Array.isArray(h.trader?.sessions) ? h.trader.sessions.length : 0
    // B5：行情预热的自动补查改由全局单例的 10s 刷新接管，本页不再单独起定时器
  } else {
    engineOnline.value = false
    marketOnline.value = false
    marketBase.value = ''
    traderSessions.value = 0
  }

  if (isLive.value) {
    clearSimData()
    await loadLiveAccount(generation)
  } else {
    liveAccount.value = null
    liveError.value = ''
    liveLoading.value = false
    await loadSimData(generation)
  }
  if (fresh()) loading.value = false
}

async function decide(
  advice: LocalAdvice,
  decision: 'accept' | 'reject',
  rejectReason?: 'too_expensive' | 'disagree_logic' | 'already_bought'
) {
  // accept 不能直连接口：必须先过 PIN + 一次性 nonce（W2-3）
  if (decision === 'accept') {
    await openConfirm(advice, 'accept')
    return
  }
  decidingId.value = advice.id
  try {
    await decideLocalAdvice(advice.id, decision, rejectReason)
    ElMessage.success('已拒绝，原因已记录')
    rejectingId.value = null
    await load()
  } catch (e) {
    ElMessage.error(errorText(e))
  } finally {
    decidingId.value = null
  }
}

/** 确认弹层状态：setup=首次设 PIN，verify=输 PIN */
const pinDialog = ref({
  visible: false,
  mode: 'verify' as 'setup' | 'verify',
  actionText: '',
  busy: false,
  error: '',
})
const pendingConfirm = ref<{ advice: LocalAdvice; kind: 'accept' | 'revise'; qty: number } | null>(null)

/** 回执卡：确认后拉一次；"查询委托"再拉一次（状态不明时这是唯一允许的动作） */
const receipt = ref<LocalReceipt | null>(null)
const receiptBusy = ref(false)

async function loadReceipt(adviceId: string) {
  receiptBusy.value = true
  try {
    receipt.value = await getLocalAdviceReceipt(adviceId)
  } catch (e) {
    receipt.value = null
    ElMessage.error(errorText(e))
  } finally {
    receiptBusy.value = false
  }
}

function refreshReceipt() {
  const id = receipt.value?.advice_id
  if (id) void loadReceipt(id)
}

async function openConfirm(advice: LocalAdvice, kind: 'accept' | 'revise', qty = 0) {
  let pinSet = false
  try {
    const state = await getLocalConfirmState()
    pinSet = Boolean(state?.pin_set)
  } catch {
    // 状态读不到不阻塞：直接走 verify，服务端会明确回 pin_not_set，届时再引导设置
    pinSet = true
  }
  pendingConfirm.value = { advice, kind, qty }
  pinDialog.value = {
    visible: true,
    mode: pinSet ? 'verify' : 'setup',
    actionText:
      kind === 'accept'
        ? `${advice.side === 'sell' ? '卖出' : '买入'} ${advice.symbol} · ${advice.qty} 股`
        : `改量为 ${qty} 股（原建议作废）`,
    busy: false,
    error: '',
  }
}

async function onConfirmSubmit(payload: { nonce: string; pin: string }) {
  const pending = pendingConfirm.value
  if (!pending) return
  pinDialog.value.busy = true
  pinDialog.value.error = ''
  decidingId.value = pending.advice.id
  try {
    if (pending.kind === 'accept') {
      const accepted = await decideLocalAdvice(pending.advice.id, 'accept', undefined, payload)
      ElMessage.success('PIN 校验通过，已接受，进入执行队列')
      // 回执是"确认之后发生了什么"的唯一入口；拿不到就明说拿不到
      if (accepted?.id) await loadReceipt(accepted.id)
    } else {
      await reviseLocalAdvice(
        pending.advice.id,
        pending.qty,
        pending.advice.stop_loss ?? undefined,
        payload
      )
      ElMessage.success(`已改量为 ${pending.qty} 股：原建议作废，新建议待确认`)
      revisingId.value = null
    }
    pinDialog.value.visible = false
    pendingConfirm.value = null
    await load()
  } catch (e) {
    // nonce 已在服务端消费：失败后不能拿同一个凭据重试，关掉弹层让用户重来
    pinDialog.value.visible = false
    const code = e instanceof LocalApiError ? e.code : ''
    const tip =
      code === 'pin_wrong' || code === 'pin_locked'
        ? `${errorText(e)}（凭据已作废，请重新点确认）`
        : `${errorText(e)}`
    ElMessage.error(tip)
  } finally {
    pinDialog.value.busy = false
    decidingId.value = null
  }
}

function startReject(advice: LocalAdvice) {
  rejectingId.value = rejectingId.value === advice.id ? null : advice.id
  revisingId.value = null
}

function startRevise(advice: LocalAdvice) {
  revisingId.value = revisingId.value === advice.id ? null : advice.id
  rejectingId.value = null
  reviseQty.value = advice.qty
}

async function submitRevise(advice: LocalAdvice) {
  const qty = Number(reviseQty.value)
  if (!Number.isFinite(qty) || qty <= 0) {
    ElMessage.error('数量必须是正整数')
    return
  }
  // 改量同样要过 PIN + nonce：它等价于"按这个数量去下单"
  await openConfirm(advice, 'revise', qty)
}

function go(path: string) {
  router.push(path).catch(() => {})
}

function focusAgent(prompt: string) {
  // 单机模式也能用智能体：面板跑的是"用户自配模型 + 本机四个工具"（没配模型时面板会自己给配置引导）
  chatStore.setDocked(true)
  chatStore.injectPrompt(prompt)
}

onMounted(() => {
  // 在线模式展示服务端账号数据（OnlineWorkbench），不再拉本机账本
  if (!userStore.isOnline) {
    void load().then(() => {
      void openDeepLinkedAdvice()
      // 看板「查看全部 N 条」带 ?pending=1 进来：加载完直接落到清单，不用自己滚到底
      if (route.query.pending) jumpToDecisions()
    })
    void ensureCaps().then(warnMissingCapsOnce)
  }
})

/**
 * 深链确认：策略助手/看板点「同意」后带 `?advice=<id>` 落到工作台。
 *
 * 为什么必须落到工作台：accept 需要「一次性 nonce + 确认 PIN」，这套二次确认
 * 只在本页有（openConfirm → setup/verify → 回执卡）。早前「同意」跳到模拟盘页，
 * 那里没有任何确认入口，点完等于石沉大海（2026-12-01 真机复现）。
 */
async function openDeepLinkedAdvice() {
  const adviceId = String(route.query.advice || '')
  if (!adviceId) return
  try {
    const res = await listLocalAdvice({ status: 'proposed' })
    const target = (res.items ?? []).find((x) => x.id === adviceId)
    if (!target) {
      ElMessage.info('这条建议已经处理过，或已不在待处理列表里')
      return
    }
    await openConfirm(target, 'accept')
  } catch {
    // 读不到就停在普通工作台，不因为深链参数阻塞页面
  }
}

/**
 * 首屏「待你处理 (N)」按钮 → 展开底部决策区并滚到清单。
 *
 * 2026-12-01 反馈：左侧导航徽标显示 5 条待确认，进工作台却看不到任何一条，
 * 只有页末一条「决策与风控 · 5 条待你处理」的折叠条，点「展开」还会被顶回页面顶部。
 * 改为默认展开 + 首屏给入口，两条路都能落到清单上。
 */
function jumpToDecisions() {
  const fold = decisionFold.value as HTMLDetailsElement | null
  if (fold) fold.open = true
  void nextTick(() => {
    const target = fold?.querySelector('section.wb-card')
    if (target) target.scrollIntoView({ block: 'start', behavior: 'smooth' })
  })
}

watch(() => userStore.isOnline, (online) => {
  if (!online) void load()
})

watch(isLive, (live) => {
  if (userStore.isOnline) return
  // 先同步清掉另一边的状态，切换瞬间不闪出别的账户数字
  if (live) clearSimData()
  else {
    liveAccount.value = null
    liveRiskReady.value = false
  }
  void load()
})

// 实盘通道变化（比如换了一条通道在跑）就重新取快照，避免继续显示上一条通道的余额
watch(liveChannel, () => {
  if (isLive.value) void loadLiveAccount()
})

onUnmounted(() => {
  engine.dispose()
})
</script>

<style scoped lang="scss">
.workbench {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

/* ===== demo 首屏：hero / 三卡 / 净值曲线 / 回测 ===== */
.wb-hero {
  display: flex;
  align-items: flex-end;
  flex-wrap: wrap;
  gap: 16px 24px;
  padding: 18px 20px 14px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background:
    radial-gradient(560px 230px at 98% 0%, var(--kk-bg-badge), transparent 68%),
    var(--kk-bg-card);
  box-shadow: var(--kk-shadow-card);
}

.wb-hero-main {
  flex: 1 1 260px;
  min-width: 240px;
}

.wb-hero-kicker {
  font-size: 11px;
  letter-spacing: 0.4px;
  color: var(--kk-text-muted);
}

/* 首屏身份标签：模式只在这里用色，涨跌仍走 finance 语义色 */
.wb-scope-tag {
  display: inline-block;
  padding: 1px 7px;
  border: 1px solid var(--kk-mode-accent-line);
  border-radius: var(--kk-radius-pill);
  background: var(--kk-mode-accent-soft);
  color: var(--kk-mode-accent);
  font-size: 11px;
  font-weight: 600;
  vertical-align: 1px;
}

.wb-live-scope {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 9px 14px;
  border: 1px solid var(--kk-mode-accent-line);
  border-left-width: 3px;
  border-radius: var(--kk-radius-md);
  background: var(--kk-mode-accent-soft);
  color: var(--kk-text-secondary);
  font-size: 11.5px;
}

.wb-live-scope-tag {
  flex: 0 0 auto;
  padding: 1px 8px;
  border-radius: var(--kk-radius-pill);
  background: var(--kk-mode-accent);
  color: var(--kk-text-invert);
  font-weight: 600;
}

.wb-live-buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.wb-hero-kpi {
  margin: 6px 0 4px;
  font-size: 36px;
  font-weight: 700;
  letter-spacing: -0.5px;
  line-height: 1.05;
  color: var(--kk-text-primary);
}

.wb-hero-sub {
  font-size: 11.5px;
  color: var(--kk-text-muted);
}

.wb-hero-side {
  display: flex;
  gap: 26px;
  align-items: flex-end;
}

.wb-mini {
  display: flex;
  flex-direction: column;
  gap: 4px;

  span {
    font-size: 10.5px;
    color: var(--kk-text-muted);
  }

  b {
    font-size: 17px;
    font-weight: 600;
    color: var(--kk-text-primary);
  }
}

.wb-hero-actions {
  display: flex;
  gap: 6px;
  justify-content: flex-end;
  width: 100%;
  margin-top: 2px;
}

.wb-demo-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 12px;
  align-items: stretch;
}

.wb-demo-grid2 {
  display: grid;
  grid-template-columns: minmax(320px, 1.8fr) minmax(220px, 1fr);
  gap: 12px;
  align-items: stretch;
}

@media (max-width: 980px) {
  .wb-demo-grid2 { grid-template-columns: 1fr; }
}

.wb-chart-card {
  min-height: 220px;
  display: flex;
  flex-direction: column;
}

.wb-chart-title {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.wb-chart-sub {
  font-size: 11px;
  color: var(--kk-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 头部右侧的区间收益徽标：跟表格同一套涨跌语义色 */
.wb-chart-badge {
  flex: 0 0 auto;
  padding: 2px 9px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-pill);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;

  &.up { color: var(--kk-finance-up); border-color: color-mix(in srgb, var(--kk-finance-up) 35%, transparent); }
  &.down { color: var(--kk-finance-down); border-color: color-mix(in srgb, var(--kk-finance-down) 35%, transparent); }
  &.muted { color: var(--kk-text-muted); }
}

/* 五格指标条：图上的数字先给结论，再看曲线 */
.wb-chart-kpis {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  margin: 10px 0 2px;
}

.wb-chart-kpi {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 6px 8px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-sm);
  background: var(--kk-bg-card-hover);

  em {
    font-style: normal;
    font-size: 10.5px;
    color: var(--kk-text-muted);
  }

  b {
    font-size: 13.5px;
    font-weight: 600;
    color: var(--kk-text-primary);
  }

  b.up { color: var(--kk-finance-up); }
  b.down { color: var(--kk-finance-down); }
  b.muted { color: var(--kk-text-muted); }
}

@media (max-width: 1180px) {
  .wb-chart-kpis { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}

/* 图区：左侧纵轴刻度 + 绘图区 + 纵轴刻度线，鼠标悬停给十字线与浮层 */
.wb-chart {
  display: flex;
  gap: 8px;
  margin-top: 8px;
  min-height: 140px;
}

.wb-chart-axis-y {
  display: flex;
  flex: 0 0 auto;
  flex-direction: column;
  justify-content: space-between;
  padding: 2px 0;
  font-size: 10.5px;
  color: var(--kk-text-muted);
  text-align: right;
  min-width: 42px;
}

.wb-chart-plot {
  position: relative;
  flex: 1 1 auto;
  min-width: 0;
}

.wb-curve {
  display: block;
  width: 100%;
  height: 132px;
}

.wb-curve-grid {
  stroke: var(--kk-border);
  stroke-width: 1;
  stroke-dasharray: 3 6;
  vector-effect: non-scaling-stroke;
}

.wb-curve-line {
  fill: none;
  stroke: var(--kk-brand);
  stroke-width: 1.9;
  stroke-linejoin: round;
  vector-effect: non-scaling-stroke;
  filter: drop-shadow(0 6px 10px rgba(216, 162, 74, 0.12));
}

.wb-curve-hline {
  stroke: var(--kk-text-muted);
  stroke-width: 1;
  stroke-dasharray: 4 4;
  opacity: 0.55;
  vector-effect: non-scaling-stroke;
}

.wb-curve-dot {
  fill: var(--kk-brand);
  stroke: var(--kk-bg-card);
  stroke-width: 1.6;
  vector-effect: non-scaling-stroke;
}

.wb-curve-tip {
  position: absolute;
  top: 2px;
  transform: translateX(-50%);
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 4px 8px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-sm);
  background: var(--kk-bg-card);
  box-shadow: var(--kk-shadow-card);
  pointer-events: none;
  white-space: nowrap;

  b { font-size: 12px; color: var(--kk-text-primary); }
  span { font-size: 10.5px; color: var(--kk-text-muted); }
}

.wb-chart-axis-x {
  display: flex;
  justify-content: space-between;
  margin: 2px 0 0 50px;
  font-size: 10.5px;
  color: var(--kk-text-muted);
}

.wb-chart-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: auto;
  padding-top: 8px;
  font-size: 11px;
  color: var(--kk-text-muted);
}

/* 回测概览：2×2 指标砖，数字优先，明细行在下面 */
.wb-metric-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin: 8px 0 10px;
}

/* 回测概览的指标砖：只在 .wb-metric-grid 内生效，
   避免影响 hero 区的账户指标（那里复用同名 .wb-metric） */
.wb-metric-grid .wb-metric {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 8px 10px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-sm);
  background: var(--kk-bg-card-hover);

  em {
    font-style: normal;
    font-size: 10.5px;
    color: var(--kk-text-muted);
  }

  b {
    font-size: 15px;
    font-weight: 600;
    color: var(--kk-text-primary);
  }

  b.up { color: var(--kk-finance-up); }
  b.down { color: var(--kk-finance-down); }
}

.wb-health {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px dashed var(--kk-border);
  font-size: 12px;
  color: var(--kk-text-tertiary);

  &:last-child { border-bottom: 0; }

  b {
    font-weight: 500;
    color: var(--kk-text-primary);
  }

  b.ok { color: var(--kk-finance-down); }
  b.muted { color: var(--kk-text-muted); }
  b.warn { color: var(--el-color-warning); }
  b.err { color: var(--el-color-danger); }
}

.wb-health--link {
  cursor: pointer;

  &:hover span {
    color: var(--kk-color-primary);
  }
}

.wb-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;

  th {
    padding: 6px 8px;
    text-align: left;
    font-size: 11px;
    font-weight: 500;
    color: var(--kk-text-muted);
    border-bottom: 1px solid var(--kk-border);
  }

  td {
    padding: 7px 8px;
    color: var(--kk-text-secondary);
    border-bottom: 1px dashed var(--kk-border);
  }

  tr:last-child td { border-bottom: 0; }
  .r { text-align: right; }
}

/* 最近回测表：整行可点，收益/回撤/胜率都带涨跌色 */
.wb-row-clickable {
  cursor: pointer;
  transition: background 0.14s ease;

  &:hover { background: var(--kk-bg-hover); }
  &:hover .wb-cell-go { color: var(--kk-mode-accent); }
}

.wb-cell-name {
  font-weight: 500;
  color: var(--kk-text-primary);
  max-width: 200px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.wb-cell-go {
  color: var(--kk-text-muted);
  font-size: 11px;
  white-space: nowrap;
}

.wb-table-bt {
  td.up { color: var(--kk-finance-up); }
  td.down { color: var(--kk-finance-down); }
}

.wb-decision-fold {
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
  padding: 0 14px;

  > summary {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 12px 0;
    cursor: pointer;
    font-size: 13px;
    font-weight: 600;
    color: var(--kk-text-primary);
    list-style: none;

    &::-webkit-details-marker { display: none; }
  }

  &[open] > summary { border-bottom: 1px solid var(--kk-border); margin-bottom: 12px; }
  &[open] .wb-fold-hint { color: var(--kk-text-muted); }
}

.wb-fold-hint {
  font-size: 11px;
  font-weight: 400;
  color: var(--kk-brand);
}

/* 折叠提示按 open 状态二选一显示，静态「收起/展开」并列会让人不知道现在是哪一种 */
.wb-fold-hint--open { display: none; }
.wb-decision-fold[open] .wb-fold-hint--open { display: inline; }
.wb-decision-fold[open] .wb-fold-hint--closed { display: none; }

/* 待你处理：左侧导航那个徽标数就是这里的条数，必须整行铺开、一次看全；
   早前它被塞进 minmax(320px) 的第 1 栏再叠 max-height:300px，5 条只能滚出 1 条半。
   选择器带上 .wb-list--scroll 提高优先级：那条规则在后面，同权重会把 max-height 盖回来。 */
.wb-card--wide { grid-column: 1 / -1; }

.wb-list--scroll.wb-list--full {
  max-height: none;
  overflow: visible;
}

.wb-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  // 首屏头部做成一整块 hero：demo 里日期/问候/状态 chips 都落在一张带暖金氛围的卡上，
  // 不再是散在页面背景里的裸文本
  padding: 16px 20px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background:
    radial-gradient(560px 220px at 98% 0%, var(--kk-bg-badge), transparent 68%),
    var(--kk-bg-card);
  box-shadow: var(--kk-shadow-card);
  // 窄窗口下允许换行：否则右侧按钮组把标题按到几十像素宽，
  // 问候语会竖排成一列单字（浏览器实测 967×891 就是这样）
  flex-wrap: wrap;

  h2 {
    margin: 0;
    font-size: 20px;
    font-weight: 600;
    letter-spacing: 0.01em;
    color: var(--kk-text-primary);
  }

  .sub {
    margin: 6px 0 0;
    font-size: var(--kk-font-size-sm);
    color: var(--kk-text-muted);
  }
}

/* demo 的 mh-date：等宽小字 + 日期在前、标题在后 */
.wb-date {
  display: block;
  margin-bottom: 4px;
  font-family: var(--kk-font-family-numeric);
  font-size: 12px;
  letter-spacing: 0.02em;
  color: var(--kk-text-tertiary);
}

/* demo 右上角状态 chips（行情 / 执行通道 / 信任） */
.wb-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-content: flex-start;
}

.wb-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 9px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-pill);
  background: rgba(255, 255, 255, 0.02);
  font-size: 11.5px;
  color: var(--kk-text-tertiary);
  white-space: nowrap;

  i {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--kk-text-muted);
  }

  &.ok i {
    background: var(--kk-finance-down);
  }

  &.warn i {
    background: var(--kk-finance-danger);
  }

  &.amber {
    border-color: rgba(216, 162, 74, 0.34);
    color: var(--kk-brand);

    i {
      background: var(--kk-brand);
    }
  }
}

.wb-head-text {
  flex: 1 1 240px;
  min-width: 220px;
}

.wb-head-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  flex-shrink: 0;
  margin-left: auto;
}

.wb-engine {
  margin-bottom: 2px;
}

.wb-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 14px;
  align-items: start;
}

.wb-card {
  display: flex;
  flex-direction: column;
  min-height: 210px;
  padding: 14px 16px 16px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  box-shadow: var(--kk-shadow-sm);
}

.wb-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.wb-card-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--kk-text-primary);

  em {
    font-style: normal;
    font-size: 13px;
    color: var(--kk-text-muted);
  }
}

.wb-card-hint {
  font-size: 12px;
  color: var(--kk-text-muted);
}

.wb-link {
  padding: 0;
  font-size: 12px;
  color: var(--kk-brand);
  background: transparent;
  border: none;
  cursor: pointer;

  &:hover {
    text-decoration: underline;
  }
}

.wb-empty {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 12px 0;
  font-size: 13px;
  color: var(--kk-text-muted);

  &.error {
    color: var(--el-color-danger);
  }
}

.wb-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.wb-list--compact {
  gap: 8px;
}

/* 待处理建议可能一次来十几条：块内滚动，不把另外三块挤出屏幕 */
.wb-list--scroll {
  max-height: 300px;
  overflow-y: auto;
  padding-right: 4px;
}

.wb-advice {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--kk-border-card);
  border-radius: 12px;
}

.wb-advice-main {
  flex: 1;
  min-width: 0;
}

.wb-advice-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--kk-text-primary);
}

.wb-advice-thesis {
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--kk-text-secondary);
}

.wb-advice-meta {
  margin-top: 4px;
  font-size: 11px;
  color: var(--kk-text-muted);
}

.wb-advice-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
  flex-shrink: 0;
}

.wb-inline {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 6px 8px;
  border-radius: 8px;
  background: var(--kk-bg-card-hover);
}

.wb-inline-label {
  font-size: 12px;
  color: var(--kk-text-muted);
}

.wb-inline-input {
  width: 96px;
  padding: 2px 6px;
  font-size: 12px;
  color: var(--kk-text-primary);
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  border-radius: 6px;
}

.wb-receipt {
  margin-top: 10px;
}

.wb-rejected {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--kk-border);
}

.wb-rejected-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
  cursor: pointer;
  list-style: none;

  &::-webkit-details-marker {
    display: none;
  }
}

.wb-more-hint {
  font-size: 11px;
  color: var(--kk-text-faint);
}

.wb-rejected-filters {
  margin-bottom: 6px;
}

.wb-rejected-title {
  font-size: 12px;
  color: var(--kk-text-secondary);
}

.wb-rejected-filters {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.wb-chip {
  padding: 1px 8px;
  font-size: 12px;
  color: var(--kk-text-secondary);
  background: transparent;
  border: 1px solid var(--kk-border);
  border-radius: 12px;
  cursor: pointer;
}

.wb-chip--active {
  color: var(--kk-accent);
  border-color: var(--kk-accent);
}

.wb-rejected-list {
  max-height: 132px;
  overflow-y: auto;
}

.wb-rejected-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 3px 0;
  font-size: 12px;
  color: var(--kk-text-secondary);
}

.wb-rejected-time {
  width: 44px;
  color: var(--kk-text-muted);
}

.wb-rejected-symbol {
  color: var(--kk-text-primary);
  font-variant-numeric: tabular-nums;
}

.wb-rejected-reason {
  margin-left: auto;
  padding: 0 6px;
  border-radius: 6px;
  background: var(--kk-bg-card-hover);
}

.wb-metrics {
  display: flex;
  gap: 22px;
  padding: 6px 0 2px;
}

.wb-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.wb-metric-value {
  font-size: 22px;
  font-weight: 600;
  color: var(--kk-text-primary);

  /* 不可用/未配置要明显区别于真实数值：降到正文色，避免被当成结论 */
  &.tone-warn { color: var(--el-color-warning); }
  &.tone-error { color: var(--el-color-danger); }
  &.tone-muted { color: var(--kk-text-muted); font-size: 16px; font-weight: 500; }
}

.wb-metric-label {
  font-size: 11px;
  color: var(--kk-text-muted);
}

.wb-note {
  margin: 8px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--kk-text-muted);
}

.wb-pulse {
  margin: 12px 0 16px;
}

.wb-pulse-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 8px;
}

.wb-pulse-title {
  font-size: 15px;
  font-weight: 600;
}

.wb-pulse-hint {
  font-size: 11px;
  color: var(--kk-text-tertiary);
}

.wb-note--hints {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 6px;
  font-size: 11px;
}

.wb-strategy {
  display: flex;
  align-items: center;
  gap: 8px;
}

.wb-strategy-name {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  color: var(--kk-text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 来源小标：本机库可回测、共享库只读，两者混排时必须一眼分清 */
.wb-strategy-origin {
  flex: 0 0 auto;
  font-size: 11px;
  line-height: 1;
  padding: 2px 5px;
  border-radius: 6px;
  color: var(--kk-text-muted);
  border: 1px solid var(--kk-border-highlight);
}

.wb-strategy-tag {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 10px;
  border: 1px solid currentColor;
  flex-shrink: 0;

  &.ok { color: var(--el-color-success); }
  &.warn { color: var(--el-color-warning); }
  &.error { color: var(--el-color-danger); }
  &.muted { color: var(--kk-text-muted); }
}

.wb-strategy-version {
  font-size: 11px;
  color: var(--kk-text-muted);
  flex-shrink: 0;
}

.wb-stats-line {
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--kk-text-secondary);
}

.wb-trust {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--kk-border-card);
}

.wb-trust-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: var(--kk-text-primary);
}

.wb-trust-progress {
  color: var(--kk-text-muted);
}

.wb-trust-blockers {
  margin: 8px 0 0;
  padding-left: 16px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--kk-text-muted);
}

.wb-quick-title {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
  margin-bottom: 8px;
}

.wb-quick-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.wb-tip {
  margin-top: 2px;
}

/* P0 告警横幅：只在这一处用红色整条，避免和卡片里的红色小字混在一起 */
.wb-p0 {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  border: 1px solid var(--kk-color-danger);
  background: color-mix(in srgb, var(--kk-color-danger) 10%, transparent);
  border-radius: 10px;
  padding: 8px 12px;
}

.wb-p0-tag {
  font-size: 11px;
  font-weight: 700;
  color: var(--kk-color-danger);
  border: 1px solid currentColor;
  border-radius: 6px;
  padding: 0 5px;
}

.wb-p0-msg {
  flex: 1;
  min-width: 180px;
  font-size: 13px;
  color: var(--kk-text-primary);
}

.wb-p0-more {
  font-size: 12px;
  color: var(--kk-text-secondary);
}

.wb-p0-note {
  font-size: 11px;
  color: var(--kk-color-warning, #d48806);
}

.wb-p0-btn {
  border: 1px solid var(--kk-border-control);
  background: transparent;
  color: var(--kk-text-primary);
  border-radius: 8px;
  padding: 3px 10px;
  font-size: 12px;
  cursor: pointer;

  &.primary {
    border-color: var(--kk-color-danger);
    color: var(--kk-color-danger);
  }
}
</style>
