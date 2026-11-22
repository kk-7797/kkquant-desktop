<script setup lang="ts">
/**
 * 交易里的「账本」页签：模拟盘 ↔ 实盘由同一个页签承载（2026-11-22）。
 *
 * 为什么不在 AgentHub 里把 async 组件换掉：页签组件一换，KeepAlive 要卸载旧实例、
 * 重新解析异步组件，切换瞬间容易白屏；这里让页签组件固定，内部按交易模式选视图，
 * 只换内容不换壳，切回模拟盘也不会丢缓存。
 *
 * 注意两个视图都只读：模拟盘读写本机纸面账本，实盘只回查券商资金快照，都不发真实委托。
 */
import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { useTradingModeStore } from '@/stores/trading-mode'
import PaperView from './PaperView.vue'
import LiveView from './LiveView.vue'

const { isLive } = storeToRefs(useTradingModeStore())

const view = computed(() => (isLive.value ? LiveView : PaperView))
</script>

<template>
  <component :is="view" />
</template>
