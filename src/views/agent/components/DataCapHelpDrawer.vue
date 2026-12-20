<!-- 数据能力说明抽屉（B3-4-3a）：静态只读文案，open 由父层 v-model 控制。 -->
<script setup lang="ts">
import { DATA_CAPABILITY_HELP } from '@/constants/data-capability-help'

defineProps<{ open: boolean }>()

const emit = defineEmits<{ (e: 'update:open', v: boolean): void }>()
</script>

<template>
  <el-drawer
    :model-value="open"
    title="数据能力说明"
    size="420px"
    append-to-body
    @update:model-value="(v) => emit('update:open', v)"
  >
    <div class="dc-help">
      <section v-for="sec in DATA_CAPABILITY_HELP" :key="sec.title">
        <h4>{{ sec.title }}</h4>
        <p v-for="p in sec.paragraphs" :key="p">{{ p }}</p>
        <ul v-if="sec.bullets?.length">
          <li v-for="b in sec.bullets" :key="b">{{ b }}</li>
        </ul>
      </section>
    </div>
  </el-drawer>
</template>

<style scoped lang="scss">
.dc-help {
  font-size: var(--kk-font-size-body);
  line-height: 1.7;
  color: var(--kk-text-secondary);

  section + section {
    margin-top: 18px;
  }

  h4 {
    margin: 0 0 6px;
    font-size: var(--kk-font-size-body);
    color: var(--kk-text-primary);
  }

  p {
    margin: 0 0 8px;
  }

  ul {
    margin: 0;
    padding-left: 18px;
  }

  li {
    margin-bottom: 4px;
  }
}
</style>
