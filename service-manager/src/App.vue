<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import type { Service, ServiceForm as ServiceFormData } from './types'
import { fetchServices, createService, updateService, restartStoppedServices, restartAllServices } from './api'
import ServiceList from './components/ServiceList.vue'
import ServiceForm from './components/ServiceForm.vue'
import ServiceLog from './components/ServiceLog.vue'

const services = ref<Service[]>([])
const formVisible = ref(false)
const logVisible = ref(false)
const editingService = ref<Service | null>(null)
const viewingService = ref<Service | null>(null)
const bulkLoading = ref(false)
let pollTimer: ReturnType<typeof setInterval> | null = null

async function loadServices() {
  try {
    services.value = await fetchServices()
  } catch (e) {
    console.error('加载服务列表失败:', e)
  }
}

function openCreateForm() {
  editingService.value = null
  formVisible.value = true
}

function openEditForm(svc: Service) {
  editingService.value = svc
  formVisible.value = true
}

function openLogViewer(svc: Service) {
  viewingService.value = svc
  logVisible.value = true
}

async function handleSave(form: ServiceFormData) {
  try {
    if (editingService.value) {
      await updateService(editingService.value.id, form)
    } else {
      await createService(form)
    }
    formVisible.value = false
    await loadServices()
  } catch (e) {
    console.error(e)
  }
}

async function handleRestartStopped() {
  bulkLoading.value = true
  try {
    await restartStoppedServices()
    await loadServices()
  } catch (e) {
    console.error('启动未运行服务失败:', e)
  } finally {
    bulkLoading.value = false
  }
}

async function handleRestartAll() {
  bulkLoading.value = true
  try {
    await restartAllServices()
    await loadServices()
  } catch (e) {
    console.error('重启全部服务失败:', e)
  } finally {
    bulkLoading.value = false
  }
}

onMounted(() => {
  loadServices()
  // 每 3 秒轮询刷新状态
  pollTimer = setInterval(loadServices, 3000)
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
})
</script>

<template>
  <div class="app">
    <header class="app-header">
      <div class="header-left">
        <h1>服务管理器</h1>
        <span class="subtitle">Service Manager</span>
      </div>
      <div class="header-actions">
        <button class="btn-bulk btn-bulk-warn" @click="handleRestartStopped" :disabled="bulkLoading">
          启动未运行
        </button>
        <button class="btn-bulk btn-bulk-danger" @click="handleRestartAll" :disabled="bulkLoading">
          重启全部
        </button>
        <button class="btn-add" @click="openCreateForm">+ 添加服务</button>
      </div>
    </header>

    <main class="app-main">
      <ServiceList
        :services="services"
        @edit="openEditForm"
        @view-log="openLogViewer"
        @refresh="loadServices"
      />
    </main>

    <ServiceForm
      :visible="formVisible"
      :service="editingService"
      @close="formVisible = false"
      @save="handleSave"
    />

    <ServiceLog
      :visible="logVisible"
      :service="viewingService"
      @close="logVisible = false"
    />
  </div>
</template>

<style scoped>
.app {
  min-height: 100vh;
  background: #f8fafc;
}

.app-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 32px;
  background: white;
  border-bottom: 1px solid #e2e8f0;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
}

.header-left {
  display: flex;
  align-items: baseline;
  gap: 12px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.header-left h1 {
  margin: 0;
  font-size: 22px;
  color: #1e293b;
  font-weight: 700;
}

.subtitle {
  font-size: 13px;
  color: #94a3b8;
}

.btn-add {
  padding: 8px 16px;
  border: none;
  border-radius: 6px;
  background: #3b82f6;
  color: white;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  transition: background 0.15s;
}

.btn-add:hover {
  background: #2563eb;
}

.btn-bulk {
  padding: 8px 14px;
  border: none;
  border-radius: 6px;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background 0.15s;
  color: white;
}

.btn-bulk:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.btn-bulk-warn {
  background: #f59e0b;
}

.btn-bulk-warn:hover {
  background: #d97706;
}

.btn-bulk-danger {
  background: #ef4444;
}

.btn-bulk-danger:hover {
  background: #dc2626;
}

.app-main {
  max-width: 1200px;
  margin: 24px auto;
  padding: 0 32px;
}
</style>
