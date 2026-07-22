<script setup>
import { onActivated, onDeactivated, onMounted, onUnmounted, ref } from 'vue'
import {
  NAlert,
  NButton,
  NCard,
  NEmpty,
  NInput,
  NInputNumber,
  NSpace,
  NSpin,
  NTag,
  NText,
  useMessage,
} from 'naive-ui'
import { storeToRefs } from 'pinia'

import CommonPage from '@/components/page/CommonPage.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import ragApi from '@/api/rag'
import { useRagStatusStore } from '@/store'
import { formatPercent } from '@/utils/format'

defineOptions({ name: '知识搜索' })

const message = useMessage()
const ragStatusStore = useRagStatusStore()
const { ready: ragReady } = storeToRefs(ragStatusStore)
const query = ref('')
const topK = ref(5)
const loading = ref(false)
const results = ref([])
const searched = ref(false)

onMounted(() => ragStatusStore.startPolling())
onActivated(() => ragStatusStore.startPolling())
onDeactivated(() => ragStatusStore.stopPolling())
onUnmounted(() => ragStatusStore.stopPolling())

async function doSearch() {
  if (!query.value.trim()) return
  loading.value = true
  searched.value = true
  try {
    const res = await ragApi.search({ query: query.value, top_k: topK.value })
    results.value = res.data?.results || []
    if (results.value.length === 0) {
      message.info('未找到相关结果')
    }
  } catch (e) {
    message.error('搜索失败: ' + (e.response?.data?.detail || e.message))
    results.value = []
  } finally {
    loading.value = false
  }
}

function highlightScore(score) {
  return formatPercent(score)
}
</script>

<template>
  <CommonPage title="知识搜索">
    <div style="max-width: 900px; margin: 0 auto">
      <NSpace vertical :size="16" style="width: 100%">
        <NAlert v-if="!ragReady" type="warning" :title="$t('views.rag.readiness.not_ready_title')">
          {{ $t('views.rag.readiness.loading_detail') }}
        </NAlert>
        <NCard size="small">
          <NSpace align="center">
            <NInput
              v-model:value="query"
              placeholder="输入关键词搜索知识库..."
              clearable
              :disabled="!ragReady"
              style="width: 400px"
              @keyup.enter="doSearch"
            />
            <NInputNumber v-model:value="topK" :min="1" :max="20" style="width: 80px" />
            <NText depth="3" style="white-space: nowrap">条结果</NText>
            <NButton type="primary" :loading="loading" :disabled="!ragReady" @click="doSearch">
              <TheIcon icon="material-symbols:search" :size="18" class="mr-1" />
              搜索
            </NButton>
          </NSpace>
        </NCard>

        <NSpin :show="loading">
          <div v-if="searched && results.length === 0 && !loading" style="padding: 60px 0">
            <NEmpty description="未找到匹配的知识内容" />
          </div>

          <NSpace vertical :size="12" style="width: 100%">
            <NCard v-for="(item, idx) in results" :key="idx" size="small" hoverable>
              <template #header>
                <NSpace align="center" justify="space-between">
                  <NText strong>{{ item.source || '未知来源' }}</NText>
                  <NSpace>
                    <NTag v-if="item.department" size="small" type="info">{{
                      item.department
                    }}</NTag>
                    <NTag v-if="item.score != null" size="small" type="success">
                      {{ highlightScore(item.score) }}
                    </NTag>
                  </NSpace>
                </NSpace>
              </template>
              <NText depth="2" style="white-space: pre-wrap; line-height: 1.8">
                {{ item.content?.slice(0, 500) }}{{ item.content?.length > 500 ? '...' : '' }}
              </NText>
            </NCard>
          </NSpace>
        </NSpin>
      </NSpace>
    </div>
  </CommonPage>
</template>
