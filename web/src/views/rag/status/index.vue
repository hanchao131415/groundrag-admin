<script setup>
import { onMounted, ref } from 'vue'
import { NAlert, NButton, NCard, NGi, NGrid, NSpace, NSpin, NStatistic, NTag } from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import ragApi from '@/api/rag'

defineOptions({ name: 'RAG 状态' })

const loading = ref(true)
const status = ref({ ready: false, index_loaded: false, chunk_count: 0, department_count: 0, embedding_model: '', errors: [] })

async function refresh() {
  loading.value = true
  try {
    const res = await ragApi.getRagStatus()
    status.value = res.data || status.value
  } catch (e) {
    // status endpoint is public
  } finally {
    loading.value = false
  }
}

onMounted(refresh)
</script>

<template>
  <CommonPage title="RAG 状态">
    <div style="max-width:900px;margin:0 auto;">
      <NSpace vertical :size="16" style="width:100%">
        <NSpace>
          <NButton size="small" @click="refresh" :loading="loading">
            <TheIcon icon="material-symbols:refresh" :size="16" class="mr-1" />
            刷新
          </NButton>
        </NSpace>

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
            <NAlert type="warning" title="初始化告警" style="margin-top:16px">
              <ul style="margin:4px 0;padding-left:20px">
                <li v-for="(e, i) in status.errors" :key="i">{{ e }}</li>
              </ul>
            </NAlert>
          </template>
        </NSpin>
      </NSpace>
    </div>
  </CommonPage>
</template>
