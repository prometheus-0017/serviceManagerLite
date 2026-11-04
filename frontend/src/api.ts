import axios from 'axios'
import type { Service, ServiceForm, Project, ProjectForm } from './types'

const api = axios.create({
  baseURL: '/api',
})

/** 归一化 categories：兼容旧数据中可能残留的数组格式 */
function normalizeService(svc: any): any {
  if (!svc) return svc
  if (Array.isArray(svc.categories)) {
    svc.categories = svc.categories.join(', ')
  } else if (svc.categories == null) {
    svc.categories = ''
  }
  return svc
}

function normalizeServiceList(list: any[]): any[] {
  return list.map(normalizeService)
}

export async function fetchServices(category?: string): Promise<Service[]> {
  const params: Record<string, string> = {}
  if (category) params.category = category
  const { data } = await api.get<Service[]>('/services', { params })
  return normalizeServiceList(data)
}

export async function createService(form: ServiceForm): Promise<Service> {
  const { data } = await api.post<Service>('/services', form)
  return normalizeService(data)
}

export async function updateService(id: string, form: Partial<ServiceForm>): Promise<Service> {
  const { data } = await api.put<Service>(`/services/${id}`, form)
  return normalizeService(data)
}

export async function deleteService(id: string): Promise<void> {
  await api.delete(`/services/${id}`)
}

export async function startService(id: string): Promise<Service> {
  const { data } = await api.post<Service>(`/services/${id}/start`)
  return normalizeService(data)
}

export async function stopService(id: string): Promise<Service> {
  const { data } = await api.post<Service>(`/services/${id}/stop`)
  return normalizeService(data)
}

export async function restartService(id: string): Promise<Service> {
  const { data } = await api.post<Service>(`/services/${id}/restart`)
  return normalizeService(data)
}

export async function restartStoppedServices(): Promise<{ restarted: number; services: Service[] }> {
  const { data } = await api.post('/services/restart-stopped')
  return data
}

export async function restartAllServices(): Promise<{ restarted: number; services: Service[] }> {
  const { data } = await api.post('/services/restart-all')
  return data
}

export async function restartBatch(ids: string[]): Promise<{ restarted: number; services: Service[] }> {
  const { data } = await api.post('/services/restart-batch', { ids })
  return data
}

export async function startBatch(ids: string[]): Promise<{ started: number; services: Service[] }> {
  const { data } = await api.post('/services/start-batch', { ids })
  return data
}

export async function openWorkingDir(id: string): Promise<void> {
  await api.post(`/services/${id}/open-dir`)
}

export async function fetchLogs(id: string, lines = 200): Promise<string> {
  const { data } = await api.get<{ logs: string }>(`/services/${id}/logs`, { params: { lines } })
  return data.logs
}

// ---------------------------------------------------------------------------
// 项目管理 API
// ---------------------------------------------------------------------------

export async function fetchProjects(): Promise<Project[]> {
  const { data } = await api.get<Project[]>('/projects')
  return data
}

export async function createProject(form: ProjectForm): Promise<Project> {
  const { data } = await api.post<Project>('/projects', form)
  return data
}

export async function updateProject(id: string, form: Partial<ProjectForm>): Promise<Project> {
  const { data } = await api.put<Project>(`/projects/${id}`, form)
  return data
}

export async function deleteProject(id: string): Promise<void> {
  await api.delete(`/projects/${id}`)
}

export async function refreshProjectInfo(id: string): Promise<Project> {
  const { data } = await api.post<Project>(`/projects/${id}/refresh-info`)
  return data
}

export async function startProjectFrontend(id: string): Promise<Project> {
  const { data } = await api.post<Project>(`/projects/${id}/frontend/start`)
  return data
}

export async function stopProjectFrontend(id: string): Promise<Project> {
  const { data } = await api.post<Project>(`/projects/${id}/frontend/stop`)
  return data
}

export async function startProjectBackend(id: string): Promise<Project> {
  const { data } = await api.post<Project>(`/projects/${id}/backend/start`)
  return data
}

export async function stopProjectBackend(id: string): Promise<Project> {
  const { data } = await api.post<Project>(`/projects/${id}/backend/stop`)
  return data
}

export async function startProjectAll(id: string): Promise<Project> {
  const { data } = await api.post<Project>(`/projects/${id}/start-all`)
  return data
}

export async function stopProjectAll(id: string): Promise<Project> {
  const { data } = await api.post<Project>(`/projects/${id}/stop-all`)
  return data
}

export async function fetchProjectFrontendLogs(id: string): Promise<string> {
  const { data } = await api.get<{ logs: string }>(`/projects/${id}/frontend/logs`)
  return data.logs
}

export async function fetchProjectBackendLogs(id: string): Promise<string> {
  const { data } = await api.get<{ logs: string }>(`/projects/${id}/backend/logs`)
  return data.logs
}

export async function openProjectDir(id: string): Promise<void> {
  await api.post(`/projects/${id}/open-dir`)
}

export async function openProjectPage(id: string): Promise<{ url: string }> {
  const { data } = await api.post<{ ok: boolean; url: string }>(`/projects/${id}/open-page`)
  return data
}
