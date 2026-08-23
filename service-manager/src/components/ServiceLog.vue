<script setup lang="ts">
import { ref, watch, onMounted, onUnmounted, nextTick } from 'vue'
import type { Service } from '../types'
import { fetchLogs } from '../api'
import { Terminal } from '@xterm/xterm'
import { FitAddon } from '@xterm/addon-fit'
import '@xterm/xterm/css/xterm.css'

const props = defineProps<{
  visible: boolean
  service: Service | null
}>()

const emit = defineEmits<{
  (e: 'close'): void
}>()

const copyTip = ref('')
const terminalRef = ref<HTMLElement | null>(null)
let term: Terminal | null = null
let fitAddon: FitAddon | null = null
let pollTimer: ReturnType<typeof setInterval> | null = null
let resizeObserver: ResizeObserver | null = null

function initTerminal() {
  if (term) {
    term.dispose()
    term = null
    fitAddon = null
  }

  term = new Terminal({
    theme: {
      background: '#1e293b',
      foreground: '#e2e8f0',
      cursor: '#e2e8f0',
      selectionBackground: '#475569',
      black: '#1e293b',
      red: '#f87171',
      green: '#4ade80',
      yellow: '#facc15',
      blue: '#60a5fa',
      magenta: '#c084fc',
      cyan: '#22d3ee',
      white: '#e2e8f0',
      brightBlack: '#64748b',
      brightRed: '#f87171',
      brightGreen: '#4ade80',
      brightYellow: '#facc15',
      brightBlue: '#60a5fa',
      brightMagenta: '#c084fc',
      brightCyan: '#22d3ee',
      brightWhite: '#f8fafc',
    },
    fontFamily: "'Consolas', 'Monaco', 'Courier New', monospace",
    fontSize: 13,
    lineHeight: 1.4,
    cursorBlink: false,
    disableStdin: true,
    scrollback: 5000,
    convertEol: true,
  })

  fitAddon = new FitAddon()
  term.loadAddon(fitAddon)

  if (terminalRef.value) {
    term.open(terminalRef.value)
    nextTick(() => fitAddon?.fit())
  }
}

watch(() => props.visible, async (val) => {
  if (val && props.service) {
    await nextTick()
    initTerminal()
    await loadLogs()
    pollTimer = setInterval(loadLogs, 3000)
  } else {
    cleanup()
  }
})

onMounted(() => {
  if (props.visible && props.service) {
    nextTick(() => {
      initTerminal()
      loadLogs()
      pollTimer = setInterval(loadLogs, 3000)
    })
  }
})

onUnmounted(() => {
  cleanup()
})

function cleanup() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
  if (term) {
    term.dispose()
    term = null
    fitAddon = null
  }
}

async function loadLogs() {
  if (!props.service || !term) return
  try {
    const logs = await fetchLogs(props.service.id, 500)
    term.clear()
    term.write(logs || '暂无日志输出')
  } catch (e) {
    console.error(e)
    if (term) {
      term.clear()
      term.write('\x1b[31m获取日志失败\x1b[0m')
    }
  }
}

function handleResize() {
  if (fitAddon && terminalRef.value) {
    fitAddon.fit()
  }
}

function getLogText() {
  if (!term) return ''
  const buffer = term.buffer.active
  const lines: string[] = []
  for (let i = 0; i < buffer.length; i++) {
    const line = buffer.getLine(i)
    if (line) {
      lines.push(line.translateToString(true))
    }
  }
  return lines.join('\n').trim()
}

async function copyLogs() {
  const text = getLogText()
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    copyTip.value = '已复制'
  } catch {
    // fallback
    const ta = document.createElement('textarea')
    ta.value = text
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
    copyTip.value = '已复制'
  }
  setTimeout(() => { copyTip.value = '' }, 1500)
}

function handleClose() {
  cleanup()
  emit('close')
}
</script>

<template>
  <Teleport to="body">
    <div v-if="visible && service" class="modal-overlay" @click.self="handleClose">
      <div class="log-modal">
        <div class="modal-header">
          <h3>日志 - {{ service.name }}</h3>
          <div class="header-actions">
            <span v-if="copyTip" class="copy-tip">{{ copyTip }}</span>
            <button class="refresh-btn" @click="copyLogs">复制全部</button>
            <button class="refresh-btn" @click="loadLogs">刷新</button>
            <button class="close-btn" @click="handleClose">&times;</button>
          </div>
        </div>
        <div class="terminal-wrapper" ref="terminalResizeRef">
          <div class="terminal-container" ref="terminalRef"></div>
        </div>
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

.log-modal {
  background: white;
  border-radius: 12px;
  width: 800px;
  max-width: 95vw;
  height: 75vh;
  max-height: 85vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.15);
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 24px;
  border-bottom: 1px solid #e2e8f0;
  flex-shrink: 0;
}

.modal-header h3 {
  margin: 0;
  font-size: 16px;
  color: #1e293b;
}

.header-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.refresh-btn {
  padding: 4px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 4px;
  background: white;
  color: #64748b;
  font-size: 12px;
  cursor: pointer;
}

.copy-tip {
  font-size: 12px;
  color: #4ade80;
}

.refresh-btn:hover {
  background: #f8fafc;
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

.terminal-wrapper {
  flex: 1;
  padding: 16px;
  overflow: hidden;
  min-height: 0;
}

.terminal-container {
  width: 100%;
  height: 100%;
  background: #1e293b;
  border-radius: 8px;
  overflow: hidden;
}

.terminal-container :deep(.xterm) {
  padding: 12px;
  height: 100%;
}

.terminal-container :deep(.xterm-viewport) {
  overflow-y: auto !important;
}
</style>
