<script setup>
import { h, onMounted, ref } from 'vue'
import { NCard, NDataTable, NGi, NGrid, NModal, NStatistic, NTag, NText, NSpace, NTimeline, NTimelineItem, NButton, NSpin } from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import ragApi from '@/api/rag'

defineOptions({ name: '查询追踪' })

const loading = ref(false)
const stats = ref({ total: 0, ok: 0, error: 0, avg_duration_ms: 0, total_cost_usd: 0, total_tokens: 0 })
const traces = ref([])
const detailVisible = ref(false)
const detailTrace = ref(null)
const pagination = ref({ page: 1, pageSize: 50, itemCount: 0 })

async function refresh() {
  loading.value = true
  try {
    const [tRes, sRes] = await Promise.all([
      ragApi.getTraces({ limit: pagination.value.pageSize, offset: (pagination.value.page - 1) * pagination.value.pageSize }),
      ragApi.getTraceStats(),
    ])
    traces.value = tRes.data?.items || []
    pagination.value.itemCount = tRes.data?.total || 0
    if (sRes.data) stats.value = sRes.data
  } catch (e) {
    window.$message?.error('加载追踪数据失败')
  } finally {
    loading.value = false
  }
}

async function showDetail(row) {
  try {
    const res = await ragApi.getTraceDetail({ trace_id: row.trace_id })
    detailTrace.value = res.data
    detailVisible.value = true
  } catch (e) {
    // ignore
  }
}

function formatMs(ms) { return ms >= 1000 ? (ms / 1000).toFixed(1) + 's' : ms.toFixed(0) + 'ms' }
function formatCost(c) { return c ? '$' + c.toFixed(6) : '-' }

const columns = [
  { title: '时间', key: 'ts', width: 140, render: (r) => r.ts?.replace('T', ' ') || '-' },
  { title: '用户', key: 'user', width: 80 },
  { title: '问题', key: 'question', ellipsis: { tooltip: true }, width: 260 },
  { title: '状态', key: 'status', width: 70,
    render: (r) => h(NTag, { type: r.status === 'ok' ? 'success' : 'error', size: 'small' }, () => r.status),
  },
  { title: '耗时', key: 'total_ms', width: 80, render: (r) => formatMs(r.total_ms) },
  { title: '步骤', key: 'step_count', width: 55 },
  { title: 'Token', key: 'tokens', width: 90, render: (r) => r.tokens?.total || 0 },
  { title: '成本', key: 'cost_usd', width: 100, render: (r) => formatCost(r.cost_usd) },
  { title: '操作', key: 'actions', width: 70,
    render: (r) => h(NButton, { size: 'tiny', quaternary: true, onClick: () => showDetail(r) }, () => '详情'),
  },
]

onMounted(refresh)
</script>

<template>
  <CommonPage title="查询追踪">
    <NSpace vertical :size="16">
      <NSpin :show="loading">
        <NGrid :cols="5" :x-gap="12">
          <NGi><NCard size="small"><NStatistic label="总查询" :value="stats.total || 0" /></NCard></NGi>
          <NGi><NCard size="small"><NStatistic label="成功">
            <NTag type="success" size="small">{{ stats.ok || 0 }}</NTag>
          </NStatistic></NCard></NGi>
          <NGi><NCard size="small"><NStatistic label="失败">
            <NTag :type="stats.error ? 'error' : 'default'" size="small">{{ stats.error || 0 }}</NTag>
          </NStatistic></NCard></NGi>
          <NGi><NCard size="small"><NStatistic label="平均耗时" :value="stats.avg_duration_ms ? formatMs(stats.avg_duration_ms) : '-'" /></NCard></NGi>
          <NGi><NCard size="small"><NStatistic label="累计成本" :value="formatCost(stats.total_cost_usd)" /></NCard></NGi>
        </NGrid>
      </NSpin>

      <NButton size="small" @click="refresh" :loading="loading">
        <TheIcon icon="material-symbols:refresh" :size="16" class="mr-1" />刷新
      </NButton>

      <NDataTable
        :columns="columns"
        :data="traces"
        :pagination="pagination"
        :bordered="false"
        size="small"
        @update:page="(p) => { pagination.page = p; refresh() }"
      />

      <NModal v-model:show="detailVisible" title="Trace 详情" style="width:800px;max-height:80vh" preset="card">
        <template v-if="detailTrace">
          <NSpace vertical>
            <NText>ID: {{ detailTrace.trace_id }} | {{ detailTrace.ts }}</NText>
            <NText>问题: {{ detailTrace.question }}</NText>
            <NText>状态: <NTag :type="detailTrace.status==='ok'?'success':'error'" size="small">{{ detailTrace.status }}</NTag></NText>
            <NText>总耗时: {{ formatMs(detailTrace.total_ms) }} | Token: {{ detailTrace.tokens?.total }} | 成本: {{ formatCost(detailTrace.cost_usd) }}</NText>
            <NText v-if="detailTrace.answer" depth="2">回答: {{ detailTrace.answer }}</NText>

            <NTimeline v-if="detailTrace.steps?.length">
              <NTimelineItem v-for="(s, i) in detailTrace.steps" :key="i" :title="s.name" :time="formatMs(s.ms)">
                <template v-if="s.input"><NText depth="3" style="font-size:12px">输入: {{ s.input }}</NText></template>
                <template v-if="s.output"><NText depth="3" style="font-size:12px">输出: {{ s.output }}</NText></template>
                <template v-if="s.tokens"><NTag size="tiny" type="info">Token: {{ s.tokens.total }}</NTag></template>
              </NTimelineItem>
            </NTimeline>
          </NSpace>
        </template>
      </NModal>
    </NSpace>
  </CommonPage>
</template>
