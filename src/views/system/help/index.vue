<template>
  <div class="help-page">
    <!-- 左侧导航 -->
    <div class="help-sidebar">
      <div class="help-search">
        <el-input
          v-model="searchQuery"
          placeholder="搜索文档..."
          :prefix-icon="Search"
          clearable
          size="default"
          :aria-label="'搜索文档'"
          @input="handleSearch"
        />
      </div>
      <el-scrollbar class="help-tree-scroll">
        <el-tree
          ref="treeRef"
          :data="filteredTreeData"
          :props="treeProps"
          node-key="id"
          highlight-current
          default-expand-all
          @node-click="handleNodeClick"
        >
          <template #default="{ node, data }">
            <span class="tree-node-label" :class="{ 'is-category': data.isCategory }">
              <el-icon v-if="data.isCategory" size="14" aria-hidden="true"><FolderOpened /></el-icon>
              <el-icon v-else size="14" aria-hidden="true"><Document /></el-icon>
              {{ node.label }}
            </span>
          </template>
        </el-tree>
      </el-scrollbar>
    </div>

    <!-- 主内容区 -->
    <div class="help-content">
      <el-scrollbar class="content-scroll">
        <div class="content-wrapper" v-loading="loading">
          <div class="content-header">
            <h1>{{ currentDoc?.title || '功能说明' }}</h1>
            <el-breadcrumb separator="/">
              <el-breadcrumb-item :to="{ path: '/system/help' }">功能说明</el-breadcrumb-item>
              <el-breadcrumb-item v-if="currentDoc">{{ currentDoc.category }}</el-breadcrumb-item>
              <el-breadcrumb-item v-if="currentDoc">{{ currentDoc.title }}</el-breadcrumb-item>
            </el-breadcrumb>
          </div>
          <div
            class="markdown-body"
            v-html="renderedContent"
            @click="handleContentClick"
          ></div>
        </div>
      </el-scrollbar>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Search, FolderOpened, Document } from '@element-plus/icons-vue'
import DOMPurify from 'dompurify'

interface DocItem {
  id: string
  title: string
  file: string
  category: string
  order: number
  keywords: string[]
}

interface TreeNode {
  id: string
  label: string
  isCategory: boolean
  children?: TreeNode[]
  doc?: DocItem
}

const route = useRoute()
const router = useRouter()
const treeRef = ref()

const searchQuery = ref('')
const loading = ref(false)
const docList = ref<DocItem[]>([])
const currentDoc = ref<DocItem | null>(null)
const rawContent = ref('')
const treeProps = { label: 'label', children: 'children' }

const treeData = computed<TreeNode[]>(() => {
  const categories = [...new Set(docList.value.map(d => d.category))]
  return categories.map(cat => {
    const docs = docList.value
      .filter(d => d.category === cat)
      .sort((a, b) => a.order - b.order)
    return {
      id: `cat-${cat}`,
      label: cat,
      isCategory: true,
      children: docs.map(d => ({
        id: d.id,
        label: d.title,
        isCategory: false,
        doc: d
      }))
    }
  })
})

const filteredTreeData = computed<TreeNode[]>(() => {
  if (!searchQuery.value.trim()) return treeData.value
  const q = searchQuery.value.toLowerCase()
  return treeData.value
    .map(cat => {
      const children = (cat.children || []).filter(node => {
        if (!node.doc) return false
        return (
          node.label.toLowerCase().includes(q) ||
          node.doc.keywords.some(k => k.toLowerCase().includes(q)) ||
          node.doc.category.toLowerCase().includes(q)
        )
      })
      return { ...cat, children }
    })
    .filter(cat => cat.children && cat.children.length > 0)
})

const renderedContent = computed(() => {
  if (!rawContent.value) return '<p class="empty-hint">请从左侧选择文档查看</p>'
  const html = renderMarkdown(rawContent.value)
  return DOMPurify.sanitize(html, {
    ADD_TAGS: ['table', 'thead', 'tbody', 'tr', 'th', 'td', 'pre', 'code', 'blockquote'],
    ADD_ATTR: ['class']
  })
})

function renderMarkdown(md: string): string {
  return md
    .replace(/^### (.*$)/gim, '<h3>$1</h3>')
    .replace(/^## (.*$)/gim, '<h2>$1</h2>')
    .replace(/^# (.*$)/gim, '<h1>$1</h1>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\[(.+?)\]\((.+?)\)/g, '<a href="$2">$1</a>')
    .replace(/^> (.*$)/gim, '<blockquote>$1</blockquote>')
    .replace(/^---$/gim, '<hr/>')
    .replace(/\n\n/g, '</p><p>')
    .replace(/^(?!<[hH1-6]|<ul|<ol|<pre|<block|<hr|<tab)(.+)$/gim, '<p>$1</p>')
    .replace(/\|(.+)\|/g, (match) => {
      const cells = match.split('|').filter(c => c.trim())
      if (cells.length === 0) return match
      const isSeparator = cells.every(c => /^[-:\s]+$/.test(c.trim()))
      if (isSeparator) return ''
      const tag = 'td'
      return `<tr>${cells.map(c => `<${tag}>${c.trim()}</${tag}>`).join('')}</tr>`
    })
    .replace(/(<tr>.*?<\/tr>)/gs, '<table><tbody>$1</tbody></table>')
    .replace(/```(\w*)\n([\s\S]*?)```/g, '<pre><code>$2</code></pre>')
}

async function loadDocList() {
  try {
    const resp = await fetch('/docs/user-guide/index.json')
    if (!resp.ok) throw new Error('Failed to load doc index')
    docList.value = await resp.json()
  } catch (e) {
    console.error('Failed to load document index:', e)
  }
}

async function loadDoc(doc: DocItem) {
  loading.value = true
  try {
    const resp = await fetch(`/docs/user-guide/${doc.file}`)
    if (!resp.ok) throw new Error(`Failed to load ${doc.file}`)
    rawContent.value = await resp.text()
    currentDoc.value = doc
  } catch (e) {
    console.error('Failed to load document:', e)
    rawContent.value = '## 文档加载失败\n\n请检查文档文件是否存在。'
  } finally {
    loading.value = false
  }
}

function handleNodeClick(data: TreeNode) {
  if (data.isCategory || !data.doc) return
  router.replace({ path: '/system/help', query: { doc: data.doc.id } })
  loadDoc(data.doc)
}

function handleSearch() {
  if (!searchQuery.value.trim()) return
  const first = filteredTreeData.value[0]?.children?.[0]
  if (first?.doc) {
    handleNodeClick(first)
  }
}

function handleContentClick(e: MouseEvent) {
  const target = (e.target as HTMLElement)?.closest('a')
  if (!target) return
  const href = target.getAttribute('href')
  if (!href) return
  if (href.startsWith('/') && !href.startsWith('//')) {
    e.preventDefault()
    router.push(href)
  }
}

watch(() => route.query.doc, (docId) => {
  if (docId && typeof docId === 'string') {
    const doc = docList.value.find(d => d.id === docId)
    if (doc) {
      loadDoc(doc)
      nextTick(() => treeRef.value?.setCurrentKey(docId))
    }
  }
})

import { nextTick } from 'vue'

onMounted(async () => {
  await loadDocList()
  const docId = route.query.doc as string
  const firstDoc = docList.value[0]
  const targetDoc = docId
    ? docList.value.find(d => d.id === docId) || firstDoc
    : firstDoc
  if (targetDoc) {
    await loadDoc(targetDoc)
    nextTick(() => treeRef.value?.setCurrentKey(targetDoc.id))
  }
})
</script>

<style scoped>
.help-page {
  display: flex;
  height: calc(100vh - 84px);
  background: var(--el-bg-color);
}

.help-sidebar {
  width: 260px;
  flex-shrink: 0;
  border-right: 1px solid var(--el-border-color);
  display: flex;
  flex-direction: column;
  background: var(--el-bg-color-page);
}

.help-search {
  padding: 16px 12px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.help-tree-scroll {
  flex: 1;
  overflow: hidden;
}

.tree-node-label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--kk-font-size-base);
}

.tree-node-label.is-category {
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.help-content {
  flex: 1;
  overflow: hidden;
}

.content-scroll {
  height: 100%;
}

.content-wrapper {
  max-width: 900px;
  margin: 0 auto;
  padding: 32px 48px;
}

.content-header {
  margin-bottom: 24px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.content-header h1 {
  font-size: var(--kk-font-size-display-sm);
  font-weight: 700;
  margin: 0 0 12px 0;
  color: var(--el-text-color-primary);
}

.empty-hint {
  color: var(--el-text-color-secondary);
  text-align: center;
  padding: 60px 0;
}

:deep(.markdown-body) {
  font-size: var(--kk-font-size-md);
  line-height: 1.8;
  color: var(--el-text-color-primary);
}

:deep(.markdown-body h1) {
  font-size: var(--kk-font-size-xxl);
  font-weight: 700;
  margin: 28px 0 16px;
  padding-bottom: 8px;
  border-bottom: 2px solid var(--el-border-color-lighter);
}

:deep(.markdown-body h2) {
  font-size: var(--kk-font-size-title);
  font-weight: 600;
  margin: 24px 0 12px;
}

:deep(.markdown-body h3) {
  font-size: var(--kk-font-size-xl-plus);
  font-weight: 600;
  margin: 20px 0 8px;
}

:deep(.markdown-body p) {
  margin: 12px 0;
}

:deep(.markdown-body strong) {
  font-weight: 700;
}

:deep(.markdown-body code) {
  background: var(--el-fill-color-light);
  padding: 2px 6px;
  border-radius: var(--kk-radius-xs);
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: var(--kk-font-size-body);
}

:deep(.markdown-body pre) {
  background: var(--el-fill-color-darker);
  color: var(--kk-text-primary);
  padding: 16px;
  border-radius: var(--kk-radius-sm);
  overflow-x: auto;
  margin: 16px 0;
}

:deep(.markdown-body pre code) {
  background: none;
  padding: 0;
  color: inherit;
  font-size: var(--kk-font-size-body);
}

:deep(.markdown-body blockquote) {
  border-left: 4px solid var(--el-color-primary);
  padding: 8px 16px;
  margin: 16px 0;
  background: var(--el-color-primary-light-9);
  color: var(--el-text-color-secondary);
}

:deep(.markdown-body table) {
  width: 100%;
  border-collapse: collapse;
  margin: 16px 0;
  font-size: var(--kk-font-size-base);
}

:deep(.markdown-body th),
:deep(.markdown-body td) {
  border: 1px solid var(--el-border-color);
  padding: 8px 12px;
  text-align: left;
}

:deep(.markdown-body th) {
  background: var(--el-fill-color-light);
  font-weight: 600;
}

:deep(.markdown-body tr:hover td) {
  background: var(--el-fill-color-lighter);
}

:deep(.markdown-body hr) {
  border: none;
  border-top: 1px solid var(--el-border-color);
  margin: 24px 0;
}

:deep(.markdown-body a) {
  color: var(--el-color-primary);
  text-decoration: none;
}

:deep(.markdown-body a:hover) {
  text-decoration: underline;
}

@media (max-width: 768px) {
  .help-sidebar {
    width: 200px;
  }
  .content-wrapper {
    padding: 16px 20px;
  }
}
</style>