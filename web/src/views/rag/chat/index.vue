<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { NAlert, NButton, NCard, NDivider, NEmpty, NInput, NSpace, NSpin, NTag, NText, useMessage } from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import ragApi, { chatStream } from '@/api/rag'
import { formatPercent } from '@/utils/format'

defineOptions({ name: '智能问答' })

const message = useMessage()
const question = ref('')
const loading = ref(false)
const stage = ref('')          // '' | 'retrieving' | 'generating'
const answer = ref('')
const sources = ref([])
const traceId = ref('')
const meta = ref(null)         // done 事件携带的 usage / duration / cached
const ragReady = ref(false)
let pollTimer = null

onMounted(async () => {
  pollTimer = setInterval(async () => {
    try { const r = await ragApi.getRagStatus(); ragReady.value = r.data?.ready || false }
    catch { ragReady.value = false }
    if (ragReady.value && pollTimer) { clearInterval(pollTimer); pollTimer = null }
  }, 3000)
})
onUnmounted(() => { if (pollTimer) { clearInterval(pollTimer); pollTimer = null } })

async function doAsk() {
  if (!question.value.trim()) return
  loading.value = true
  stage.value = 'retrieving'
  answer.value = ''
  sources.value = []
  traceId.value = ''
  meta.value = null

  try {
    for await (const event of chatStream(question.value, 3)) {
      if (event.type === 'sources') {
        sources.value = event.sources || []
        stage.value = 'generating'
      } else if (event.type === 'token') {
        answer.value += event.text
      } else if (event.type === 'done') {
        traceId.value = event.trace_id || ''
        meta.value = event
        if (event.cached && event.answer) answer.value = event.answer
      } else if (event.type === 'error') {
        message.error('生成失败: ' + (event.detail || '未知错误'))
        break
      }
    }
    if (!answer.value && !sources.value.length) {
      message.info('未检索到相关内容')
    }
  } catch (e) {
    const status = e.response?.status
    const detail = e.response?.data?.detail || e.message
    if (status === 503) {
      message.warning('RAG 服务未就绪,请先构建知识库索引')
    } else {
      message.error('问答失败: ' + detail)
    }
  } finally {
    loading.value = false
    stage.value = ''
  }
}
</script>

<template>
  <CommonPage title="智能问答">
    <div style="max-width:900px;margin:0 auto;">
      <NSpace vertical :size="16" style="width:100%">
        <NAlert v-if="!ragReady" type="warning" title="RAG 未就绪">
          嵌入模型或索引正在后台加载中，请稍候。页面每 3 秒自动检查状态，就绪后可正常提问。
        </NAlert>
        <NCard size="small">
          <NSpace align="center" style="width:100%">
            <NInput
              v-model:value="question"
              placeholder="输入问题，基于知识库内容回答..."
              clearable
              style="flex:1"
              :disabled="loading || !ragReady"
              @keyup.enter="doAsk"
            />
            <NButton type="primary" :loading="loading" :disabled="!ragReady" @click="doAsk" style="min-width:100px">
              <TheIcon icon="material-symbols:send" :size="18" class="mr-1" />
              提问
            </NButton>
          </NSpace>
        </NCard>

        <!-- 检索阶段:来源卡片先到位 -->
        <template v-if="sources.length > 0">
          <NDivider>参考来源 · {{ sources.length }} 条</NDivider>
          <NCard v-for="(src, idx) in sources" :key="idx" size="small" hoverable>
            <template #header>
              <NSpace align="center" justify="space-between">
                <NText strong style="font-size:13px">{{ src.source || '未知来源' }}</NText>
                <NSpace :size="6">
                  <NTag v-if="src.department" size="tiny" type="info" :bordered="false">{{ src.department }}</NTag>
                  <NTag v-if="src.score != null" size="tiny" type="success" :bordered="false">
                    {{ formatPercent(src.score) }}
                  </NTag>
                </NSpace>
              </NSpace>
            </template>
            <NText depth="2" style="font-size:13px;white-space:pre-wrap">
              {{ src.content?.slice(0, 300) }}{{ src.content?.length > 300 ? '...' : '' }}
            </NText>
          </NCard>
        </template>

        <!-- 生成阶段:逐字流入的回答 -->
        <NCard v-if="answer || loading">
          <template #header>
            <NSpace align="center" justify="space-between">
              <NSpace align="center" :size="8">
                <NText strong style="font-size:16px">回答</NText>
                <NTag v-if="stage === 'retrieving'" size="tiny" type="warning" :bordered="false">检索中…</NTag>
                <NTag v-else-if="stage === 'generating'" size="tiny" type="info" :bordered="false">生成中…</NTag>
                <NTag v-if="traceId === 'cache-hit'" size="tiny" type="success" :bordered="false">缓存命中</NTag>
              </NSpace>
              <NSpace :size="8" align="center">
                <template v-if="traceId && traceId !== 'cache-hit'">
                  <NTag size="tiny" type="info" :bordered="false">{{ traceId.slice(0, 8) }}</NTag>
                </template>
                <template v-if="meta?.usage?.total">
                  <NText depth="3" style="font-size:12px">{{ meta.usage.total }} tokens</NText>
                </template>
              </NSpace>
            </NSpace>
          </template>
          <NSpin :show="loading && !answer">
            <NText v-if="!answer && loading" depth="3" style="font-size:13px">正在检索知识库…</NText>
            <NText v-else style="white-space:pre-wrap;line-height:2;font-size:15px">
              {{ answer }}<span v-if="stage === 'generating'" class="cursor-blink">▍</span>
            </NText>
          </NSpin>
        </NCard>

        <!-- 空状态 -->
        <div v-if="!answer && !loading && !sources.length" style="padding:80px 0;text-align:center">
          <NEmpty description="输入问题开始与知识库对话" />
        </div>
      </NSpace>
    </div>
  </CommonPage>
</template>

<style scoped>
.cursor-blink {
  animation: blink 1s step-end infinite;
  color: var(--primary-color);
}
@keyframes blink {
  0%, 50% { opacity: 1; }
  51%, 100% { opacity: 0; }
}
</style>
