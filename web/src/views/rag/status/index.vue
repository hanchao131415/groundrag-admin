<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { NAlert, NButton, NCard, NGi, NGrid, NSpace, NSpin, NStatistic, NTag } from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import ragApi from '@/api/rag'

defineOptions({ name: 'RAG 状态' })

const loading = ref(true)
const building = ref(false)
const status = ref({ ready: false, index_loaded: false, chunk_count: 0, department_count: 0, embedding_model: '', errors: [] })
let timer = null
let pollCount = 0
const MAX_POLL = 30

async function buildIndex() {
  building.value = true
  try {
    const res = await ragApi.buildIndex()
    const d = res.data || {}
    window.$message?.success('索引构建完成: ' + (d.chunks || 0) + ' 个块')
    await refresh()
  } catch (e) {
    window.$message?.error('构建失败: ' + (e.response?.data?.detail || e.message))
  } finally { building.value = false }
}

async function refresh() {
  try {
    const res = await ragApi.getRagStatus()
    status.value = res.data || status.value
  } catch (e) { /* status endpoint is public */ }
  finally { loading.value = false; pollCount++ }
  if (status.value.ready || pollCount >= MAX_POLL) {
    if (timer) { clearInterval(timer); timer = null }
  }
}

onMounted(() => { refresh(); timer = setInterval(refresh, 3000) })
onUnmounted(() => { if (timer) clearInterval(timer) })
</script>

<template>
  <CommonPage title="RAG 状态">
    <div style="max-width:900px;margin:0 auto;">
      <NSpace vertical :size="16" style="width:100%">
        <NSpace align="center">
          <NButton size="small" @click="refresh" :loading="loading">
            <TheIcon icon="material-symbols:refresh" :size="16" class="mr-1" />刷新
          </NButton>
          <NButton size="small" type="primary" @click="buildIndex" :loading="building" :disabled="building">
            <TheIcon icon="material-symbols:build" :size="16" class="mr-1" />构建索引
          </NButton>
          <NTag v-if="!status.ready" type="warning" size="small">
            <TheIcon icon="material-symbols:sync" :size="14" class="mr-1" />等待 RAG 就绪中...
          </NTag>
          <NTag v-if="status.ready" type="success" size="small">
            <TheIcon icon="material-symbols:check-circle" :size="14" class="mr-1" />RAG 已就绪
          </NTag>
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
            <NAlert type="warning" title="初始化警告" style="margin-top:16px">
              <template #default>
                <div v-for="(e, i) in status.errors" :key="i"
                     style="padding:4px 0;word-break:break-all;line-height:1.6;font-size:13px">
                  {{ i + 1 }}. {{ e }}
                </div>
              </template>
            </NAlert>
            <NAlert v-if="status.errors.some(e => e.includes('Python 3.13'))" type="info" style="margin-top:8px" title="解决方法">
              当前 Python 版本不兼容。请在项目目录执行：
              <br/><code>uv python install 3.13</code>
              <br/><code>uv sync</code>
              <br/>然后重启应用。
            </NAlert>
          </template>
        </NSpin>
      </NSpace>
    </div>
  </CommonPage>
</template>
