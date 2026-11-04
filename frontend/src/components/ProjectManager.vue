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

function statusLabel(s: string): string {
  const map: Record<string, string> = {
    running: '运行中', stopped: '已停止', error: '异常',
    idle: '空闲', pending: '启动中', finished: '已退出',
  }
  return map[s] || s
}

function statusTagType(s: string): string {
  const map: Record<string, string> = {
    running: 'success', stopped: 'info', error: 'danger',
    idle: 'info', pending: 'warning', finished: 'info',
  }
  return map[s] || 'info'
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
        <!-- 卡片头部 -->
        <div class="card-header">
          <div class="card-title">
            <h3>{{ p.name }}</h3>
            <span class="card-path">{{ p.path }}</span>
          </div>
          <div class="card-actions">
            <el-button size="small" @click="handleStartAll(p)" :disabled="actionLoading">全部启动</el-button>
            <el-button size="small" type="danger" @click="handleStopAll(p)" :disabled="actionLoading">全部停止</el-button>
          </div>
        </div>

        <!-- 端口信息 -->
        <div class="port-info">
          <span class="port-tag" v-if="p.frontend_dev_port">前端: {{ p.frontend_dev_port }}</span>
          <span class="port-tag" v-if="p.backend_dev_http_port">后端 HTTP: {{ p.backend_dev_http_port }}</span>
          <span class="port-tag" v-if="p.backend_dev_ws_port">后端 WS: {{ p.backend_dev_ws_port }}</span>
        </div>

        <!-- 前端部分 -->
        <div class="sub-section">
          <div class="sub-header">
            <span class="sub-label">Frontend</span>
            <el-tag :type="statusTagType(p.frontend_status)" size="small" round>
              {{ statusLabel(p.frontend_status) }}
            </el-tag>
            <span v-if="p.frontend_pid" class="pid-info">PID: {{ p.frontend_pid }}</span>
          </div>
          <div class="sub-actions">
            <el-button
              v-if="p.frontend_status !== 'running'"
              size="small" type="success"
              @click="handleStartFrontend(p)" :disabled="actionLoading"
            >启动</el-button>
            <el-button
              v-else
              size="small" type="danger"
              @click="handleStopFrontend(p)" :disabled="actionLoading"
            >停止</el-button>
            <el-button
              v-if="p.frontend_dev_port"
              size="small" type="primary"
              @click="handleOpenPage(p)"
            >打开</el-button>
            <el-button size="small" type="info" @click="emit('view-log', p, 'frontend')">日志</el-button>
          </div>
        </div>

        <!-- 后端部分 -->
        <div class="sub-section">
          <div class="sub-header">
            <span class="sub-label">Backend</span>
            <el-tag :type="statusTagType(p.backend_status)" size="small" round>
              {{ statusLabel(p.backend_status) }}
            </el-tag>
            <span v-if="p.backend_pid" class="pid-info">PID: {{ p.backend_pid }}</span>
          </div>
          <div class="sub-actions">
            <el-button
              v-if="p.backend_status !== 'running'"
              size="small" type="success"
              @click="handleStartBackend(p)" :disabled="actionLoading"
            >启动</el-button>
            <el-button
              v-else
              size="small" type="danger"
              @click="handleStopBackend(p)" :disabled="actionLoading"
            >停止</el-button>
            <el-button size="small" type="info" @click="emit('view-log', p, 'backend')">日志</el-button>
          </div>
        </div>

        <!-- 底部操作 -->
        <div class="card-footer">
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
  grid-template-columns: repeat(auto-fill, minmax(480px, 1fr));
  gap: 20px;
}

.project-card {
  background: white;
  border-radius: 12px;
  padding: 20px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
  border: 1px solid #e2e8f0;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 12px;
}

.card-title h3 {
  margin: 0 0 4px 0;
  font-size: 17px;
  color: #1e293b;
  font-weight: 600;
}

.card-path {
  font-size: 12px;
  color: #94a3b8;
  word-break: break-all;
}

.card-actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}

.port-info {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.port-tag {
  display: inline-block;
  padding: 2px 10px;
  border-radius: 10px;
  font-size: 12px;
  font-weight: 500;
  background: #eff6ff;
  color: #3b82f6;
  border: 1px solid #bfdbfe;
}

.sub-section {
  background: #f8fafc;
  border-radius: 8px;
  padding: 12px;
  margin-bottom: 10px;
}

.sub-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.sub-label {
  font-size: 13px;
  font-weight: 600;
  color: #475569;
}

.pid-info {
  font-size: 12px;
  color: #94a3b8;
  margin-left: auto;
}

.sub-actions {
  display: flex;
  gap: 6px;
}

.card-footer {
  display: flex;
  gap: 6px;
  margin-top: 12px;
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
