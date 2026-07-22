<script setup>
import { computed, onActivated, onDeactivated, onMounted, onUnmounted, ref } from 'vue'
import { NAlert, NButton, NCard, NGi, NGrid, NSpace, NSpin, NStatistic, NTag } from 'naive-ui'
import { storeToRefs } from 'pinia'

import CommonPage from '@/components/page/CommonPage.vue'
import TheIcon from '@/components/icon/TheIcon.vue'
import IndexFreshnessAlert from '@/components/rag/IndexFreshnessAlert.vue'

import ragApi from '@/api/rag'
import { useRagStatusStore } from '@/store'
import { ragReadiness } from '@/utils/rag-freshness'

defineOptions({ name: 'RAG 状态' })

const building = ref(false)
const ragStatusStore = useRagStatusStore()
const { loading, status } = storeToRefs(ragStatusStore)
const readiness = computed(() => ragReadiness(status.value))

async function buildIndex() {
  building.value = true
  try {
    const res = await ragApi.buildIndex()
    const d = res.data || {}
    window.$message?.success('索引构建完成: ' + (d.chunks || 0) + ' 个块')
    await ragStatusStore.refresh()
  } catch (e) {
    window.$message?.error('构建失败: ' + (e.response?.data?.detail || e.message))
  } finally {
    building.value = false
  }
}

// keep-alive 下切走不触发 onUnmounted,用 onActivated/onDeactivated 管理轮询,避免后台泄漏
onMounted(() => ragStatusStore.startPolling())
onActivated(() => ragStatusStore.startPolling())
onDeactivated(() => ragStatusStore.stopPolling())
onUnmounted(() => ragStatusStore.stopPolling())
</script>

<template>
  <CommonPage title="RAG 状态">
    <div style="max-width: 900px; margin: 0 auto">
      <NSpace vertical :size="16" style="width: 100%">
        <NSpace align="center">
          <NButton size="small" :loading="loading" @click="ragStatusStore.refresh">
            <TheIcon icon="material-symbols:refresh" :size="16" class="mr-1" />刷新
          </NButton>
          <NTag :type="readiness.type" size="small">
            <TheIcon
              :icon="
                readiness.state === 'fully_ready'
                  ? 'material-symbols:check-circle'
                  : 'material-symbols:info'
              "
              :size="14"
              class="mr-1"
            />{{ $t(readiness.labelKey) }}
          </NTag>
        </NSpace>

        <IndexFreshnessAlert
          :status="status"
          :building="building"
          :show-build-action="true"
          @build="buildIndex"
        />

        <NSpin :show="loading">
          <NGrid :cols="3" :x-gap="12" :y-gap="12">
            <NGi>
              <NCard size="small">
                <NStatistic label="就绪状态">
                  <NTag :type="status.ready ? 'success' : 'error'" size="medium">
                    {{ status.ready ? '就绪' : '未就绪' }}
                  </NTag>
                </NStatistic>
              </NCard>
            </NGi>
            <NGi>
              <NCard size="small">
                <NStatistic label="索引状态">
                  <NTag :type="status.index_loaded ? 'success' : 'warning'" size="medium">
                    {{ status.index_loaded ? '已加载' : '未加载' }}
                  </NTag>
                </NStatistic>
              </NCard>
            </NGi>
            <NGi>
              <NCard size="small">
                <NStatistic label="文档块数" :value="status.chunk_count" />
              </NCard>
            </NGi>
            <NGi>
              <NCard size="small">
                <NStatistic label="部门索引数" :value="status.department_count" />
              </NCard>
            </NGi>
            <NGi :span="2">
              <NCard size="small">
                <NStatistic label="嵌入模型" :value="status.embedding_model || '—'" />
              </NCard>
            </NGi>
          </NGrid>

          <template v-if="status.errors && status.errors.length > 0">
            <NAlert type="warning" title="初始化警告" style="margin-top: 16px">
              <template #default>
                <div
                  v-for="(e, i) in status.errors"
                  :key="i"
                  style="padding: 4px 0; word-break: break-all; line-height: 1.6; font-size: 13px"
                >
                  {{ i + 1 }}. {{ e }}
                </div>
              </template>
            </NAlert>
            <NAlert
              v-if="status.errors.some((e) => e.includes('依赖版本不匹配'))"
              type="info"
              style="margin-top: 8px"
              title="解决方法"
            >
              RAG 依赖可能未正确安装。请在项目目录执行：
              <br /><code>uv sync --extra rag</code> <br />然后重启应用。
            </NAlert>
          </template>
        </NSpin>
      </NSpace>
    </div>
  </CommonPage>
</template>
