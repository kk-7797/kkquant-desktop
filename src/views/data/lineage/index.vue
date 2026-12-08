<template>
  <div class="data-lineage-page">
    <TitleArea title="数据血缘" subtitle="解析数据源血缘关系并可视化（DataLineageController /data/lineage/v1）" />

    <el-card shadow="never">
      <div class="toolbar">
        <el-input v-model="sourceCode" placeholder="数据源编码，如 market_db" clearable style="width:260px" @keyup.enter="parse" />
        <el-button type="primary" :icon="MagicStick" :loading="parsing" @click="parse">解析血缘</el-button>
        <el-button :icon="Refresh" :loading="graphLoading" @click="loadGraph">查看图谱</el-button>
        <span class="hint" v-if="parsedCount != null">已解析 {{ parsedCount }} 条血缘记录</span>
      </div>

      <el-alert v-if="!nodes.length" type="info" :closable="false" class="mt">输入数据源编码后点击「解析血缘」生成血缘，再点「查看图谱」渲染。</el-alert>

      <div v-else class="graph-wrap">
        <svg :width="svgW" :height="svgH" class="graph-svg">
          <line
            v-for="e in edges" :key="e.id"
            :x1="pos(e.source).x" :y1="pos(e.source).y"
            :x2="pos(e.target).x" :y2="pos(e.target).y"
            :stroke="edgeColor(e)" stroke-width="1.5"
          />
          <g v-for="n in nodes" :key="n.id" :transform="`translate(${n.x || 0},${n.y || 0})`">
            <rect :width="nodeW" :height="nodeH" rx="6" :fill="nodeColor(n)" />
            <text :x="nodeW / 2" :y="nodeH / 2 + 4" text-anchor="middle" class="node-label">{{ n.label }}</text>
          </g>
        </svg>

        <el-tabs v-model="tab" class="mt">
          <el-tab-pane label="节点" name="nodes">
            <DataTable :data="nodes" :loading="false" stripe>
              <el-table-column prop="id" label="ID" width="160" />
              <el-table-column prop="label" label="名称" min-width="160" />
              <el-table-column prop="type" label="类型" width="140" />
            </DataTable>
          </el-tab-pane>
          <el-tab-pane label="关系" name="edges">
            <DataTable :data="edges" :loading="false" stripe>
              <el-table-column prop="id" label="ID" width="160" />
              <el-table-column prop="source" label="源" width="180" />
              <el-table-column prop="target" label="目标" width="180" />
              <el-table-column prop="label" label="关系" min-width="160" />
            </DataTable>
          </el-tab-pane>
        </el-tabs>
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Refresh, MagicStick } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { lineageParse, lineageGraph } from '@/api/modules/data'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'

defineOptions({ name: 'DataLineageIndex' })

const sourceCode = ref('')
const parsing = ref(false)
const parsedCount = ref<number | null>(null)
const graphLoading = ref(false)
const tab = ref('nodes')

const nodes = ref<any[]>([])
const edges = ref<any[]>([])

const nodeW = 140
const nodeH = 40
const svgW = ref(800)
const svgH = ref(480)

function normalize() {
  // 若后端未提供坐标，则网格自动布局
  const hasPos = nodes.value.every((n) => typeof n.x === 'number' && typeof n.y === 'number')
  if (hasPos) return
  const cols = Math.ceil(Math.sqrt(nodes.value.length || 1))
  nodes.value.forEach((n, i) => {
    n.x = 40 + (i % cols) * (nodeW + 60)
    n.y = 40 + Math.floor(i / cols) * (nodeH + 50)
  })
  const maxX = Math.max(...nodes.value.map((n) => (n.x || 0) + nodeW), 400)
  const maxY = Math.max(...nodes.value.map((n) => (n.y || 0) + nodeH), 300)
  svgW.value = maxX + 40
  svgH.value = maxY + 40
}
function pos(id: string) {
  const n = nodes.value.find((x) => x.id === id)
  return { x: (n?.x || 0) + nodeW / 2, y: (n?.y || 0) + nodeH / 2 }
}
function nodeColor(n: any) {
  const map: Record<string, string> = { TABLE: '#409eff', COLUMN: '#67c23a', DB: '#e6a23c', SERVICE: '#909399' }
  return map[(n.type || '').toUpperCase()] || '#909399'
}
function edgeColor(e: any) {
  return e.label ? '#909399' : '#c0c4cc'
}

async function parse() {
  if (!sourceCode.value) { ElMessage.warning('请输入数据源编码'); return }
  parsing.value = true
  try {
    const r = await lineageParse(sourceCode.value)
    parsedCount.value = (r as any)?.data?.data ?? 0
    ElMessage.success('血缘解析完成')
    await loadGraph()
  } catch { /* ignore */ } finally { parsing.value = false }
}
async function loadGraph() {
  if (!sourceCode.value) { ElMessage.warning('请输入数据源编码'); return }
  graphLoading.value = true
  try {
    const r = await lineageGraph(sourceCode.value)
    const g = (r as any)?.data?.data || {}
    nodes.value = g.nodes || []
    edges.value = g.edges || []
    normalize()
  } catch { /* ignore */ } finally { graphLoading.value = false }
}

onMounted(() => { /* 等待用户输入数据源编码 */ })
</script>

<style scoped>
.data-lineage-page { padding: 20px; }
.toolbar { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.mt { margin-top: 16px; }
.hint { color: var(--el-text-color-secondary); font-size: var(--kk-font-size-body); }
.graph-wrap { margin-top: 12px; }
.graph-svg { background: var(--el-fill-color-light); border-radius: var(--kk-radius-sm); }
.node-label { font-size: var(--kk-font-size-sm); fill: var(--kk-text-invert); }
</style>
