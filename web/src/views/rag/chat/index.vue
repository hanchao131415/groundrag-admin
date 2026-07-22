<script setup>
import { onActivated, onDeactivated, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  NAlert,
  NButton,
  NCard,
  NCollapse,
  NCollapseItem,
  NEmpty,
  NInput,
  NSpace,
  NTag,
  NText,
  useMessage,
} from 'naive-ui'
import { storeToRefs } from 'pinia'

import CommonPage from '@/components/page/CommonPage.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import { chatStream } from '@/api/rag'
import { useRagStatusStore } from '@/store'
import { formatPercent } from '@/utils/format'
import { shouldShowEmptyChatResult } from '@/utils/rag-chat'
import { shouldSubmitChatShortcut } from '@/utils/rag-ui'

defineOptions({ name: '智能问答' })

const message = useMessage()
const { t } = useI18n()
const ragStatusStore = useRagStatusStore()
const { ready: ragReady } = storeToRefs(ragStatusStore)
const question = ref('')
const loading = ref(false)
const stage = ref('') // '' | 'retrieving' | 'generating'
const answer = ref('')
const sources = ref([])
const traceId = ref('')
const meta = ref(null) // done 事件携带的 usage / duration / cached
// keep-alive 下切走不触发 onUnmounted,用 onActivated/onDeactivated 管理轮询,避免后台泄漏
onMounted(() => ragStatusStore.startPolling())
onActivated(() => ragStatusStore.startPolling())
onDeactivated(() => ragStatusStore.stopPolling())
onUnmounted(() => ragStatusStore.stopPolling())

async function doAsk() {
  if (!question.value.trim()) return
  loading.value = true
  stage.value = 'retrieving'
  answer.value = ''
  sources.value = []
  traceId.value = ''
  meta.value = null
  let streamFailed = false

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
        streamFailed = true
        message.error(
          t('views.rag.chat.generation_failed', {
            error: event.detail || t('views.rag.freshness.unknown_error'),
          })
        )
        break
      }
    }
    if (
      shouldShowEmptyChatResult({
        failed: streamFailed,
        answer: answer.value,
        sourceCount: sources.value.length,
      })
    ) {
      message.info(t('views.rag.chat.empty_result'))
    }
  } catch (e) {
    const status = e.response?.status
    const detail = e.response?.data?.detail || e.message
    if (status === 503) {
      message.warning(t('views.rag.chat.not_ready'))
    } else {
      message.error(t('views.rag.chat.request_failed', { error: detail }))
    }
  } finally {
    loading.value = false
    stage.value = ''
  }
}

function handleQuestionKeydown(event) {
  if (!shouldSubmitChatShortcut(event)) return
  event.preventDefault()
  doAsk()
}
</script>

<template>
  <CommonPage :title="$t('views.rag.chat.title')">
    <div class="chat-shell">
      <NSpace vertical :size="16" style="width: 100%">
        <NAlert v-if="!ragReady" type="warning" :title="$t('views.rag.readiness.not_ready_title')">
          {{ $t('views.rag.readiness.loading_detail') }}
        </NAlert>
        <NCard size="small" class="question-panel">
          <div class="question-composer">
            <NInput
              v-model:value="question"
              type="textarea"
              :autosize="{ minRows: 3, maxRows: 8 }"
              :placeholder="$t('views.rag.chat.question_placeholder')"
              clearable
              class="question-input"
              :disabled="loading || !ragReady"
              @keydown="handleQuestionKeydown"
            />
            <NButton
              type="primary"
              :loading="loading"
              :disabled="!ragReady"
              style="min-width: 100px"
              @click="doAsk"
            >
              <TheIcon icon="material-symbols:send" :size="18" class="mr-1" />
              {{ $t('views.rag.chat.ask') }}
            </NButton>
          </div>
        </NCard>

        <NCard v-if="answer || loading" class="answer-panel">
          <template #header>
            <NSpace align="center" justify="space-between">
              <NSpace align="center" :size="8">
                <NText strong style="font-size: 16px">{{ $t('views.rag.chat.answer') }}</NText>
                <NTag v-if="stage === 'retrieving'" size="tiny" type="warning" :bordered="false">
                  {{ $t('views.rag.chat.retrieving') }}
                </NTag>
                <NTag v-else-if="stage === 'generating'" size="tiny" type="info" :bordered="false">
                  {{ $t('views.rag.chat.generating') }}
                </NTag>
                <NTag v-if="traceId === 'cache-hit'" size="tiny" type="success" :bordered="false">
                  {{ $t('views.rag.chat.cache_hit') }}
                </NTag>
              </NSpace>
              <NSpace :size="8" align="center">
                <template v-if="traceId && traceId !== 'cache-hit'">
                  <NTag size="tiny" type="info" :bordered="false">{{ traceId.slice(0, 8) }}</NTag>
                </template>
                <template v-if="meta?.usage?.total">
                  <NText depth="3" style="font-size: 12px">{{ meta.usage.total }} tokens</NText>
                </template>
              </NSpace>
            </NSpace>
          </template>
          <div v-if="loading && !answer" class="waiting-flow">
            <span class="is-active waiting-step">{{ $t('views.rag.chat.step_understand') }}</span>
            <TheIcon icon="material-symbols:arrow-forward" :size="20" class="waiting-arrow" />
            <span class="waiting-step" :class="{ 'is-active': stage === 'retrieving' }">
              {{ $t('views.rag.chat.step_retrieve') }}
            </span>
            <TheIcon icon="material-symbols:arrow-forward" :size="20" class="waiting-arrow" />
            <span class="waiting-step" :class="{ 'is-active': stage === 'generating' }">
              {{ $t('views.rag.chat.step_generate') }}
            </span>
          </div>
          <div v-else class="answer-content">
            <NText style="white-space: pre-wrap; line-height: 2; font-size: 15px">
              {{ answer }}<span v-if="stage === 'generating'" class="cursor-blink">▍</span>
            </NText>
          </div>
        </NCard>

        <NCollapse v-if="sources.length > 0" display-arrow class="source-collapse">
          <NCollapseItem name="sources">
            <template #header>
              {{ $t('views.rag.chat.sources', { count: sources.length }) }}
            </template>
            <NSpace vertical :size="10">
              <NCard v-for="(src, idx) in sources" :key="idx" size="small" embedded>
                <template #header>
                  <NSpace align="center" justify="space-between">
                    <NText strong style="font-size: 13px">
                      {{ src.source || $t('views.rag.chat.unknown_source') }}
                    </NText>
                    <NSpace :size="6">
                      <NTag v-if="src.department" size="tiny" type="info" :bordered="false">
                        {{ src.department }}
                      </NTag>
                      <NTag v-if="src.score != null" size="tiny" type="success" :bordered="false">
                        {{ formatPercent(src.score) }}
                      </NTag>
                    </NSpace>
                  </NSpace>
                </template>
                <NText depth="2" class="source-content">
                  {{ src.content?.slice(0, 300) }}{{ src.content?.length > 300 ? '...' : '' }}
                </NText>
              </NCard>
            </NSpace>
          </NCollapseItem>
        </NCollapse>

        <!-- 空状态 -->
        <div
          v-if="!answer && !loading && !sources.length"
          style="padding: 80px 0; text-align: center"
        >
          <NEmpty :description="$t('views.rag.chat.empty_description')" />
        </div>
      </NSpace>
    </div>
  </CommonPage>
</template>

<style scoped>
.chat-shell {
  width: min(100%, 960px);
  margin: 0 auto;
}

.question-panel,
.answer-panel {
  border-radius: 6px;
}

.question-composer {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: end;
  gap: 12px;
}

.question-input {
  min-width: 0;
}

.answer-panel {
  border-top: 3px solid var(--primary-color);
}

.answer-content {
  min-height: 120px;
}

.waiting-flow {
  display: flex;
  min-height: 120px;
  align-items: center;
  justify-content: center;
  gap: 12px;
}

.waiting-step {
  color: #8a969c;
  font-size: 13px;
  transition: color 0.2s ease, font-weight 0.2s ease;
}

.waiting-step.is-active {
  color: var(--primary-color);
  font-weight: 600;
}

.waiting-arrow {
  color: #aeb8bd;
  animation: arrow-pulse 1.2s ease-in-out infinite;
}

.source-collapse {
  padding: 4px 12px;
  border-top: 1px solid rgba(128, 128, 128, 0.18);
  border-bottom: 1px solid rgba(128, 128, 128, 0.18);
}

.source-content {
  white-space: pre-wrap;
  font-size: 13px;
  line-height: 1.7;
}

.cursor-blink {
  animation: blink 1s step-end infinite;
  color: var(--primary-color);
}
@keyframes blink {
  0%,
  50% {
    opacity: 1;
  }
  51%,
  100% {
    opacity: 0;
  }
}
@keyframes arrow-pulse {
  0%,
  100% {
    transform: translateX(0);
    opacity: 0.45;
  }
  50% {
    transform: translateX(4px);
    opacity: 1;
  }
}

@media (max-width: 640px) {
  .question-composer {
    grid-template-columns: 1fr;
  }

  .question-composer :deep(.n-button) {
    width: 100%;
  }

  .waiting-flow {
    gap: 6px;
  }

  .waiting-step {
    font-size: 12px;
  }
}
</style>
