<template>
  <section class="st-card">
    <header class="st-card-head"><span>外观</span></header>
    <div class="st-row">
      <div class="row-main">
        <div class="row-title">主题</div>
        <div class="row-desc">「黑金」为默认主题，跟随系统时随操作系统深浅色自动切换</div>
      </div>
      <div class="row-action">
        <el-radio-group :model-value="app.themeMode" size="small" @change="(v: any) => app.setThemeMode(v)">
          <el-radio-button value="ink">黑金</el-radio-button>
          <el-radio-button value="system">跟随系统</el-radio-button>
          <el-radio-button value="dark">暗色</el-radio-button>
          <el-radio-button value="light">亮色</el-radio-button>
        </el-radio-group>
      </div>
    </div>
  </section>

  <!-- 同步与提醒（F09：云端为准，本机兜底） -->
  <section class="st-card">
    <header class="st-card-head">
      <span>同步与提醒</span>
      <span class="st-pill" :class="`sync-pill--${settingsStore.status}`">
        {{ settingsStore.statusText }}
      </span>
    </header>
    <div class="sync-rows">
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">建议与预警提醒</div>
          <div class="row-desc">开启后交给你的建议与预警会正常提示；换设备登录保持一致</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('notify.advice')"
            @change="(v: any) => toggleSetting('notify.advice', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">预警弹窗</div>
          <div class="row-desc">价格/风控告警到点时是否弹窗（关闭后只进告警中心）</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('notify.alert')"
            @change="(v: any) => toggleSetting('notify.alert', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">同步 AI 记忆</div>
          <div class="row-desc">默认关闭：记忆只留本机，不随账号上云</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('sync.memory')"
            @change="(v: any) => toggleSetting('sync.memory', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">自动补传</div>
          <div class="row-desc">在线窗口自动把待补传的成交/业务事件推给云端；性能吃紧时可在本机临时关掉</div>
        </div>
        <div class="row-action">
          <el-switch
            :model-value="settingsStore.isOn('sync.auto')"
            @change="(v: any) => toggleSetting('sync.auto', !!v)"
          />
        </div>
      </div>
      <div class="st-row">
        <div class="row-main">
          <div class="row-title">补传周期</div>
          <div class="row-desc">两次自动补传之间的间隔（秒，30–86400）</div>
        </div>
        <div class="row-action">
          <el-input-number
            :model-value="Number(settingsStore.get('sync.interval') || 180)"
            :min="30"
            :max="86400"
            :step="30"
            size="small"
            controls-position="right"
            @change="(v: any) => changeInterval(Number(v))"
          />
        </div>
      </div>
    </div><!-- /sync-rows -->
    <div class="sync-foot">
      <span class="sync-dot" :class="`sync-dot--${settingsStore.status}`" />
      <span class="sync-state">{{ settingsStore.statusText }}</span>
      <span v-if="settingsStore.syncedAt && !user.isStandalone" class="sync-at">
        最近同步 {{ settingsStore.syncedAt.slice(0, 16).replace('T', ' ') }}
      </span>
      <el-button
        v-if="settingsStore.dirty && !user.isStandalone"
        link
        type="primary"
        size="small"
        :loading="settingsStore.saving"
        @click="retrySettingSync"
      >
        立即重试
      </el-button>
      <el-button link size="small" @click="restoreDefaultSettings">恢复默认</el-button>
      <span class="sync-private">券商账号、密钥、引擎端口只存本机，不上云</span>
    </div>
  </section>
</template>

<script setup lang="ts">
import { useAppStore } from '@/stores/app'
import { useSettingsStore } from '@/stores/settings'
import { useUserStore } from '@/stores/user'

defineProps<{
  toggleSetting: (key: string, value: boolean) => void | Promise<void>
  changeInterval: (value: number | undefined) => void | Promise<void>
  retrySettingSync: () => void | Promise<void>
  restoreDefaultSettings: () => void | Promise<void>
}>()

const app = useAppStore()
const user = useUserStore()
const settingsStore = useSettingsStore()
</script>

<style scoped lang="scss">
.st-card {
  container-type: inline-size;
  margin-bottom: 14px;
  overflow: hidden;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.st-card-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 11px 16px;
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
  border-bottom: 1px solid var(--kk-border-card);

  .st-pill {
    margin-left: auto;
  }
}

.st-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 16px;
  padding: 12px 16px;

  & + .st-row {
    border-top: 1px solid var(--kk-a-xffffff-045);
  }
}

.row-main {
  flex: 1;
  min-width: 0;
}

.row-title {
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
}

.row-desc {
  margin-top: 3px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.55;
  color: var(--kk-text-muted);
}

.row-action {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;

  .el-button + .el-button {
    margin-left: 0;
  }
}

.st-pill {
  padding: 1px 9px;
  font-size: var(--kk-font-size-xs);
  line-height: 18px;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-card-sm);
}

.sync-pill--local {
  color: var(--kk-text-muted);
  border-color: var(--kk-border-card);
}

.sync-pill--syncing {
  color: var(--kk-text-secondary, var(--kk-text-muted));
}

.sync-pill--synced {
  color: var(--kk-success);
}

.sync-pill--dirty {
  color: var(--kk-warn);
}

.sync-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed var(--kk-border-card);
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.sync-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--kk-text-faint, var(--kk-text-muted));
}

.sync-dot--synced {
  background: var(--kk-success);
}

.sync-dot--dirty {
  background: var(--kk-warn);
}

.sync-state {
  color: var(--kk-text-secondary, var(--kk-text-muted));
}

.sync-at {
  color: var(--kk-text-faint, var(--kk-text-muted));
}

.sync-private {
  margin-left: auto;
  color: var(--kk-text-faint, var(--kk-text-muted));
}

@media (min-width: 1200px) {
  .sync-rows {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    column-gap: 18px;
  }

  .sync-rows > .st-row:nth-child(5) {
    grid-column: 1 / -1;
  }
}

@container (max-width: 340px) {
  .st-row {
    gap: 10px;
  }

  .row-action {
    width: 100%;
    margin-left: 0;
    justify-content: flex-start;
  }
}
</style>