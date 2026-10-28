<script setup lang="ts">
import { ref } from 'vue'
import EditableTable from './EditableTable.vue'
import type { EditableColumn } from './EditableTable.vue'
import { ElMessage, ElButton } from 'element-plus'

// ---- 示例数据 ----
const tableData = ref([
  {
    id: 1,
    name: '张三',
    age: 28,
    department: 'tech',
    joinDate: '2023-03-15',
    lastLogin: '2026-08-20 14:30:00',
    active: true,
    remark: '核心开发人员',
  },
  {
    id: 2,
    name: '李四',
    age: 34,
    department: 'design',
    joinDate: '2021-07-01',
    lastLogin: '2026-08-19 09:15:00',
    active: true,
    remark: '',
  },
  {
    id: 3,
    name: '王五',
    age: 25,
    department: 'product',
    joinDate: '2024-11-20',
    lastLogin: '2026-08-18 16:45:00',
    active: false,
    remark: '已离职',
  },
])

// ---- 列定义 ----
const columns: EditableColumn[] = [
  {
    prop: 'name',
    label: '姓名',
    editType: 'input',
    minWidth: 100,
    sortable: true,
  },
  {
    prop: 'age',
    label: '年龄',
    editType: 'number',
    width: 100,
    sortable: true,
    editorProps: { min: 0, max: 150 },
  },
  {
    prop: 'department',
    label: '部门',
    editType: 'select',
    width: 130,
    options: [
      { label: '技术部', value: 'tech' },
      { label: '设计部', value: 'design' },
      { label: '产品部', value: 'product' },
      { label: '市场部', value: 'marketing' },
    ],
    formatter: (val) => {
      const map: Record<string, string> = {
        tech: '技术部',
        design: '设计部',
        product: '产品部',
        marketing: '市场部',
      }
      return map[val] || val
    },
  },
  {
    prop: 'joinDate',
    label: '入职日期',
    editType: 'date',
    width: 160,
    sortable: true,
    editorProps: { format: 'YYYY-MM-DD', valueFormat: 'YYYY-MM-DD' },
  },
  {
    prop: 'lastLogin',
    label: '最后登录',
    editType: 'datetime',
    width: 200,
    editorProps: { format: 'YYYY-MM-DD HH:mm:ss', valueFormat: 'YYYY-MM-DD HH:mm:ss' },
  },
  {
    prop: 'active',
    label: '在职',
    editType: 'switch',
    width: 80,
    formatter: (val) => (val ? '是' : '否'),
  },
  {
    prop: 'remark',
    label: '备注',
    editType: 'input',
    minWidth: 150,
  },
]

// ---- 表格引用 ----
const tableRef = ref<InstanceType<typeof EditableTable> | null>(null)

function handleCellChange(row: any, prop: string, newVal: any, oldVal: any) {
  console.log(`[单元格变更] ${prop}: ${oldVal} → ${newVal}`, row)
}

function handleSave() {
  if (!tableRef.value?.hasChanges) {
    ElMessage.info('没有修改')
    return
  }
  const changed = tableRef.value?.getChangedRows()
  console.log('[被修改的行]', changed)
  // 这里可以调用 API 保存
  tableRef.value?.saveSnapshot()
  ElMessage.success(`已保存 ${changed?.length || 0} 行修改`)
}

function handleReset() {
  tableRef.value?.resetData()
  ElMessage.info('已重置所有修改')
}
</script>

<template>
  <div class="demo-page">
    <div class="demo-header">
      <h2>可编辑表格示例</h2>
      <div class="demo-actions">
        <el-button type="primary" @click="handleSave">保存修改</el-button>
        <el-button @click="handleReset">重置</el-button>
      </div>
    </div>

    <EditableTable
      ref="tableRef"
      :data="tableData"
      :columns="columns"
      :show-index="true"
      max-height="500"
      @cell-change="handleCellChange"
    />
  </div>
</template>

<style scoped>
.demo-page {
  padding: 20px;
}

.demo-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.demo-header h2 {
  margin: 0;
  font-size: 18px;
  color: #303133;
}
</style>
