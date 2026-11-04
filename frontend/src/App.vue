<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import type { Service, ServiceForm as ServiceFormData, Project, ProjectForm as ProjectFormData } from './types'
import {
  fetchServices, createService, updateService, restartBatch, startBatch,
  fetchProjects, createProject, updateProject,
} from './api'
import ServiceList from './components/ServiceList.vue'
import ServiceForm from './components/ServiceForm.vue'
import ServiceLog from './components/ServiceLog.vue'
import ProjectManager from './components/ProjectManager.vue'
import ProjectForm from './components/ProjectForm.vue'
import ProjectLog from './components/ProjectLog.vue'

// Tab 切换
const activeTab = ref<'services' | 'projects'>('services')

// 服务相关状态
const services = ref<Service[]>([])
const allServices = ref<Service[]>([])
const formVisible = ref(false)
const logVisible = ref(false)
const editingService = ref<Service | null>(null)
const viewingService = ref<Service | null>(null)
const bulkLoading = ref(false)
const selectedCategory = ref<string | null>(null)
let pollTimer: ReturnType<typeof setInterval> | null = null

// 项目相关状态
const projects = ref<Project[]>([])
const projectFormVisible = ref(false)
const projectLogVisible = ref(false)
const editingProject = ref<Project | null>(null)
const viewingProject = ref<Project | null>(null)
const viewingLogTarget = ref<'frontend' | 'backend'>('frontend')
let projectPollTimer: ReturnType<typeof setInterval> | null = null

const allCategories = computed(() => {
  const cats = new Set<string>()
  for (const svc of allServices.value) {
    const raw = svc.categories || ''
    if (raw) raw.split(',').forEach(c => { const t = c.trim(); if (t) cats.add(t) })
  }
  return Array.from(cats).sort()
})

const filteredServices = computed(() => {
  if (!selectedCategory.value) return allServices.value
  return allServices.value.filter(svc => {
    const cats = (svc.categories || '').split(',').map(c => c.trim()).filter(Boolean)
    return cats.includes(selectedCategory.value!)
  })
})

async function loadServices() {
  try {
    allServices.value = await fetchServices()
    services.value = filteredServices.value
  } catch (e) {
    console.error('加载服务列表失败:', e)
  }
}

async function loadProjects() {
  try {
    projects.value = await fetchProjects()
  } catch (e) {
    console.error('加载项目列表失败:', e)
  }
}

function selectCategory(cat: string | null) {
  selectedCategory.value = cat
  services.value = filteredServices.value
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

// ---- 项目相关操作 ----

function openCreateProjectForm() {
  editingProject.value = null
  projectFormVisible.value = true
}

function openEditProjectForm(p: Project) {
  editingProject.value = p
  projectFormVisible.value = true
}

function openProjectLogViewer(p: Project, target: 'frontend' | 'backend') {
  viewingProject.value = p
  viewingLogTarget.value = target
  projectLogVisible.value = true
}

async function handleProjectSave(form: ProjectFormData) {
  try {
    if (editingProject.value) {
      await updateProject(editingProject.value.id, form)
    } else {
      await createProject(form)
    }
    projectFormVisible.value = false
    await loadProjects()
  } catch (e) {
    console.error(e)
  }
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
    const ids = filteredServices.value
      .filter(s => s.status !== 'running')
      .map(s => s.id)
    if (ids.length > 0) {
      await startBatch(ids)
    }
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
    const ids = filteredServices.value.map(s => s.id)
    if (ids.length > 0) {
      await restartBatch(ids)
    }
    await loadServices()
  } catch (e) {
    console.error('重启全部服务失败:', e)
  } finally {
    bulkLoading.value = false
  }
}

onMounted(() => {
  loadServices()
  loadProjects()
  // 每 3 秒轮询刷新状态
  pollTimer = setInterval(loadServices, 3000)
  projectPollTimer = setInterval(loadProjects, 3000)
})

onUnmounted(() => {
  if (pollTimer) clearInterval(pollTimer)
  if (projectPollTimer) clearInterval(projectPollTimer)
})
</script>

<template>
  <div class="app">
    <header class="app-header">
      <div class="header-left">
        <h1>服务管理器</h1>
        <span class="subtitle">Service Manager</span>
      </div>
      <div class="header-tabs">
        <button
          :class="['tab-btn', { active: activeTab === 'services' }]"
          @click="activeTab = 'services'"
        >服务</button>
        <button
          :class="['tab-btn', { active: activeTab === 'projects' }]"
          @click="activeTab = 'projects'"
        >项目</button>
      </div>
      <div class="header-actions">
        <template v-if="activeTab === 'services'">
          <button class="btn-bulk btn-bulk-warn" @click="handleRestartStopped" :disabled="bulkLoading">
            启动未运行
          </button>
          <button class="btn-bulk btn-bulk-danger" @click="handleRestartAll" :disabled="bulkLoading">
            重启全部
          </button>
          <button class="btn-add" @click="openCreateForm">+ 添加服务</button>
        </template>
        <template v-else>
          <button class="btn-add" @click="openCreateProjectForm">+ 添加项目</button>
        </template>
      </div>
    </header>

    <div v-if="allCategories.length > 0" class="category-bar">
      <span
        class="category-tag"
        :class="{ active: selectedCategory === null }"
        @click="selectCategory(null)"
      >全部</span>
      <span
        v-for="cat in allCategories"
        :key="cat"
        class="category-tag"
        :class="{ active: selectedCategory === cat }"
        @click="selectCategory(selectedCategory === cat ? null : cat)"
      >{{ cat }}</span>
    </div>

    <main class="app-main">
      <!-- 服务管理 Tab -->
      <div v-show="activeTab === 'services'">
        <ServiceList
          :services="services"
          @edit="openEditForm"
          @view-log="openLogViewer"
          @refresh="loadServices"
        />
      </div>

      <!-- 项目管理 Tab -->
      <div v-show="activeTab === 'projects'">
        <ProjectManager
          :projects="projects"
          @edit="openEditProjectForm"
          @view-log="openProjectLogViewer"
          @refresh="loadProjects"
        />
      </div>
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

    <ProjectForm
      :visible="projectFormVisible"
      :project="editingProject"
      @close="projectFormVisible = false"
      @save="handleProjectSave"
    />

    <ProjectLog
      :visible="projectLogVisible"
      :project="viewingProject"
      :initial-target="viewingLogTarget"
      @close="projectLogVisible = false"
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

.category-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 32px;
  background: white;
  border-bottom: 1px solid #e2e8f0;
  flex-wrap: wrap;
}

.category-tag {
  display: inline-block;
  padding: 4px 12px;
  border-radius: 14px;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  background: #f1f5f9;
  color: #475569;
  transition: all 0.15s;
  user-select: none;
}

.category-tag:hover {
  background: #e2e8f0;
}

.category-tag.active {
  background: #3b82f6;
  color: white;
}

.header-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  background: #f1f5f9;
  border-radius: 8px;
  padding: 3px;
}

.tab-btn {
  padding: 6px 16px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: #64748b;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}

.tab-btn:hover {
  color: #1e293b;
  background: rgba(255, 255, 255, 0.6);
}

.tab-btn.active {
  background: white;
  color: #1e293b;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.06);
}
</style>
