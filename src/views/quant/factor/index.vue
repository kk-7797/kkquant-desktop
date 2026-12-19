<template>
  <div class="factor-page">
    <PageHeader
      title="因子研究"
      description="本机纯计算：IC/IR、分层回测、滚动样本外；横截面按多标的同日排序检验；多因子同标的横评。只用历史数据，不撮合、不下单"
    >
      <template #actions>
        <el-button size="small" @click="openLibrary">因子库</el-button>
      </template>
    </PageHeader>

    <div class="factor-mode">
      <el-radio-group v-model="mode" aria-label="检验模式" @change="onModeChange">
        <el-radio-button value="time_series">时序因子检验</el-radio-button>
        <el-radio-button value="cross_section">横截面因子检验</el-radio-button>
        <el-radio-button value="compare">多因子横评</el-radio-button>
      </el-radio-group>
      <span class="factor-mode-hint">{{ modeHint }}</span>
    </div>

    <SearchArea :model="query" @search="run" @reset="reset">
      <el-form-item v-if="mode !== 'cross_section'" label="标的">
        <el-input v-model="query.code" placeholder="6 位代码" clearable style="width:130px" aria-label="6 位代码" />
      </el-form-item>
      <el-form-item v-else label="标的池">
        <el-input
          v-model="query.codes"
          placeholder="多只代码，逗号或空格分隔，至少 5 只"
          clearable
          style="width:280px"
          aria-label="标的池"
        />
      </el-form-item>
      <el-form-item v-if="mode !== 'compare'" label="因子">
        <el-select v-model="query.factor" style="width:140px" aria-label="因子">
          <el-option v-for="f in factors" :key="f.name" :label="f.label" :value="f.name" />
        </el-select>
      </el-form-item>
      <el-form-item label="根数">
        <el-input-number v-model="query.count" :min="30" :max="500" :step="50" style="width:120px" aria-label="K线根数" />
      </el-form-item>
      <el-form-item label="预测周期">
        <el-input-number v-model="query.horizon" :min="1" :max="20" style="width:100px" aria-label="预测周期" />
      </el-form-item>
      <el-form-item v-if="mode !== 'cross_section'" label="窗口">
        <el-input-number v-model="query.window" :min="2" :max="120" style="width:100px" aria-label="因子窗口" />
      </el-form-item>
      <el-form-item v-else label="分层">
        <el-input-number v-model="query.layers" :min="2" :max="10" style="width:100px" aria-label="分层数" />
      </el-form-item>
    </SearchArea>

    <el-alert
      v-if="engineError"
      type="error"
      :closable="false"
      show-icon
      title="本机引擎不可用"
      :description="engineError"
      class="factor-alert"
    />

    <!-- 横截面：取数失败的标的显式列出（不静默丢弃），再从可用标的出结论 -->
    <el-alert
      v-if="mode === 'cross_section' && crossReport && crossReport.failures.length"
      type="warning"
      :closable="false"
      show-icon
      class="factor-alert"
      :title="`${crossReport.failures.length} 只标的取数失败，已从截面剔除`"
      :description="crossFailuresText"
    />

    <div v-loading="loading" class="factor-body">
      <!-- ============ 时序因子 ============ -->
      <template v-if="mode === 'time_series'">
        <template v-if="report">
          <!-- 失败显性：每段各自显示 error，不整份清空 -->
          <el-card shadow="never" class="factor-card">
            <template #header>
              <span class="factor-card-title">IC · 信息系数</span>
              <el-tag v-if="!isErr(report.ic)" :type="icTagType(report.ic)" size="small">IC {{ fmt(asIc(report.ic).ic) }}</el-tag>
            </template>
            <ErrorNote v-if="isErr(report.ic)" :message="errText(report.ic)" />
            <div v-else class="factor-metrics">
              <StatCard label="IC" :value="fmt(asIc(report.ic).ic)" />
              <StatCard label="有效样本" :value="String(asIc(report.ic).samples ?? '—')" />
              <StatCard label="样本根数" :value="String(asIc(report.ic).bars ?? '—')" />
              <StatCard label="预测周期" :value="`${asIc(report.ic).horizon ?? '—'} 根`" />
            </div>
          </el-card>

          <el-card shadow="never" class="factor-card">
            <template #header><span class="factor-card-title">分层回测 · 各分位未来收益</span></template>
            <ErrorNote v-if="isErr(report.layered)" :message="errText(report.layered)" />
            <template v-else>
              <el-table :data="asLayer(report.layered).rows || []" size="small" max-height="320">
                <el-table-column prop="layer" label="分层" width="80" align="center" />
                <el-table-column prop="samples" label="样本数" width="90" align="right" />
                <el-table-column label="平均收益" min-width="120" align="right">
                  <template #default="{ row }">{{ row.error ? '判不了' : pct(row.mean_return) }}</template>
                </el-table-column>
                <el-table-column label="胜率" min-width="100" align="right">
                  <template #default="{ row }">{{ row.error ? '—' : pct(row.win_rate) }}</template>
                </el-table-column>
                <el-table-column label="因子区间" min-width="180" show-overflow-tooltip>
                  <template #default="{ row }">
                    {{ row.error || (row.factor_range ? row.factor_range.map((n: number) => fmt(n)).join(' ~ ') : '—') }}
                  </template>
                </el-table-column>
              </el-table>
              <p class="factor-note">
                单调性：{{ asLayer(report.layered).monotone_increasing ? '成立（收益随因子值递增）' : '不成立' }}
                · 未扣手续费/滑点，不等于可实现收益
              </p>
            </template>
          </el-card>

          <el-card shadow="never" class="factor-card">
            <template #header><span class="factor-card-title">滚动样本外 · IC 稳定性</span></template>
            <ErrorNote v-if="isErr(report.oos)" :message="errText(report.oos)" />
            <div v-else class="factor-metrics">
              <StatCard label="IC 均值" :value="fmt(asOos(report.oos).ic_mean)" />
              <StatCard label="IC 标准差" :value="fmt(asOos(report.oos).ic_std)" />
              <StatCard label="IR" :value="fmt(asOos(report.oos).ir)" />
              <StatCard label="正比例" :value="pct(asOos(report.oos).positive_ratio)" />
            </div>
          </el-card>
        </template>

        <el-empty v-else-if="!loading" description="设置标的与因子，点「搜索」开始检验" />
      </template>

      <!-- ============ 横截面因子 ============ -->
      <template v-else-if="mode === 'cross_section'">
        <template v-if="crossReport">
          <el-card shadow="never" class="factor-card">
            <template #header>
              <span class="factor-card-title">横截面 IC · 逐日截面秩相关</span>
              <el-tag v-if="!isErr(crossReport.ic)" :type="icTagType(crossReport.ic)" size="small">
                IC 均值 {{ fmt(asIc(crossReport.ic).ic_mean) }}
              </el-tag>
            </template>
            <ErrorNote v-if="isErr(crossReport.ic)" :message="errText(crossReport.ic)" />
            <template v-else>
              <div class="factor-metrics">
                <StatCard label="IC 均值" :value="fmt(asIc(crossReport.ic).ic_mean)" />
                <StatCard label="IC 标准差" :value="fmt(asIc(crossReport.ic).ic_std)" />
                <StatCard label="IR" :value="fmt(asIc(crossReport.ic).ir)" />
                <StatCard label="正比例" :value="pct(asIc(crossReport.ic).positive_ratio)" />
                <StatCard label="有效截面日" :value="String(asIc(crossReport.ic).days ?? '—')" />
                <StatCard label="可用标的" :value="`${crossReport.availableCodes ?? '—'} / ${crossReport.requestedCodes ?? '—'}`" />
              </div>
              <el-table :data="asIc(crossReport.ic).series || []" size="small" max-height="260">
                <el-table-column prop="date" label="截面日" min-width="120" />
                <el-table-column label="截面 IC" min-width="120" align="right">
                  <template #default="{ row }">{{ row.error ? '判不了' : fmt(row.ic) }}</template>
                </el-table-column>
                <el-table-column prop="samples" label="截面标的数" width="120" align="right" />
                <el-table-column label="说明" min-width="200" show-overflow-tooltip>
                  <template #default="{ row }">{{ row.error || '—' }}</template>
                </el-table-column>
              </el-table>
              <p class="factor-note">横截面 IC 回答「因子能否区分标的强弱」；不含择时信息，未扣成本</p>
            </template>
          </el-card>

          <el-card shadow="never" class="factor-card">
            <template #header><span class="factor-card-title">横截面分层 · 各分位未来收益</span></template>
            <ErrorNote v-if="isErr(crossReport.layered)" :message="errText(crossReport.layered)" />
            <template v-else>
              <el-table :data="asLayer(crossReport.layered).rows || []" size="small" max-height="320">
                <el-table-column prop="layer" label="分层" width="80" align="center" />
                <el-table-column prop="days" label="有效日数" width="100" align="right" />
                <el-table-column label="平均收益" min-width="120" align="right">
                  <template #default="{ row }">{{ row.error ? '判不了' : pct(row.mean_return) }}</template>
                </el-table-column>
                <el-table-column label="胜率" min-width="100" align="right">
                  <template #default="{ row }">{{ row.error ? '—' : pct(row.win_rate) }}</template>
                </el-table-column>
              </el-table>
              <p class="factor-note">
                单调性：{{ asLayer(crossReport.layered).monotone_increasing ? '成立（收益随因子值递增）' : '不成立' }}
                · 层内收益是未来区间统计，未扣成本、不含择时信息
              </p>
            </template>
          </el-card>
        </template>

        <el-empty
          v-else-if="!loading"
          description="填入至少 5 只标的、选择因子，点「搜索」开始横截面检验"
        />
      </template>

      <!-- ============ 多因子横评 ============ -->
      <template v-else>
        <template v-if="compareReport">
          <el-card shadow="never" class="factor-card">
            <template #header>
              <span class="factor-card-title">多因子横评 · 同一标的同一区间</span>
              <el-tag type="info" size="small">{{ compareReport.factors.length }} 个因子</el-tag>
            </template>
            <el-table :data="compareReport.factors" size="small" max-height="420">
              <el-table-column prop="factor" label="因子" width="140" />
              <el-table-column label="IC" min-width="90" align="right">
                <template #default="{ row }">{{ fmt(row.ic) }}</template>
              </el-table-column>
              <el-table-column label="滚动 IC 均值" min-width="120" align="right">
                <template #default="{ row }">{{ fmt(row.oos_ic_mean) }}</template>
              </el-table-column>
              <el-table-column label="IR" min-width="90" align="right">
                <template #default="{ row }">{{ fmt(row.oos_ir) }}</template>
              </el-table-column>
              <el-table-column label="正比例" min-width="90" align="right">
                <template #default="{ row }">{{ pct(row.oos_positive_ratio) }}</template>
              </el-table-column>
              <el-table-column label="分层单调" min-width="100" align="center">
                <template #default="{ row }">
                  {{ row.layered_monotone === true ? '是' : row.layered_monotone === false ? '否' : '—' }}
                </template>
              </el-table-column>
              <el-table-column label="分位收益差" min-width="110" align="right">
                <template #default="{ row }">
                  {{ row.layer_spread === null || row.layer_spread === undefined ? '—' : pct(row.layer_spread) }}
                </template>
              </el-table-column>
              <el-table-column label="说明" min-width="220" show-overflow-tooltip>
                <template #default="{ row }">{{ rowErrorsText(row) }}</template>
              </el-table-column>
            </el-table>
            <p class="factor-note">
              {{ compareReport.note || '按输入顺序返回，不排序、不标最优；未扣手续费/滑点，不等于可实现收益' }}
            </p>
          </el-card>
        </template>

        <el-empty
          v-else-if="!loading"
          description="选择标的，点「搜索」横向对比全部内置因子"
        />
      </template>
    </div>

    <el-drawer v-model="libraryVisible" title="因子库（在线持久化）" size="72%">
      <div class="factor-library-toolbar">
        <el-button type="primary" size="small" @click="openCreateFactor">新建因子</el-button>
        <el-button size="small" @click="openImportDialog">导入模型特征</el-button>
        <el-button size="small" :loading="libraryLoading" @click="loadLibrary">刷新列表</el-button>
        <span class="factor-mode-hint">新建因子默认进入 draft，需经治理评估与管理员复核才会变为 ACTIVE；因子运行由后端执行器异步计算。</span>
      </div>

      <el-alert
        v-if="libraryError"
        type="error"
        :closable="false"
        show-icon
        :title="libraryError"
        class="factor-alert"
      />

      <el-alert
        v-if="importResult"
        type="success"
        :closable="false"
        show-icon
        :title="importResultText"
        class="factor-alert"
      />

      <el-alert
        v-if="fissionResult"
        type="success"
        :closable="false"
        show-icon
        :title="fissionResultText"
        class="factor-alert"
      />

      <el-table v-loading="libraryLoading" :data="libraryFactors" size="small" max-height="360" empty-text="暂无持久化因子">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="factorCode" label="因子编码" min-width="150" />
        <el-table-column prop="factorName" label="名称" min-width="130" show-overflow-tooltip />
        <el-table-column prop="factorType" label="类型" width="130" />
        <el-table-column prop="version" label="版本" width="70" />
        <el-table-column prop="status" label="状态" width="120" />
        <el-table-column prop="createTime" label="创建时间" width="170" />
        <el-table-column label="操作" width="250" fixed="right">
          <template #default="{ row }">
            <el-button size="small" link type="primary" @click="openRunDialog(row)">提交运行</el-button>
            <el-button size="small" link @click="openRuns(row)">运行历史</el-button>
            <el-button size="small" link @click="openFissionDialog(row)">裂变</el-button>
          </template>
        </el-table-column>
      </el-table>

      <FactorGovernancePanel @changed="loadLibrary" />

      <el-dialog v-model="importVisible" title="从模型特征导入因子" width="520px" append-to-body>
        <el-form label-width="110px">
          <el-form-item label="模型 ID" required>
            <el-input v-model="importForm.model" placeholder="engine_model_id，如 m-board60" aria-label="模型 ID" />
          </el-form-item>
          <el-form-item label="模型版本">
            <el-input v-model="importForm.version" placeholder="可选，默认最新版本" aria-label="模型版本" />
          </el-form-item>
          <el-form-item label="最多导入">
            <el-input-number v-model="importForm.topN" :min="1" :max="60" aria-label="最多导入" />
          </el-form-item>
        </el-form>
        <p class="factor-note">只导入引擎声明可复算的特征为 draft 因子；不可复算与已存在的特征会在结果中列出，不静默丢弃。</p>
        <template #footer>
          <el-button @click="importVisible = false">取消</el-button>
          <el-button type="primary" :loading="importSubmitting" @click="submitImportModelFeatures">导入</el-button>
        </template>
      </el-dialog>

      <el-dialog v-model="fissionVisible" :title="`因子裂变 — ${fissionTarget?.factorCode || ''}`" width="520px" append-to-body>
        <el-form label-width="110px">
          <el-form-item label="最多变体数">
            <el-input-number v-model="fissionForm.maxVariants" :min="1" :max="200" aria-label="最多变体数" />
          </el-form-item>
        </el-form>
        <p class="factor-note">由引擎生成可复算变体并登记为 draft；无算子的变体（如 zscore）在 skipped 中带原因返回，不落库。</p>
        <template #footer>
          <el-button @click="fissionVisible = false">取消</el-button>
          <el-button type="primary" :loading="fissionSubmitting" @click="submitFission">开始裂变</el-button>
        </template>
      </el-dialog>

      <el-dialog v-model="createFormVisible" title="新建因子" width="560px" append-to-body>
        <el-form label-width="100px">
          <el-form-item label="因子编码" required>
            <el-input v-model="createFactorForm.factorCode" placeholder="小写字母开头，如 my_momentum_20" aria-label="因子编码" />
          </el-form-item>
          <el-form-item label="因子名称">
            <el-input v-model="createFactorForm.factorName" placeholder="默认与编码一致" aria-label="因子名称" />
          </el-form-item>
          <el-form-item label="因子类型">
            <el-radio-group v-model="createFactorForm.factorType" aria-label="因子类型">
              <el-radio value="VALUE">价值</el-radio>
              <el-radio value="MOMENTUM">动量</el-radio>
              <el-radio value="QUALITY">质量</el-radio>
              <el-radio value="VOLATILITY">波动</el-radio>
              <el-radio value="TECHNICAL">技术</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="版本">
            <el-input v-model="createFactorForm.version" aria-label="版本" />
          </el-form-item>
          <el-form-item label="说明">
            <el-input v-model="createFactorForm.description" type="textarea" :rows="2" aria-label="说明" />
          </el-form-item>
          <el-form-item label="公式 JSON">
            <el-input v-model="createFactorForm.formulaJson" type="textarea" :rows="4" placeholder="可选，因子计算公式定义 JSON" aria-label="公式 JSON" />
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="createFormVisible = false">取消</el-button>
          <el-button type="primary" :loading="createSubmitting" @click="submitCreateFactor">创建</el-button>
        </template>
      </el-dialog>

      <el-dialog v-model="runDialogVisible" :title="`提交因子运行 — ${runTarget?.factorCode || ''}`" width="520px" append-to-body>
        <el-form label-width="90px">
          <el-form-item label="标的池" required>
            <el-input
              v-model="runForm.universe"
              placeholder="pool:600519,600036 或 index:000300"
              aria-label="标的池"
            />
          </el-form-item>
          <el-form-item label="开始日期">
            <el-input v-model="runForm.startDate" placeholder="YYYY-MM-DD（可选）" aria-label="开始日期" />
          </el-form-item>
          <el-form-item label="结束日期">
            <el-input v-model="runForm.endDate" placeholder="YYYY-MM-DD（可选）" aria-label="结束日期" />
          </el-form-item>
        </el-form>
        <p class="factor-note">提交后写入 QUEUED，由后端执行器异步计算并回填 IC / IR / 分档收益。</p>
        <template #footer>
          <el-button @click="runDialogVisible = false">取消</el-button>
          <el-button type="primary" :loading="runSubmitting" @click="submitFactorRun">提交</el-button>
        </template>
      </el-dialog>

      <el-dialog v-model="runsVisible" :title="`运行历史 — ${runsTarget?.factorCode || ''}`" width="860px" append-to-body>
        <div class="factor-library-toolbar">
          <el-button size="small" :loading="runsLoading" @click="loadRuns">刷新</el-button>
          <span v-if="runsError" class="factor-error">{{ runsError }}</span>
        </div>
        <el-table v-loading="runsLoading" :data="runsList" size="small" max-height="400" empty-text="暂无运行记录">
          <el-table-column prop="id" label="ID" width="70" />
          <el-table-column prop="status" label="状态" width="95" />
          <el-table-column prop="universe" label="标的池" min-width="180" show-overflow-tooltip />
          <el-table-column prop="startDate" label="开始" width="110" />
          <el-table-column prop="endDate" label="结束" width="110" />
          <el-table-column label="IC 均值" width="100" align="right">
            <template #default="{ row }">{{ fmt(row.icMean) }}</template>
          </el-table-column>
          <el-table-column label="IR" width="90" align="right">
            <template #default="{ row }">{{ fmt(row.ir) }}</template>
          </el-table-column>
          <el-table-column label="Top 组" width="100" align="right">
            <template #default="{ row }">{{ pct(row.topGroupReturn) }}</template>
          </el-table-column>
          <el-table-column label="Bottom 组" width="100" align="right">
            <template #default="{ row }">{{ pct(row.bottomGroupReturn) }}</template>
          </el-table-column>
          <el-table-column label="失败原因" min-width="180" show-overflow-tooltip>
            <template #default="{ row }">{{ row.failReason || '—' }}</template>
          </el-table-column>
          <el-table-column prop="createTime" label="提交时间" width="170" />
        </el-table>
      </el-dialog>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, h, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import PageHeader from '@/components/business/PageHeader.vue'
import SearchArea from '@/components/business/SearchArea.vue'
import StatCard from '@/components/business/StatCard.vue'
import FactorGovernancePanel from '@/views/quant/factor/components/FactorGovernancePanel.vue'
import {
  createPersistedFactor,
  fissionFactor,
  importModelFeatures,
  isFactorError,
  listFactors,
  listPersistedFactorRuns,
  listPersistedFactors,
  runCrossSectionReport,
  runFactorCompare,
  runFactorReport,
  submitPersistedFactorRun,
  type CrossSectionQuery,
  type FactorCompareQuery,
  type FactorFissionResult,
  type FactorImportResult,
  type FactorQuery,
  type FactorRunRecord,
  type FactorSpec,
  type PersistedFactor,
} from '@/api/modules/factor'
import { unwrapApi } from '@/utils/api-response'

interface IcSummary {
  ic?: number
  ic_mean?: number
  ic_std?: number
  ir?: number
  positive_ratio?: number
  samples?: number
  bars?: number
  horizon?: number
  days?: number
  series?: Array<{ date?: string; ic?: number; samples?: number; error?: string }>
}
interface LayerRow {
  layer?: number
  samples?: number
  days?: number
  mean_return?: number
  win_rate?: number
  factor_range?: number[]
  error?: string
}
interface LayerSummary { rows?: LayerRow[]; monotone_increasing?: boolean }
interface OosSummary { ic_mean?: number; ic_std?: number; ir?: number; positive_ratio?: number }
interface Report { ic: unknown; layered: unknown; oos: unknown }
interface CrossReport {
  ic: unknown
  layered: unknown
  failures: Array<{ code: string; reason: string }>
  requestedCodes?: number
  availableCodes?: number
}
interface CodeFailure { code: string; reason: string }
interface CompareRow {
  factor: string
  status: string
  ic: number | null
  ic_samples: number | null
  layered_monotone: boolean | null
  layer_spread: number | null
  oos_ic_mean: number | null
  oos_ir: number | null
  oos_positive_ratio: number | null
  errors?: Record<string, string>
}
interface CompareReport { bars?: number; factors: CompareRow[]; note: string }

type Mode = 'time_series' | 'cross_section' | 'compare'

const MIN_CROSS_SECTION_CODES = 5

const factors = ref<FactorSpec[]>([])
const mode = ref<Mode>('time_series')
const query = ref({
  code: '',
  codes: '',
  factor: 'momentum',
  count: 250,
  horizon: 5,
  window: 20,
  layers: 5,
})
const report = ref<Report | null>(null)
const crossReport = ref<CrossReport | null>(null)
const compareReport = ref<CompareReport | null>(null)
const loading = ref(false)
const engineError = ref('')

const modeHint = computed(() => {
  if (mode.value === 'compare') return '同一标的：横评内置因子的 IC/IR、分层单调与滚动稳定性'
  if (mode.value === 'cross_section') return '多标的：同一交易日因子能否区分标的强弱'
  return '单标的：因子在时间上能否预测未来收益'
})

// 错误段用显式文案渲染，不吞 error、不拿 0 冒充结论（失败显性）
const ErrorNote = (props: { message: string }) =>
  h('div', { class: 'factor-error' }, `判不了：${props.message}`)

/** 松散返回体 → 类型化只读视图；缺字段走 undefined，不补 0。 */
const asIc = (v: unknown): IcSummary => (v && typeof v === 'object' ? v as IcSummary : {})
const asLayer = (v: unknown): LayerSummary => (v && typeof v === 'object' ? v as LayerSummary : {})
const asOos = (v: unknown): OosSummary => (v && typeof v === 'object' ? v as OosSummary : {})

function icTagType(v: unknown): 'danger' | 'success' | 'info' {
  const ic = asIc(v).ic ?? asIc(v).ic_mean
  return typeof ic === 'number' ? (ic > 0 ? 'danger' : ic < 0 ? 'success' : 'info') : 'info'
}

function isErr(v: unknown): boolean {
  return isFactorError(v)
}
function errText(v: unknown): string {
  return isFactorError(v) ? v.error : ''
}
/** 捕获异常 → 安全文案；非 Error 走兜底，不取 any。 */
function errTextOf(e: unknown, fallback: string): string {
  if (e && typeof e === 'object' && 'message' in e && typeof (e as { message: unknown }).message === 'string') {
    return (e as { message: string }).message
  }
  return fallback
}
function fmt(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? v.toFixed(4) : '—'
}
function pct(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? `${(v * 100).toFixed(1)}%` : '—'
}

/** 标的池文本 → 代码数组（支持逗号/分号/空格/换行，去重，保持顺序）。 */
function parseCodes(text: string): string[] {
  const seen = new Set<string>()
  const out: string[] = []
  for (const raw of text.split(/[\s,，;；]+/)) {
    const code = raw.trim()
    if (code && !seen.has(code)) {
      seen.add(code)
      out.push(code)
    }
  }
  return out
}

const crossFailuresText = computed(() =>
  (crossReport.value?.failures || []).map((f: CodeFailure) => `${f.code}：${f.reason}`).join('；'))

/** 单行失败原因拼成可读文案：有错就说「判不了」，没有错标 —（失败显性）。 */
function rowErrorsText(row: { errors?: unknown }): string {
  const raw = row?.errors
  const errs = raw && typeof raw === 'object'
    ? Object.values(raw as Record<string, unknown>)
      .filter((v): v is string => typeof v === 'string' && v.trim().length > 0)
    : []
  return errs.length ? `判不了：${errs.join('；')}` : '—'
}

async function loadFactors() {
  try {
    const res = await listFactors()
    factors.value = res.factors || []
  } catch (e: unknown) {
    engineError.value = errTextOf(e, '无法读取因子清单')
  }
}

async function run() {
  if (mode.value === 'cross_section') {
    await runCrossSection()
    return
  }
  if (mode.value === 'compare') {
    await runCompare()
    return
  }
  if (!query.value.code) return
  loading.value = true
  engineError.value = ''
  report.value = null
  crossReport.value = null
  compareReport.value = null
  const q: FactorQuery = {
    code: query.value.code,
    factor: query.value.factor,
    count: query.value.count,
    horizon: query.value.horizon,
    params: { window: query.value.window },
  }
  try {
    const res: Record<string, unknown> = await runFactorReport(q)
    // 三段里只要有一段不是 error 就算有内容可显示；全 error 也照样显示（逐段失败显性）
    report.value = { ic: res.ic, layered: res.layered, oos: res.oos }
  } catch (e: unknown) {
    engineError.value = errTextOf(e, '因子计算失败')
  } finally {
    loading.value = false
  }
}

async function runCompare() {
  if (!query.value.code) return
  loading.value = true
  engineError.value = ''
  report.value = null
  crossReport.value = null
  compareReport.value = null
  const q: FactorCompareQuery = {
    code: query.value.code,
    count: query.value.count,
    horizon: query.value.horizon,
    layers: query.value.layers,
    params: { window: query.value.window },
  }
  try {
    const res: Record<string, unknown> = await runFactorCompare(q)
    compareReport.value = {
      bars: typeof res.bars === 'number' ? res.bars : undefined,
      factors: Array.isArray(res.factors) ? res.factors : [],
      note: typeof res.note === 'string' ? res.note : '',
    }
  } catch (e: unknown) {
    engineError.value = errTextOf(e, '多因子横评计算失败')
  } finally {
    loading.value = false
  }
}

async function runCrossSection() {
  const codes = parseCodes(query.value.codes)
  engineError.value = ''
  report.value = null
  crossReport.value = null
  compareReport.value = null
  if (codes.length < MIN_CROSS_SECTION_CODES) {
    // 失败显性：先在前端拦住明显不足，不等后端返回模糊错误
    engineError.value = `横截面至少需要 ${MIN_CROSS_SECTION_CODES} 只标的，当前 ${codes.length} 只`
    return
  }
  loading.value = true
  const q: CrossSectionQuery = {
    codes,
    factor: query.value.factor,
    count: query.value.count,
    horizon: query.value.horizon,
    layers: query.value.layers,
    params: { window: query.value.window },
  }
  try {
    const res: Record<string, unknown> = await runCrossSectionReport(q)
    crossReport.value = {
      ic: res.ic,
      layered: res.layered,
      failures: Array.isArray(res.failures) ? res.failures : [],
      requestedCodes: typeof res.requestedCodes === 'number' ? res.requestedCodes : codes.length,
      availableCodes: typeof res.availableCodes === 'number' ? res.availableCodes : undefined,
    }
  } catch (e: unknown) {
    engineError.value = errTextOf(e, '横截面因子计算失败')
  } finally {
    loading.value = false
  }
}

function onModeChange() {
  // 切换模式清掉上一次结果与错误，避免把上一模式的结果留在其他标签下
  report.value = null
  crossReport.value = null
  compareReport.value = null
  engineError.value = ''
}

function reset() {
  query.value = {
    code: '',
    codes: '',
    factor: 'momentum',
    count: 250,
    horizon: 5,
    window: 20,
    layers: 5,
  }
  report.value = null
  crossReport.value = null
  compareReport.value = null
  engineError.value = ''
}

// ==================== 在线因子库（持久化 + 运行历史） ====================
const libraryVisible = ref(false)
const libraryLoading = ref(false)
const libraryError = ref('')
const libraryFactors = ref<PersistedFactor[]>([])

const createFormVisible = ref(false)
const createSubmitting = ref(false)
const createFactorForm = ref({
  factorCode: '',
  factorName: '',
  factorType: 'MOMENTUM',
  version: '1.0',
  description: '',
  formulaJson: '',
})

const runDialogVisible = ref(false)
const runSubmitting = ref(false)
const runTarget = ref<PersistedFactor | null>(null)
const runForm = ref({ universe: '', startDate: '', endDate: '' })

const runsVisible = ref(false)
const runsLoading = ref(false)
const runsError = ref('')
const runsTarget = ref<PersistedFactor | null>(null)
const runsList = ref<FactorRunRecord[]>([])

const importVisible = ref(false)
const importSubmitting = ref(false)
const importForm = ref({ model: '', version: '', topN: 12 })
const importResult = ref<FactorImportResult | null>(null)
const importResultText = computed(() => {
  const r = importResult.value
  if (!r) return ''
  const created = (r.created || []).join('、') || '无'
  const skipped = (r.skipped || []).length ? `；跳过 ${r.skipped!.length} 个：${r.skipped!.join('；')}` : ''
  const unported = r.unportedCount != null ? `；引擎未迁移 ${r.unportedCount} 个` : ''
  return `模型 ${r.model || '—'}（版本 ${r.version ?? '—'}）扫描 ${r.scanned ?? 0} 个特征，新建 ${r.created?.length ?? 0} 个 draft：${created}${skipped}${unported}`
})

const fissionVisible = ref(false)
const fissionSubmitting = ref(false)
const fissionTarget = ref<PersistedFactor | null>(null)
const fissionForm = ref({ maxVariants: 40 })
const fissionResult = ref<FactorFissionResult | null>(null)
const fissionResultText = computed(() => {
  const r = fissionResult.value
  if (!r) return ''
  const created = (r.created || []).join('、') || '无'
  const skipped = (r.skipped || []).length ? `；跳过 ${r.skipped!.length} 个：${r.skipped!.join('；')}` : ''
  const warnings = (r.warnings || []).length ? `；提醒：${r.warnings!.join('；')}` : ''
  return `由 ${r.base || '—'} 裂变：引擎给出 ${r.variantCount ?? '—'} 个变体，新建 ${r.created?.length ?? 0} 个 draft：${created}${skipped}${warnings}`
})

function openImportDialog() {
  importForm.value = { model: '', version: '', topN: 12 }
  importVisible.value = true
}

async function submitImportModelFeatures() {
  const model = importForm.value.model.trim()
  if (!model) {
    ElMessage.error('请输入模型 ID')
    return
  }
  importSubmitting.value = true
  try {
    const res = await importModelFeatures(model, importForm.value.version.trim() || undefined, importForm.value.topN)
    importResult.value = unwrapApi<FactorImportResult>(res)
    ElMessage.success(`模型特征导入完成：新建 ${importResult.value?.created?.length ?? 0} 个 draft`)
    importVisible.value = false
    await loadLibrary()
  } catch (e: unknown) {
    ElMessage.error(errTextOf(e, '导入模型特征失败'))
  } finally {
    importSubmitting.value = false
  }
}

function openFissionDialog(factor: PersistedFactor) {
  fissionTarget.value = factor
  fissionForm.value = { maxVariants: 40 }
  fissionVisible.value = true
}

async function submitFission() {
  if (!fissionTarget.value?.id) return
  fissionSubmitting.value = true
  try {
    const res = await fissionFactor(fissionTarget.value.id, fissionForm.value.maxVariants)
    fissionResult.value = unwrapApi<FactorFissionResult>(res)
    ElMessage.success(`裂变完成：新建 ${fissionResult.value?.created?.length ?? 0} 个 draft`)
    fissionVisible.value = false
    await loadLibrary()
  } catch (e: unknown) {
    ElMessage.error(errTextOf(e, '因子裂变失败'))
  } finally {
    fissionSubmitting.value = false
  }
}

async function loadLibrary() {
  libraryLoading.value = true
  libraryError.value = ''
  try {
    const res = await listPersistedFactors()
    libraryFactors.value = unwrapApi<PersistedFactor[]>(res) || []
  } catch (e: unknown) {
    libraryFactors.value = []
    libraryError.value = errTextOf(e, '读取因子库失败')
  } finally {
    libraryLoading.value = false
  }
}

function openLibrary() {
  libraryVisible.value = true
  loadLibrary()
}

function resetCreateForm() {
  createFactorForm.value = {
    factorCode: '',
    factorName: '',
    factorType: 'MOMENTUM',
    version: '1.0',
    description: '',
    formulaJson: '',
  }
}

function openCreateFactor() {
  resetCreateForm()
  createFormVisible.value = true
}

async function submitCreateFactor() {
  const code = createFactorForm.value.factorCode.trim()
  if (!code) {
    ElMessage.error('请输入因子编码')
    return
  }
  const formulaJson = createFactorForm.value.formulaJson.trim()
  if (formulaJson) {
    try {
      JSON.parse(formulaJson)
    } catch {
      ElMessage.error('公式 JSON 格式不正确')
      return
    }
  }
  createSubmitting.value = true
  try {
    await createPersistedFactor({
      factorCode: code,
      factorName: createFactorForm.value.factorName.trim() || code,
      factorType: createFactorForm.value.factorType,
      version: createFactorForm.value.version.trim() || '1.0',
      description: createFactorForm.value.description.trim() || undefined,
      formulaJson: formulaJson || undefined,
    })
    ElMessage.success('因子已创建（draft）')
    createFormVisible.value = false
    await loadLibrary()
  } catch (e: unknown) {
    ElMessage.error(errTextOf(e, '创建因子失败'))
  } finally {
    createSubmitting.value = false
  }
}

function openRunDialog(factor: PersistedFactor) {
  runTarget.value = factor
  runForm.value = { universe: '', startDate: '', endDate: '' }
  runDialogVisible.value = true
}

async function submitFactorRun() {
  if (!runTarget.value?.id) return
  const universe = runForm.value.universe.trim()
  if (!universe) {
    ElMessage.error('请输入标的池（pool:... 或 index:...）')
    return
  }
  runSubmitting.value = true
  try {
    const res = await submitPersistedFactorRun(runTarget.value.id, {
      universe,
      startDate: runForm.value.startDate.trim() || undefined,
      endDate: runForm.value.endDate.trim() || undefined,
    })
    const run = unwrapApi<FactorRunRecord>(res)
    ElMessage.success(`运行已提交${run?.id ? `（#${run.id}）` : ''}，状态：${run?.status || 'QUEUED'}`)
    runDialogVisible.value = false
    await openRuns(runTarget.value)
  } catch (e: unknown) {
    ElMessage.error(errTextOf(e, '提交因子运行失败'))
  } finally {
    runSubmitting.value = false
  }
}

async function loadRuns() {
  if (!runsTarget.value?.id) return
  runsLoading.value = true
  runsError.value = ''
  try {
    const res = await listPersistedFactorRuns(runsTarget.value.id, 20)
    runsList.value = unwrapApi<FactorRunRecord[]>(res) || []
  } catch (e: unknown) {
    runsList.value = []
    runsError.value = errTextOf(e, '读取运行历史失败')
  } finally {
    runsLoading.value = false
  }
}

async function openRuns(factor: PersistedFactor) {
  runsTarget.value = factor
  runsVisible.value = true
  await loadRuns()
}

onMounted(loadFactors)
</script>

<style scoped>
.factor-page { padding: 16px; }
.factor-library-toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.factor-mode { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin: 12px 0; }
.factor-mode-hint { font-size: var(--kk-font-size-sm, 12px); color: var(--kk-text-tertiary); }
.factor-alert { margin: 12px 0; }
.factor-body { margin-top: 12px; display: grid; gap: 12px; }
.factor-card { border-radius: var(--kk-radius-md, 8px); }
.factor-card-title { font-weight: 600; }
.factor-metrics { display: flex; flex-wrap: wrap; gap: 24px; padding: 8px 0; }
.factor-metric { display: flex; flex-direction: column; gap: 4px; }
.factor-metric-label { font-size: var(--kk-font-size-sm, 12px); color: var(--kk-text-tertiary); }
.factor-metric-value { font-size: var(--kk-font-size-lg, 18px); font-weight: 600; color: var(--kk-text-primary); }
.factor-note { margin: 8px 0 0; font-size: var(--kk-font-size-sm, 12px); color: var(--kk-text-tertiary); }
.factor-error {
  padding: 10px 12px;
  border-radius: var(--kk-radius-xs);
  background: var(--kk-warning-bg);
  color: var(--kk-color-warning);
  font-size: var(--kk-font-size-sm, 12px);
}
</style>
