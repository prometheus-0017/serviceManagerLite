<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import type { Service } from '../types'
import {
  fetchServices,
  deleteService,
  startService,
  stopService,
  restartService,
  openWorkingDir,
} from '../api'

const emit = defineEmits<{
  (e: 'edit', service: Service): void
  (e: 'view-log', service: Service): void
  (e: 'refresh'): void
}>()

const props = defineProps<{
  services: Service[]
}>()

const loading = ref(false)

async function handleStart(svc: Service) {
  loading.value = true
  try {
    await startService(svc.id)
    emit('refresh')
  } catch (e) {
    console.error(e)
  } finally {
    loading.value = false
  }
}

async function handleStop(svc: Service) {
  loading.value = true
  try {
    await stopService(svc.id)
    emit('refresh')
  } catch (e) {
    console.error(e)
  } finally {
    loading.value = false
  }
}

async function handleRestart(svc: Service) {
  loading.value = true
  try {
    await restartService(svc.id)
    emit('refresh')
  } catch (e) {
    console.error(e)
  } finally {
    loading.value = false
  }
}

async function handleOpenDir(svc: Service) {
  try {
    await openWorkingDir(svc.id)
  } catch (e: any) {
    const msg = e?.response?.data?.error || '打开失败'
    alert(msg)
  }
}

async function handleDelete(svc: Service) {
  if (!confirm(`确定删除服务 "${svc.name}" 吗？`)) return
  loading.value = true
  try {
    await deleteService(svc.id)
    emit('refresh')
  } catch (e) {
    console.error(e)
  } finally {
    loading.value = false
  }
}

function statusLabel(status: string): string {
  const map: Record<string, string> = {
    running: '运行中',
    stopped: '已停止',
    error: '异常',
    external: '外部占用',
  }
  return map[status] || status
}
</script>

<template>
  <div class="service-list">
    <table v-if="services.length > 0">
      <thead>
        <tr>
          <th>名称</th>
          <th>分类</th>
          <th>状态</th>
          <th>端口</th>
          <th>PID</th>
          <th>用户</th>
          <th>命令</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="svc in services" :key="svc.id">
          <td class="name-cell">{{ svc.name }}</td>
          <td>
            <span v-if="svc.categories && svc.categories.length" class="cat-list">
              <span v-for="cat in svc.categories" :key="cat" class="cat-tag">{{ cat }}</span>
            </span>
            <span v-else class="cat-empty">-</span>
          </td>
          <td>
            <span :class="['status-badge', `status-${svc.status}`]">
              {{ statusLabel(svc.status) }}
            </span>
          </td>
          <td class="port-cell">{{ svc.port || '-' }}</td>
          <td class="pid-cell">{{ svc.pid || '-' }}</td>
          <td class="user-cell">{{ svc.username || '-' }}</td>
          <td class="cmd-cell" :title="svc.command">{{ svc.command }}</td>
          <td class="actions-cell">
            <button
              v-if="svc.status !== 'running'"
              class="btn btn-start"
              @click="handleStart(svc)"
              :disabled="loading"
            >启动</button>
            <button
              v-if="svc.status === 'running'"
              class="btn btn-stop"
              @click="handleStop(svc)"
              :disabled="loading"
            >停止</button>
            <button
              class="btn btn-restart"
              @click="handleRestart(svc)"
              :disabled="loading || svc.status === 'external'"
            >重启</button>
            <button
              class="btn btn-edit"
              @click="emit('edit', svc)"
            >编辑</button>
            <button
              class="btn btn-dir"
              @click="handleOpenDir(svc)"
              :disabled="!svc.working_dir"
            >目录</button>
            <button
              class="btn btn-log"
              @click="emit('view-log', svc)"
              :disabled="svc.status === 'external'"
            >日志</button>
            <button
              class="btn btn-delete"
              @click="handleDelete(svc)"
              :disabled="loading"
            >删除</button>
          </td>
        </tr>
      </tbody>
    </table>
    <div v-else class="empty">
      暂无服务，点击右上角"添加服务"按钮创建
    </div>
  </div>
</template>

<style scoped>
.service-list {
  width: 100%;
}

table {
  width: 100%;
  border-collapse: collapse;
}

thead th {
  text-align: left;
  padding: 10px 12px;
  border-bottom: 2px solid #e2e8f0;
  color: #64748b;
  font-size: 13px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

tbody td {
  padding: 12px;
  border-bottom: 1px solid #f1f5f9;
  vertical-align: middle;
}

tbody tr:hover {
  background: #f8fafc;
}

.name-cell {
  font-weight: 500;
  color: #1e293b;
}

.pid-cell {
  font-family: monospace;
  color: #64748b;
}

.port-cell {
  font-family: monospace;
  color: #64748b;
}

.user-cell {
  font-family: monospace;
  color: #475569;
  font-size: 13px;
}

.cmd-cell {
  max-width: 200px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: monospace;
  font-size: 13px;
  color: #475569;
}

.cat-list {
  display: inline-flex;
  gap: 4px;
  flex-wrap: wrap;
}

.cat-tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 11px;
  font-weight: 600;
  background: #ede9fe;
  color: #6d28d9;
}

.cat-empty {
  color: #94a3b8;
}

.status-badge {
  display: inline-block;
  padding: 3px 10px;
  border-radius: 12px;
  font-size: 12px;
  font-weight: 600;
}

.status-running {
  background: #dcfce7;
  color: #166534;
}

.status-stopped {
  background: #f1f5f9;
  color: #64748b;
}

.status-error {
  background: #fee2e2;
  color: #991b1b;
}

.status-external {
  background: #fef3c7;
  color: #92400e;
}

.actions-cell {
  white-space: nowrap;
}

.btn {
  padding: 4px 10px;
  border: none;
  border-radius: 4px;
  font-size: 12px;
  cursor: pointer;
  margin-right: 4px;
  transition: opacity 0.15s;
}

.btn:hover {
  opacity: 0.85;
}

.btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn-start {
  background: #22c55e;
  color: white;
}

.btn-stop {
  background: #ef4444;
  color: white;
}

.btn-restart {
  background: #f59e0b;
  color: white;
}

.btn-edit {
  background: #3b82f6;
  color: white;
}

.btn-dir {
  background: #06b6d4;
  color: white;
}

.btn-log {
  background: #8b5cf6;
  color: white;
}

.btn-delete {
  background: #e2e8f0;
  color: #64748b;
}

.empty {
  text-align: center;
  padding: 60px 20px;
  color: #94a3b8;
  font-size: 15px;
}
</style>
