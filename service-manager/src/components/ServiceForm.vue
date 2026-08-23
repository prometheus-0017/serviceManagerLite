<script setup lang="ts">
import { ref, watch } from 'vue'
import type { Service, ServiceForm } from '../types'

const props = defineProps<{
  visible: boolean
  service: Service | null
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'save', form: ServiceForm): void
}>()

const form = ref<ServiceForm>({
  name: '',
  command: '',
  working_dir: '',
  port: null,
  username: '',
  password: '',
  categories: [],
})

const categoryInput = ref('')

watch(() => props.visible, (val) => {
  if (val && props.service) {
    form.value = {
      name: props.service.name,
      command: props.service.command,
      working_dir: props.service.working_dir,
      port: props.service.port,
      username: props.service.username || '',
      password: '',
      categories: [...(props.service.categories || [])],
    }
    categoryInput.value = (props.service.categories || []).join(', ')
  } else if (val) {
    form.value = { name: '', command: '', working_dir: '', port: null, username: '', password: '', categories: [] }
    categoryInput.value = ''
  }
})

function handleSubmit() {
  if (!form.value.name || !form.value.command) return
  // 解析分类输入：支持逗号和空格分隔
  const cats = categoryInput.value
    .split(/[,\s]+/)
    .map(s => s.trim())
    .filter(Boolean)
  emit('save', { ...form.value, categories: cats })
}
</script>

<template>
  <Teleport to="body">
    <div v-if="visible" class="modal-overlay" @mousedown.self="emit('close')">
      <div class="modal">
        <div class="modal-header">
          <h3>{{ service ? '编辑服务' : '添加服务' }}</h3>
          <button class="close-btn" @click="emit('close')">&times;</button>
        </div>
        <form @submit.prevent="handleSubmit">
          <div class="form-group">
            <label>服务名称</label>
            <input v-model="form.name" placeholder="例如: CPU 采集器" required />
          </div>
          <div class="form-group">
            <label>启动命令</label>
            <input v-model="form.command" placeholder="例如: python cpu_collector.py" required />
          </div>
          <div class="form-group">
            <label>工作目录</label>
            <input v-model="form.working_dir" placeholder="例如: C:\projects\myapp" />
          </div>
          <div class="form-group">
            <label>端口号</label>
            <input v-model.number="form.port" type="number" placeholder="例如: 8000（可选）" />
          </div>
          <div class="form-group">
            <label>运行用户</label>
            <input v-model="form.username" placeholder="留空表示以当前用户启动" />
          </div>
          <div class="form-group">
            <label>用户密码</label>
            <input v-model="form.password" type="password" placeholder="指定用户的密码（编辑时留空保持不变）" />
          </div>
          <div class="form-group">
            <label>分类</label>
            <input v-model="categoryInput" placeholder="多个分类用逗号分隔，例如: web, backend" />
          </div>
          <div class="form-actions">
            <button type="button" class="btn-cancel" @click="emit('close')">取消</button>
            <button type="submit" class="btn-submit">
              {{ service ? '保存' : '创建' }}
            </button>
          </div>
        </form>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.modal {
  background: white;
  border-radius: 12px;
  padding: 24px;
  width: 480px;
  max-width: 90vw;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.15);
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
}

.modal-header h3 {
  margin: 0;
  font-size: 18px;
  color: #1e293b;
}

.close-btn {
  background: none;
  border: none;
  font-size: 24px;
  color: #94a3b8;
  cursor: pointer;
  line-height: 1;
}

.close-btn:hover {
  color: #475569;
}

.form-group {
  margin-bottom: 16px;
}

.form-group label {
  display: block;
  margin-bottom: 6px;
  font-size: 13px;
  font-weight: 500;
  color: #475569;
}

.form-group input {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  font-size: 14px;
  outline: none;
  transition: border-color 0.15s;
  box-sizing: border-box;
}

.form-group input:focus {
  border-color: #3b82f6;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.1);
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 24px;
}

.btn-cancel {
  padding: 8px 16px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: white;
  color: #64748b;
  font-size: 14px;
  cursor: pointer;
}

.btn-cancel:hover {
  background: #f8fafc;
}

.btn-submit {
  padding: 8px 16px;
  border: none;
  border-radius: 6px;
  background: #3b82f6;
  color: white;
  font-size: 14px;
  cursor: pointer;
}

.btn-submit:hover {
  background: #2563eb;
}
</style>
