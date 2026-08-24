<script setup lang="ts">
import { ref, watch, nextTick } from 'vue'
import type { Service } from '../types'
import {
  updateService,
  startService,
  stopService,
  restartService,
  openWorkingDir,
  deleteService,
} from '../api'

const emit = defineEmits<{
  (e: 'edit', service: Service): void
  (e: 'view-log', service: Service): void
  (e: 'refresh'): void
}>()
const props = defineProps<{ services: Service[] }>()

const tableData = ref<Record<string, any>[]>([])
const snapshot = ref<Record<string, any>[]>([])
const editMode = ref(false)
const committing = ref(false)
const actionLoading = ref(false)

function deepClone<T>(obj: T): T {
  return JSON.parse(JSON.stringify(obj))
}

function statusLabel(s: string): string {
  const map: Record<string, string> = { running: '运行中', stopped: '已停止', error: '异常', external: '外部占用' }
  return map[s] || s
}

function statusTagType(s: string): string {
  const map: Record<string, string> = { running: 'success', stopped: 'info', error: 'danger', external: 'warning' }
  return map[s] || 'info'
}

// ---- 数据同步 ----

watch(() => props.services, (val) => {
  if (!editMode.value) {
    tableData.value = deepClone(val)
    snapshot.value = deepClone(val)
  }
}, { immediate: true, deep: true })

// 编辑模式开关：关闭时重置数据
watch(editMode, (on) => {
  if (!on) {
    nextTick(() => {
      tableData.value = deepClone(snapshot.value)
    })
  }
})

// ---- 编辑模式 ----

function handleReset() {
  tableData.value = deepClone(snapshot.value)
}

async function handleCommit() {
  const changed = getChangedRows()
  if (changed.length === 0) {
    alert('没有修改')
    return
  }
  committing.value = true
  try {
    await Promise.all(changed.map(row => updateService(row.id, row)))
    snapshot.value = deepClone(tableData.value)
    editMode.value = false
    emit('refresh')
  } catch (e) {
    console.error('提交失败:', e)
    alert('部分服务更新失败')
  } finally {
    committing.value = false
  }
}

function getChangedRows(): Record<string, any>[] {
  return tableData.value.filter(row => {
    const orig = snapshot.value.find(s => s.id === row.id)
    if (!orig) return true
    return columnDefs.some(col => !isValueEqual(orig[col.prop], row[col.prop]))
  })
}

// ---- 行操作 ----

async function handleStart(svc: any) {
  actionLoading.value = true
  try { await startService(svc.id); emit('refresh') } catch (e) { console.error(e) } finally { actionLoading.value = false }
}

async function handleStop(svc: any) {
  actionLoading.value = true
  try { await stopService(svc.id); emit('refresh') } catch (e) { console.error(e) } finally { actionLoading.value = false }
}

async function handleRestart(svc: any) {
  actionLoading.value = true
  try { await restartService(svc.id); emit('refresh') } catch (e) { console.error(e) } finally { actionLoading.value = false }
}

async function handleOpenDir(svc: any) {
  try { await openWorkingDir(svc.id) } catch (e: any) { alert(e?.response?.data?.error || '打开失败') }
}

async function handleDelete(svc: any) {
  if (!confirm(`确定删除服务 "${svc.name}" 吗？`)) return
  actionLoading.value = true
  try { await deleteService(svc.id); emit('refresh') } catch (e) { console.error(e) } finally { actionLoading.value = false }
}

// ---- 排序 ----

const sortState = ref<{ prop: string; order: 'ascending' | 'descending' | null }>({ prop: '', order: null })

function handleSortChange({ prop, order }: { prop: string; order: 'ascending' | 'descending' | null }) {
  if (!prop) { sortState.value = { prop: '', order: null }; return }
  if (sortState.value.prop === prop) {
    if (sortState.value.order === 'ascending') sortState.value = { prop, order: 'descending' }
    else if (sortState.value.order === 'descending') sortState.value = { prop: '', order: null }
    else sortState.value = { prop, order: 'ascending' }
  } else {
    sortState.value = { prop, order: 'ascending' }
  }
  applySort()
}

function applySort() {
  const { prop, order } = sortState.value
  if (!prop || !order) return
  const col = columnDefs.find(c => c.prop === prop)
  const arr = tableData.value
  arr.sort((a, b) => {
    let r: number
    if (col?.sortFn) r = col.sortFn(a[prop], b[prop])
    else r = defaultCompare(a[prop], b[prop])
    return order === 'descending' ? -r : r
  })
}

function defaultCompare(a: any, b: any): number {
  if (a == null && b == null) return 0
  if (a == null) return 1
  if (b == null) return -1
  if (typeof a === 'number' && typeof b === 'number') return a - b
  const na = Number(a), nb = Number(b)
  if (!isNaN(na) && !isNaN(nb) && String(a) === String(na) && String(b) === String(nb)) return na - nb
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: 'base' })
}

// ---- 单元格焦点 ----

const focusedCell = ref<{ rowId: any; prop: string } | null>(null)

function isCellFocused(rowId: any, prop: string): boolean {
  return focusedCell.value?.rowId === rowId && focusedCell.value?.prop === prop
}

function setCellFocus(rowId: any, prop: string) {
  focusedCell.value = { rowId, prop }
  // 将数组等非字符串值转为字符串，避免 el-input 类型冲突
  const row = tableData.value.find(r => r.id === rowId)
  if (row && Array.isArray(row[prop])) {
    row[prop] = row[prop].join(', ')
  }
}

function clearCellFocus() {
  // 失焦时将字符串还原为数组
  if (focusedCell.value) {
    const { rowId, prop } = focusedCell.value
    const row = tableData.value.find(r => r.id === rowId)
    if (row && typeof row[prop] === 'string') {
      row[prop] = row[prop].split(',').map((s: string) => s.trim()).filter(Boolean)
    }
  }
  focusedCell.value = null
}

// ---- 变更检测 ----

function isValueEqual(a: any, b: any): boolean {
  if (a === b) return true
  if (a == null && b == null) return true
  if (a == null || b == null) return false
  // 跨类型比较：数组 vs 逗号分隔字符串
  if (Array.isArray(a) && typeof b === 'string') return a.join(', ') === b
  if (typeof a === 'string' && Array.isArray(b)) return a === b.join(', ')
  if (typeof a !== typeof b) return false
  if (typeof a === 'object') return JSON.stringify(a) === JSON.stringify(b)
  return false
}

function isCellChanged(row: Record<string, any>, prop: string): boolean {
  const orig = snapshot.value.find(s => s.id === row.id)
  if (!orig) return true
  return !isValueEqual(orig[prop], row[prop])
}

function rowClassName({ row }: { row: Record<string, any> }): string {
  const orig = snapshot.value.find(s => s.id === row.id)
  if (!orig) return 'row-added'
  return columnDefs.some(col => !isValueEqual(orig[col.prop], row[col.prop])) ? 'row-changed' : ''
}

// ---- 列定义 ----

interface ColDef {
  prop: string
  label: string
  width?: number | string
  minWidth?: number | string
  editable?: boolean
  editType?: 'input' | 'number'
  sortable?: boolean
  formatter?: (v: any, row?: any) => string
  sortFn?: (a: any, b: any) => number
}

const columnDefs: ColDef[] = [
  { prop: 'name', label: '名称', minWidth: 120 },
  { prop: 'categories', label: '分类', minWidth: 100, editType: 'input', formatter: (v: any) => (v || []).join(', ') || '-' },
  { prop: 'status', label: '状态', width: 100, editable: false, formatter: (v: any) => statusLabel(v) },
  { prop: 'port', label: '端口', width: 90, editType: 'number', formatter: (v: any) => v != null ? String(v) : '-' },
  { prop: 'pid', label: 'PID', width: 80, editable: false, formatter: (v: any) => v != null ? String(v) : '-' },
  { prop: 'username', label: '用户', width: 100 },
  { prop: 'command', label: '命令', minWidth: 200 },
  { prop: 'working_dir', label: '工作目录', minWidth: 160 },
]
</script>

<template>
  <div class="service-list">
    <!-- 编辑工具栏 -->
    <div class="edit-toolbar">
      <div class="toolbar-left">
        <el-switch v-model="editMode" active-text="开启修改" />
      </div>
      <div v-if="editMode" class="toolbar-right">
        <el-button @click="handleReset">Reset</el-button>
        <el-button type="primary" @click="handleCommit" :loading="committing">Commit</el-button>
      </div>
    </div>

    <!-- 表格 -->
    <el-table
      v-if="tableData.length > 0"
      :data="tableData"
      row-key="id"
      border
      :row-class-name="rowClassName"
      @sort-change="handleSortChange"
      style="width: 100%"
    >
      <el-table-column
        v-for="col in columnDefs"
        :key="col.prop"
        :prop="col.prop"
        :label="col.label"
        :width="col.width"
        :min-width="col.minWidth"
        :sortable="col.sortable ? 'custom' : false"
      >
        <template #default="{ row }">
          <!-- 编辑模式 + 可编辑列 + 当前焦点：显示 input -->
          <template v-if="editMode && col.editable !== false && isCellFocused(row.id, col.prop)">
            <el-input
              v-if="col.editType === 'number'"
              type="number"
              v-model="row[col.prop]"
              @blur="clearCellFocus"
              autofocus
            />
            <el-input
              v-else
              v-model="row[col.prop]"
              @blur="clearCellFocus"
              autofocus
            />
          </template>
          <!-- 显示模式 / 不可编辑列 / 未获焦的编辑列 -->
          <template v-else-if="col.prop === 'status'">
            <el-tag :type="statusTagType(row[col.prop])" size="small" round>
              {{ col.formatter ? col.formatter(row[col.prop], row) : (row[col.prop] ?? '-') }}
            </el-tag>
          </template>
          <span
            v-else
            class="cell-display"
            :class="{
              'cell-changed': editMode && isCellChanged(row, col.prop),
              'cell-editable': editMode && col.editable !== false
            }"
            @click="editMode && col.editable !== false && setCellFocus(row.id, col.prop)"
          >{{ col.formatter ? col.formatter(row[col.prop], row) : (row[col.prop] ?? '-') }}</span>
        </template>
      </el-table-column>

      <!-- 操作列 -->
      <el-table-column label="操作" width="320" fixed="right">
        <template #default="{ row }">
          <div class="action-btns">
            <el-button v-if="row.status !== 'running'" size="small" type="success" @click="handleStart(row)" :disabled="actionLoading">启动</el-button>
            <el-button v-if="row.status === 'running'" size="small" type="danger" @click="handleStop(row)" :disabled="actionLoading">停止</el-button>
            <el-button size="small" type="warning" @click="handleRestart(row)" :disabled="actionLoading || row.status === 'external'">重启</el-button>
            <el-button size="small" type="primary" @click="emit('edit', row)">编辑</el-button>
            <el-button size="small" @click="handleOpenDir(row)" :disabled="!row.working_dir">目录</el-button>
            <el-button size="small" type="info" @click="emit('view-log', row)" :disabled="row.status === 'external'">日志</el-button>
            <el-button size="small" @click="handleDelete(row)" :disabled="actionLoading">删除</el-button>
          </div>
        </template>
      </el-table-column>
    </el-table>

    <div v-else class="empty">暂无服务，点击右上角"添加服务"按钮创建</div>
  </div>
</template>

<style scoped>
.service-list {
  width: 100%;
}

.edit-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 0;
  margin-bottom: 8px;
  position: relative;
  z-index: 10;
}

.toolbar-left {
  display: flex;
  align-items: center;
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.cell-display {
  display: inline-block;
  padding: 2px 6px;
  border-radius: 3px;
}

.cell-changed {
  background-color: #fff7ed;
  outline: 1px solid #f77408;
}

.cell-editable {
  cursor: pointer;
}

.cell-editable:hover {
  background-color: #f1f5f9;
}

:deep(.row-changed td) {
  background-color: #fffdf5 !important;
}

:deep(.row-added td) {
  background-color: #f0fdf4 !important;
}

:deep(.el-input) {
  width: 100%;
}

.action-btns {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.empty {
  text-align: center;
  padding: 60px 20px;
  color: #94a3b8;
  font-size: 15px;
}
</style>
