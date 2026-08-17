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
  categories: string[]
}

export interface ServiceForm {
  name: string
  command: string
  working_dir: string
  port: number | null
  username: string
  password: string
  categories: string[]
}
