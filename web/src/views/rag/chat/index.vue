<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { NAlert, NButton, NCard, NDivider, NEmpty, NInput, NSpace, NSpin, NTag, NText, useMessage } from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import ragApi from '@/api/rag'

defineOptions({ name: '智能问答' })

const message = useMessage()
const question = ref('')
const loading = ref(false)
const answer = ref('')
const sources = ref([])
const traceId = ref('')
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
  answer.value = ''
  sources.value = []
  traceId.value = ''
  try {
    const res = await ragApi.chat({ question: question.value, top_k: 3 })
    answer.value = res.data?.answer || '(无回答)'
    sources.value = res.data?.sources || []
    traceId.value = res.data?.trace_id || ''
  } catch (e) {
    const detail = e.response?.data?.detail || e.message
    if (e.response?.status === 503) {
      message.warning('RAG 服务未就绪，请先构建知识库索引')
    } else {
      message.error('问答失败: ' + detail)
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <CommonPage title="智能问答">
    <div style="max-width:900px;margin:0 auto;">
      <NSpace vertical :size="16" style="width:100%">
        <NAlert v-if="!ragReady" type="warning" title="RAG 未就绪" style="margin-bottom:12px">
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

        <NSpin :show="loading">
          <div v-if="!answer && !loading" style="padding:80px 0;text-align:center">
            <NEmpty description="输入问题开始与知识库对话" />
          </div>

          <NCard v-if="answer" size="small">
            <template #header>
              <NSpace align="center" justify="space-between">
                <NText strong style="font-size:16px">回答</NText>
                <NTag v-if="traceId && traceId !== 'cache-hit'" size="tiny" type="info">
                  {{ traceId.slice(0, 8) }}
                </NTag>
                <NTag v-if="traceId === 'cache-hit'" size="tiny" type="success">缓存命中</NTag>
              </NSpace>
            </template>
            <NText style="white-space:pre-wrap;line-height:2;font-size:15px">
              {{ answer }}
            </NText>
          </NCard>

          <template v-if="sources.length > 0">
            <NDivider>参考来源</NDivider>
            <NCard v-for="(src, idx) in sources" :key="idx" size="small" hoverable>
              <template #header>
                <NSpace align="center" justify="space-between">
                  <NText strong style="font-size:13px">{{ src.source }}</NText>
                  <NTag v-if="src.score != null" size="tiny" type="success">
                    {{ (src.score * 100).toFixed(0) }}%
                  </NTag>
                </NSpace>
              </template>
              <NText depth="2" style="font-size:13px;white-space:pre-wrap">
                {{ src.content?.slice(0, 400) }}{{ src.content?.length > 400 ? '...' : '' }}
              </NText>
            </NCard>
          </template>
        </NSpin>
      </NSpace>
    </div>
  </CommonPage>
</template>
