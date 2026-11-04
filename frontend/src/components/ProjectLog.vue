<script setup lang="ts">
import { ref, watch, onMounted, onUnmounted, nextTick } from 'vue'
import type { Project } from '../types'
import { fetchProjectFrontendLogs, fetchProjectBackendLogs } from '../api'

const props = defineProps<{
  visible: boolean
  project: Project | null
  initialTarget: 'frontend' | 'backend'
}>()

const emit = defineEmits<{
  (e: 'close'): void
}>()

const activeTab = ref<'frontend' | 'backend'>('frontend')
const logContent = ref('')
const loading = ref(false)
let pollTimer: ReturnType<typeof setInterval> | null = null

async function loadLogs() {
  if (!props.project) return
  loading.value = true
  try {
    if (activeTab.value === 'frontend') {
      logContent.value = await fetchProjectFrontendLogs(props.project.id)
    } else {
      logContent.value = await fetchProjectBackendLogs(props.project.id)
    }
    await nextTick()
    scrollToEnd()
  } catch (e) {
    console.error('加载日志失败:', e)
  } finally {
    loading.value = false
  }
}

function scrollToEnd() {
  const el = document.querySelector('.log-content pre')
  if (el) el.scrollTop = el.scrollHeight
}

function switchTab(tab: 'frontend' | 'backend') {
  activeTab.value = tab
  loadLogs()
}

watch(() => props.visible, (val) => {
  if (val) {
    activeTab.value = props.initialTarget || 'frontend'
    loadLogs()
    pollTimer = setInterval(loadLogs, 3000)
  } else {
    if (pollTimer) {
      clearInterval(pollTimer)
      pollTimer = null
    }
    logContent.value = ''
  }
})

onMounted(() => {
  if (props.visible) {
    loadLogs()
    pollTimer = setInterval(loadLogs, 3000)
  }
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
})
</script>

<template>
  <el-dialog
    :model-value="visible"
    :title="project ? `${project.name} - 日志` : '日志'"
    width="80%"
    top="5vh"
    @close="emit('close')"
  >
    <div class="log-tabs">
      <button
        :class="['log-tab', { active: activeTab === 'frontend' }]"
        @click="switchTab('frontend')"
      >Frontend</button>
      <button
        :class="['log-tab', { active: activeTab === 'backend' }]"
        @click="switchTab('backend')"
      >Backend</button>
      <span v-if="loading" class="loading-indicator">加载中...</span>
    </div>
    <div class="log-content">
      <pre>{{ logContent || '暂无日志' }}</pre>
    </div>
  </el-dialog>
</template>

<style scoped>
.log-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-bottom: 12px;
  border-bottom: 1px solid #e2e8f0;
  padding-bottom: 8px;
}

.log-tab {
  padding: 6px 16px;
  border: none;
  border-radius: 6px;
  background: #f1f5f9;
  color: #475569;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}

.log-tab:hover {
  background: #e2e8f0;
}

.log-tab.active {
  background: #3b82f6;
  color: white;
}

.loading-indicator {
  margin-left: auto;
  font-size: 12px;
  color: #94a3b8;
}

.log-content {
  background: #1e293b;
  border-radius: 8px;
  padding: 16px;
  max-height: 60vh;
  overflow: auto;
}

.log-content pre {
  margin: 0;
  color: #e2e8f0;
  font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
  font-size: 13px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
