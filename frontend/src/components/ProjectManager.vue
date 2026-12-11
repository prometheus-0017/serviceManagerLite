<script setup lang="ts">
import { ref } from 'vue'
import type { Project } from '../types'
import {
  startProjectFrontend,
  stopProjectFrontend,
  startProjectBackend,
  stopProjectBackend,
  startProjectAll,
  stopProjectAll,
  openProjectDir,
  openProjectPage,
  deleteProject,
} from '../api'

const emit = defineEmits<{
  (e: 'edit', project: Project): void
  (e: 'view-log', project: Project, target: 'frontend' | 'backend'): void
  (e: 'refresh'): void
}>()
const props = defineProps<{ projects: Project[] }>()

const actionLoading = ref(false)
const expandedCards = ref<Set<string>>(new Set())

function toggleCard(projectId: string) {
  if (expandedCards.value.has(projectId)) {
    expandedCards.value.delete(projectId)
  } else {
    expandedCards.value.add(projectId)
  }
}

function isCardExpanded(projectId: string): boolean {
  return expandedCards.value.has(projectId)
}

function getProjectStatus(p: Project): { label: string; type: string } {
  // running/pending: 本应用拉起；external: 端口被外部进程占用，同样视为在运行
  const activeStates = ['running', 'pending', 'external']
  const frontendRunning = activeStates.includes(p.frontend_status)
  const backendRunning = activeStates.includes(p.backend_status)
  
  if (!frontendRunning && !backendRunning) {
    return { label: '未启动', type: 'info' }
  } else if (frontendRunning && backendRunning) {
    return { label: '已启动', type: 'success' }
  } else if (!frontendRunning && backendRunning) {
    return { label: '前端掉线', type: 'warning' }
  } else {
    return { label: '后端掉线', type: 'warning' }
  }
}

async function handleStartFrontend(p: Project) {
  actionLoading.value = true
  try { await startProjectFrontend(p.id); emit('refresh') } catch (e) { console.error(e) } finally { actionLoading.value = false }
}

async function handleStopFrontend(p: Project) {
  actionLoading.value = true
  try { await stopProjectFrontend(p.id); emit('refresh') } catch (e) { console.error(e) } finally { actionLoading.value = false }
}

async function handleStartBackend(p: Project) {
  actionLoading.value = true
  try { await startProjectBackend(p.id); emit('refresh') } catch (e) { console.error(e) } finally { actionLoading.value = false }
}

async function handleStopBackend(p: Project) {
  actionLoading.value = true
  try { await stopProjectBackend(p.id); emit('refresh') } catch (e) { console.error(e) } finally { actionLoading.value = false }
}

async function handleStartAll(p: Project) {
  actionLoading.value = true
  try { await startProjectAll(p.id); emit('refresh') } catch (e) { console.error(e) } finally { actionLoading.value = false }
}

async function handleStopAll(p: Project) {
  actionLoading.value = true
  try { await stopProjectAll(p.id); emit('refresh') } catch (e) { console.error(e) } finally { actionLoading.value = false }
}

async function handleOpenDir(p: Project) {
  try { await openProjectDir(p.id) } catch (e: any) { alert(e?.response?.data?.error || '打开失败') }
}

async function handleOpenPage(p: Project) {
  try {
    const result = await openProjectPage(p.id)
    console.log('已打开:', result.url)
  } catch (e: any) {
    alert(e?.response?.data?.error || '打开页面失败')
  }
}

async function handleDelete(p: Project) {
  if (!confirm(`确定删除项目 "${p.name}" 吗？`)) return
  actionLoading.value = true
  try { await deleteProject(p.id); emit('refresh') } catch (e) { console.error(e) } finally { actionLoading.value = false }
}
</script>

<template>
  <div class="project-manager">
    <div v-if="projects.length === 0" class="empty">暂无项目，点击右上角"添加项目"按钮创建</div>

    <div v-else class="project-grid">
      <div v-for="p in projects" :key="p.id" class="project-card">
        <!-- 卡片头部：名称 + 状态 + 详细信息按钮 -->
        <div class="card-header">
          <div class="card-title-section">
            <h3 class="project-name">{{ p.name }}</h3>
            <el-tag :type="getProjectStatus(p).type" size="small" round>
              {{ getProjectStatus(p).label }}
            </el-tag>
          </div>
          <el-button size="small" @click="toggleCard(p.id)" type="info" plain>
            {{ isCardExpanded(p.id) ? '收起信息' : '详细信息' }}
          </el-button>
        </div>

        <!-- 展开的详细信息 -->
        <div v-if="isCardExpanded(p.id)" class="card-details">
          <!-- 地址和端口信息 -->
          <div class="detail-section">
            <div class="detail-row">
              <span class="detail-label">项目路径:</span>
              <span class="detail-value path-value">{{ p.path }}</span>
            </div>
            <div class="detail-row" v-if="p.frontend_dev_port">
              <span class="detail-label">前端端口:</span>
              <span class="detail-value">{{ p.frontend_dev_port }}</span>
            </div>
            <div class="detail-row" v-if="p.backend_dev_http_port">
              <span class="detail-label">后端 HTTP 端口:</span>
              <span class="detail-value">{{ p.backend_dev_http_port }}</span>
            </div>
            <div class="detail-row" v-if="p.backend_dev_ws_port">
              <span class="detail-label">后端 WS 端口:</span>
              <span class="detail-value">{{ p.backend_dev_ws_port }}</span>
            </div>
          </div>

          <!-- 日志按钮 -->
          <div class="detail-actions">
            <el-button size="small" type="info" @click="emit('view-log', p, 'frontend')">前端日志</el-button>
            <el-button size="small" type="info" @click="emit('view-log', p, 'backend')">后端日志</el-button>
          </div>
        </div>

        <!-- 底部操作按钮 -->
        <div class="card-footer">
          <el-button size="small" type="success" @click="handleStartAll(p)" :disabled="actionLoading">恢复启动</el-button>
          <el-button size="small" type="danger" @click="handleStopAll(p)" :disabled="actionLoading">停止</el-button>
          <el-button size="small" type="primary" @click="emit('edit', p)">编辑</el-button>
          <el-button size="small" @click="handleOpenDir(p)">目录</el-button>
          <el-button size="small" type="success" @click="handleOpenPage(p)" :disabled="!p.frontend_dev_port">页面</el-button>
          <el-button size="small" type="danger" @click="handleDelete(p)" :disabled="actionLoading">删除</el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.project-manager {
  width: 100%;
}

.project-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(400px, 1fr));
  gap: 16px;
}

.project-card {
  background: white;
  border-radius: 10px;
  padding: 16px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
  border: 1px solid #e2e8f0;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.card-title-section {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1;
}

.project-name {
  margin: 0;
  font-size: 16px;
  color: #1e293b;
  font-weight: 600;
}

.card-details {
  background: #f8fafc;
  border-radius: 8px;
  padding: 14px;
  margin-bottom: 12px;
  border: 1px solid #e2e8f0;
}

.detail-section {
  margin-bottom: 12px;
}

.detail-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  font-size: 13px;
}

.detail-row:last-child {
  margin-bottom: 0;
}

.detail-label {
  color: #64748b;
  font-weight: 500;
  min-width: 110px;
}

.detail-value {
  color: #1e293b;
  word-break: break-all;
}

.path-value {
  font-size: 12px;
  color: #64748b;
}

.detail-actions {
  display: flex;
  gap: 8px;
}

.card-footer {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  padding-top: 12px;
  border-top: 1px solid #f1f5f9;
}

.empty {
  text-align: center;
  padding: 60px 20px;
  color: #94a3b8;
  font-size: 15px;
}
</style>
