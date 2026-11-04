<script setup lang="ts">
import { ref, watch } from 'vue'
import type { Project, ProjectForm as ProjectFormData } from '../types'

const props = defineProps<{
  visible: boolean
  project: Project | null
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'save', form: ProjectFormData): void
}>()

const form = ref<ProjectFormData>({
  name: '',
  path: '',
})

watch(() => props.visible, (val) => {
  if (val) {
    if (props.project) {
      form.value = { name: props.project.name, path: props.project.path }
    } else {
      form.value = { name: '', path: '' }
    }
  }
})

function handleSubmit() {
  if (!form.value.name.trim()) {
    alert('请输入项目名称')
    return
  }
  if (!form.value.path.trim()) {
    alert('请输入项目路径')
    return
  }
  emit('save', { ...form.value })
}

function handleBrowse() {
  // 在浏览器环境中无法直接打开目录选择器
  // 这里仅作为占位，实际使用时用户需要手动输入路径
  alert('请手动输入项目完整路径')
}
</script>

<template>
  <el-dialog
    :model-value="visible"
    :title="project ? '编辑项目' : '添加项目'"
    width="500px"
    @close="emit('close')"
  >
    <el-form :model="form" label-width="80px">
      <el-form-item label="项目名称">
        <el-input v-model="form.name" placeholder="例如: my-project" />
      </el-form-item>
      <el-form-item label="项目路径">
        <el-input v-model="form.path" placeholder="例如: C:\Users\...\my-project">
          <template #append>
            <el-button @click="handleBrowse">选择</el-button>
          </template>
        </el-input>
        <div class="form-hint">
          项目需包含 frontend/ 和 backend/ 子目录
        </div>
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="emit('close')">取消</el-button>
      <el-button type="primary" @click="handleSubmit">保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.form-hint {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 4px;
}
</style>
