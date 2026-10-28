<script setup lang="ts">
import { ref, watch, computed } from 'vue'

/** 列定义中的选项类型 */
export interface EditableColumnOption {
  label: string
  value: string | number | boolean
}

/** 列定义 */
export interface EditableColumn {
  /** 对应数据对象中的字段名 */
  prop: string
  /** 列头显示文字 */
  label: string
  /** 列宽，如 '120px' 或 120 */
  width?: string | number
  /** 最小列宽 */
  minWidth?: string | number
  /** 是否可编辑，默认 true */
  editable?: boolean
  /**
   * 编辑类型：
   * - input: 文本输入
   * - number: 数字输入
   * - select: 下拉选择
   * - datetime: 日期时间选择
   * - date: 日期选择
   * - textarea: 多行文本
   * - switch: 开关
   */
  editType?: 'input' | 'number' | 'select' | 'datetime' | 'date' | 'textarea' | 'switch'
  /** select 类型的选项列表 */
  options?: EditableColumnOption[]
  /** 文本显示时的格式化函数 */
  formatter?: (value: any, row: any) => string
  /** el-input / el-select 等的额外 props */
  editorProps?: Record<string, any>
  /** 是否固定列 */
  fixed?: 'left' | 'right' | boolean
  /** 是否允许点击表头排序，默认 false */
  sortable?: boolean
  /** 自定义排序比较函数，返回负数 a 在前，正数 b 在前。不设置则使用默认比较 */
  sortMethod?: (a: any, b: any) => number
}

const props = withDefaults(defineProps<{
  /** 表格数据 */
  data: Record<string, any>[]
  /** 列定义，支持完整列定义、字符串、或两者混合（字符串同时作为字段名和列标题，渲染为 input） */
  columns: (EditableColumn | string)[]
  /** 行数据的唯一标识字段名，支持单字段 (如 'id') 或联合主键 (如 ['tenantId', 'userId']) */
  rowKey?: string | string[]
  /** 是否显示行号 */
  showIndex?: boolean
  /** 表格最大高度 */
  maxHeight?: string | number
  /** 表格高度 */
  height?: string | number
  /** 是否带边框 */
  border?: boolean
  /** 空数据提示文字 */
  emptyText?: string
  /** 是否允许编辑，默认 true。为 false 时所有单元格均只读 */
  editable?: boolean
}>(), {
  showIndex: false,
  border: true,
  emptyText: '暂无数据',
  rowKey: 'id',
  editable: true,
})

/** 将 string[] 格式的列定义标准化为 EditableColumn[] */
const normalizedColumns = computed<EditableColumn[]>(() => {
  return props.columns.map(col => {
    if (typeof col === 'string') {
      return { prop: col, label: col, editType: 'input' } as EditableColumn
    }
    return col
  })
})

const emit = defineEmits<{
  /** 单元格值变更时触发，参数: 行数据, 字段名, 新值, 旧值 */
  (e: 'cell-change', row: Record<string, any>, prop: string, newVal: any, oldVal: any): void
  /** 整行数据变更时触发 */
  (e: 'row-change', row: Record<string, any>, rowIndex: number): void
  /** 数据整体变更时触发 */
  (e: 'data-change', data: Record<string, any>[]): void
}>()

// ---- 内部状态 ----

/** 原始数据快照（用于对比变更），以 rowKey 为 key 的 Map */
const originalMap = ref<Map<string, Record<string, any>>>(new Map())

/** 当前编辑中的数据 */
const tableData = ref<Record<string, any>[]>([])

/** 当前正在编辑的单元格 { rowKey, prop } */
const editingCell = ref<{ rowKey: string; prop: string } | null>(null)

/** 当前排序状态 */
const sortState = ref<{ prop: string; order: 'ascending' | 'descending' | null }>({
  prop: '',
  order: null,
})

/** 默认比较函数：支持数字、日期字符串、普通字符串 */
function defaultCompare(a: any, b: any): number {
  // null/undefined 排到末尾
  if (a == null && b == null) return 0
  if (a == null) return 1
  if (b == null) return -1
  // 数字比较
  if (typeof a === 'number' && typeof b === 'number') return a - b
  // 尝试数字转换
  const na = Number(a), nb = Number(b)
  if (!isNaN(na) && !isNaN(nb) && String(a) === String(na) && String(b) === String(nb)) return na - nb
  // 字符串比较（locale 感知）
  return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: 'base' })
}

/** 排序后的数据 */
const sortedData = computed(() => {
  if (!sortState.value.prop || !sortState.value.order) return tableData.value
  const { prop, order } = sortState.value
  const col = normalizedColumns.value.find(c => c.prop === prop)
  const arr = [...tableData.value]
  arr.sort((a, b) => {
    let result: number
    if (col?.sortMethod) {
      result = col.sortMethod(a[prop], b[prop])
    } else {
      result = defaultCompare(a[prop], b[prop])
    }
    return order === 'descending' ? -result : result
  })
  return arr
})

/** 深拷贝工具 */
function deepClone<T>(obj: T): T {
  return JSON.parse(JSON.stringify(obj))
}

/** 从一行数据中提取 rowKey 值，支持单字段和联合主键 */
function getRowKeyValue(row: Record<string, any>): string {
  const rk = props.rowKey
  if (Array.isArray(rk)) {
    // 联合主键：将多个字段值拼接为复合 key，用 \x00 分隔避免冲突
    return rk.map(field => String(row[field] ?? '')).join('\x00')
  }
  return String(row[rk] ?? '')
}

/** 生成 el-table 的 row-key 回调（联合主键时返回复合字符串，单字段时直接返回字段值） */
function tableRowKey(row: Record<string, any>): string {
  return getRowKeyValue(row)
}

/** 将数组数据转为 rowKey Map */
function buildMap(data: Record<string, any>[]): Map<string, Record<string, any>> {
  const map = new Map<string, Record<string, any>>()
  data.forEach(row => {
    const key = getRowKeyValue(row)
    if (key !== '') {
      map.set(key, deepClone(row))
    }
  })
  return map
}

/** 初始化 / 同步外部数据 */
function syncData(externalData: Record<string, any>[]) {
  tableData.value = deepClone(externalData)
  // 重建原始快照 Map
  originalMap.value = buildMap(externalData)
}

// 监听外部 data 变化
watch(() => props.data, (val) => {
  syncData(val)
}, { immediate: true, deep: true })

// ---- 排序操作 ----

/** 处理表头排序事件 */
function handleSortChange({ prop, order }: { prop: string; order: 'ascending' | 'descending' | null }) {
  sortState.value = { prop: prop || '', order: order || null }
}

// ---- 变更检测 ----

/** 判断某个单元格是否被修改过（基于 rowKey 匹配原始数据） */
function isCellChanged(rowIndex: number, prop: string): boolean {
  const row = tableData.value[rowIndex]
  if (!row) return false
  const key = getRowKeyValue(row)
  const originalRow = originalMap.value.get(key)
  if (!originalRow) return true // 新增行（原始数据中不存在）视为已变更
  const original = originalRow[prop]
  const current = row[prop]
  if (original == null && current == null) return false
  return original !== current
}

/** 获取单元格的样式类 */
function getCellClass(row: Record<string, any>, prop: string): string {
  const idx = tableData.value.indexOf(row)
  return idx >= 0 && isCellChanged(idx, prop) ? 'cell-changed' : ''
}

/** 判断某行是否有任意字段被修改 */
function isRowChanged(rowIndex: number): boolean {
  return normalizedColumns.value.some(col => isCellChanged(rowIndex, col.prop))
}

// ---- 编辑操作 ----

/** 进入单元格编辑模式 */
function startEdit(row: Record<string, any>, prop: string) {
  const col = normalizedColumns.value.find(c => c.prop === prop)
  if (!col || col.editable === false) return
  const key = getRowKeyValue(row)
  // 已在编辑同一单元格时跳过，避免不必要的重渲染导致闪烁
  if (editingCell.value && editingCell.value.rowKey === key && editingCell.value.prop === prop) return
  editingCell.value = { rowKey: key, prop }
}

/** 退出编辑模式 */
function finishEdit() {
  editingCell.value = null
}

/** 处理单元格值变更 */
function handleCellChange(row: Record<string, any>, prop: string, newVal: any) {
  const rowIndex = tableData.value.indexOf(row)
  if (rowIndex < 0) return
  const key = getRowKeyValue(row)
  const originalRow = originalMap.value.get(key)
  const oldVal = originalRow?.[prop]
  if (newVal !== oldVal) {
    emit('cell-change', row, prop, newVal, oldVal)
    emit('row-change', row, rowIndex)
    emit('data-change', tableData.value)
  }
}

/** 判断当前单元格是否处于编辑状态 */
function isEditing(row: Record<string, any>, prop: string): boolean {
  if (!editingCell.value) return false
  return editingCell.value.rowKey === getRowKeyValue(row) && editingCell.value.prop === prop
}

/** 获取显示文本 */
function getDisplayValue(row: Record<string, any>, col: EditableColumn): string {
  const val = row[col.prop]
  if (val == null || val === '') return '-'
  if (col.formatter) return col.formatter(val, row)
  if (col.editType === 'select' && col.options) {
    const opt = col.options.find(o => o.value === val)
    return opt ? opt.label : String(val)
  }
  return String(val)
}

// ---- 公共方法（通过 defineExpose 暴露） ----

/** 获取当前表格数据（包含编辑后的值） */
function getTableData(): Record<string, any>[] {
  return deepClone(tableData.value)
}

/** 获取所有被修改过的行，以及新增/删除的行 */
function getChangedRows(): {
  rowIndex: number
  row: Record<string, any>
  changeType: 'modified' | 'added' | 'deleted'
}[] {
  const result: {
    rowIndex: number
    row: Record<string, any>
    changeType: 'modified' | 'added' | 'deleted'
  }[] = []

  // 收集当前表格中所有被修改的行
  const currentKeys = new Set<string>()
  tableData.value.forEach((row, index) => {
    const key = getRowKeyValue(row)
    currentKeys.add(key)
    const originalRow = originalMap.value.get(key)
    if (!originalRow) {
      // 新增行
      result.push({ rowIndex: index, row: deepClone(row), changeType: 'added' })
    } else {
      // 检查是否有字段被修改
      const changed = normalizedColumns.value.some(col => {
        const o = originalRow[col.prop]
        const c = row[col.prop]
        if (o == null && c == null) return false
        return o !== c
      })
      if (changed) {
        result.push({ rowIndex: index, row: deepClone(row), changeType: 'modified' })
      }
    }
  })

  // 检查被删除的行（存在于 originalMap 但不在当前 tableData 中）
  originalMap.value.forEach((originalRow, key) => {
    if (!currentKeys.has(key)) {
      result.push({ rowIndex: -1, row: deepClone(originalRow), changeType: 'deleted' })
    }
  })

  return result
}

/** 重置所有修改，恢复到原始数据 */
function resetData() {
  tableData.value = deepClone([...originalMap.value.values()])
  editingCell.value = null
  emit('data-change', tableData.value)
}

/** 保存当前快照为新的"原始数据"（用于提交后重置基准） */
function saveSnapshot() {
  originalMap.value = buildMap(tableData.value)
}

/** 是否有未保存的修改 */
const hasChanges = computed(() => {
  return tableData.value.some((_, index) => isRowChanged(index))
})

defineExpose({
  getTableData,
  getChangedRows,
  resetData,
  saveSnapshot,
  hasChanges,
})
</script>

<template>
  <div class="editable-table-wrapper">
    <el-table
      :data="sortedData"
      :row-key="tableRowKey"
      :border="border"
      :max-height="maxHeight"
      :height="height"
      style="width: 100%"
      @sort-change="handleSortChange"
      @cell-click="(row: any, column: any, cell: HTMLTableCellElement) => {
        const prop = column.property
        const col = normalizedColumns.find(c => c.prop === prop)
        if (props.editable && col && col.editable !== false && !isEditing(row, prop)) {
          startEdit(row, prop)
        }
      }"
    >
      <!-- 行号列 -->
      <el-table-column v-if="showIndex" type="index" label="#" width="50" align="center" />

      <!-- 数据列 -->
      <el-table-column
        v-for="col in normalizedColumns"
        :key="col.prop"
        :prop="col.prop"
        :label="col.label"
        :width="col.width"
        :min-width="col.minWidth"
        :fixed="col.fixed"
        :sortable="col.sortable ? 'custom' : false"
      >
        <template #default="{ row }">
          <div
            class="editable-cell"
            :class="getCellClass(row, col.prop)"
          >
            <!-- 编辑模式 -->
            <template v-if="isEditing(row, col.prop)">
              <!-- 文本输入 -->
              <el-input
                v-if="col.editType === 'input' || !col.editType"
                v-model="row[col.prop]"
                v-bind="col.editorProps"
                autofocus
                @blur="finishEdit(); handleCellChange(row, col.prop, row[col.prop])"
                @keyup.enter="finishEdit(); handleCellChange(row, col.prop, row[col.prop])"
              />

              <!-- 数字输入 -->
              <el-input-number
                v-else-if="col.editType === 'number'"
                v-model="row[col.prop]"
                v-bind="col.editorProps"
                autofocus
                controls-position="right"
                @blur="finishEdit(); handleCellChange(row, col.prop, row[col.prop])"
                @keyup.enter="finishEdit(); handleCellChange(row, col.prop, row[col.prop])"
              />

              <!-- 下拉选择 -->
              <el-select
                v-else-if="col.editType === 'select'"
                v-model="row[col.prop]"
                v-bind="col.editorProps"
                autofocus
                @change="finishEdit(); handleCellChange(row, col.prop, row[col.prop])"
                @blur="finishEdit()"
              >
                <el-option
                  v-for="opt in col.options"
                  :key="opt.value"
                  :label="opt.label"
                  :value="opt.value"
                />
              </el-select>

              <!-- 日期时间选择 -->
              <el-date-picker
                v-else-if="col.editType === 'datetime'"
                v-model="row[col.prop]"
                type="datetime"
                v-bind="col.editorProps"
                autofocus
                @change="finishEdit(); handleCellChange(row, col.prop, row[col.prop])"
                @blur="finishEdit()"
              />

              <!-- 日期选择 -->
              <el-date-picker
                v-else-if="col.editType === 'date'"
                v-model="row[col.prop]"
                type="date"
                v-bind="col.editorProps"
                autofocus
                @change="finishEdit(); handleCellChange(row, col.prop, row[col.prop])"
                @blur="finishEdit()"
              />

              <!-- 多行文本 -->
              <el-input
                v-else-if="col.editType === 'textarea'"
                type="textarea"
                :rows="3"
                v-model="row[col.prop]"
                v-bind="col.editorProps"
                autofocus
                @blur="finishEdit(); handleCellChange(row, col.prop, row[col.prop])"
              />

              <!-- 开关 -->
              <el-switch
                v-else-if="col.editType === 'switch'"
                v-model="row[col.prop]"
                v-bind="col.editorProps"
                @change="finishEdit(); handleCellChange(row, col.prop, row[col.prop])"
              />
            </template>

            <!-- 显示模式 -->
            <template v-else>
              <span class="cell-display">
                {{ getDisplayValue(row, col) }}
              </span>
              <span v-if="editable && col.editable !== false" class="edit-hint">✎</span>
            </template>
          </div>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.editable-table-wrapper {
  width: 100%;
}

.editable-cell {
  min-height: 23px;
  padding: 2px 4px;
  border-radius: 4px;
  cursor: pointer;
  position: relative;
  display: flex;
  align-items: center;
  transition: background-color 0.2s;
}

.editable-cell:hover {
  background-color: #f5f7fa;
}

/* 被修改过的单元格 - 橙色高亮 */
.editable-cell.cell-changed {
  background-color: #fff7ed;
  border: 1px solid #fb923c;
  border-radius: 4px;
}

.editable-cell.cell-changed:hover {
  background-color: #fff1e0;
}

.cell-display {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.edit-hint {
  opacity: 0;
  font-size: 12px;
  color: #909399;
  margin-left: 4px;
  transition: opacity 0.15s;
  flex-shrink: 0;
}

.editable-cell:hover .edit-hint {
  opacity: 1;
}

/* Element Plus 编辑器组件撑满单元格 */
.editable-cell :deep(.el-input),
.editable-cell :deep(.el-input-number),
.editable-cell :deep(.el-select),
.editable-cell :deep(.el-date-editor) {
  width: 100%;
}

.editable-cell :deep(.el-input-number .el-input__inner) {
  text-align: left;
}
</style>
