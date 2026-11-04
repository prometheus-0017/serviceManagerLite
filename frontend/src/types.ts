export interface Service {
  id: string
  name: string
  command: string
  working_dir: string
  port: number | null
  username: string
  status: 'running' | 'stopped' | 'error' | 'external'
  pid: number | null
  log_file: string
  categories: string
}

export interface ServiceForm {
  name: string
  command: string
  working_dir: string
  port: number | null
  username: string
  password: string
  categories: string
}

export interface Project {
  id: string
  name: string
  path: string
  frontend_dev_port: number | null
  backend_dev_http_port: number | null
  backend_dev_ws_port: number | null
  backend_release_http_port: number | null
  backend_release_ws_port: number | null
  frontend_status: string
  frontend_pid: number | null
  backend_status: string
  backend_pid: number | null
  frontend_log: string
  backend_log: string
}

export interface ProjectForm {
  name: string
  path: string
}
