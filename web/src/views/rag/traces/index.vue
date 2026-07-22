<script setup>
import { computed, h, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  NButton,
  NCard,
  NDataTable,
  NDivider,
  NEmpty,
  NGi,
  NGrid,
  NModal,
  NSpace,
  NSpin,
  NStatistic,
  NTag,
  NText,
  NTimeline,
  NTimelineItem,
} from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import ragApi from '@/api/rag'
import { formatCost, formatMs, formatPercent } from '@/utils/format'
import { normalizeTraceSources } from '@/utils/rag-ui'

defineOptions({ name: '查询追踪' })

const loading = ref(false)
const { t } = useI18n()
const stats = ref({
  total: 0,
  ok: 0,
  error: 0,
  avg_duration_ms: 0,
  total_cost_usd: 0,
  total_tokens: 0,
})
const traces = ref([])
const detailVisible = ref(false)
const detailTrace = ref(null)
const pagination = ref({ page: 1, pageSize: 50, itemCount: 0 })
const detailSources = computed(() => normalizeTraceSources(detailTrace.value))

async function refresh() {
  loading.value = true
  try {
    const [tRes, sRes] = await Promise.all([
      ragApi.getTraces({
        limit: pagination.value.pageSize,
        offset: (pagination.value.page - 1) * pagination.value.pageSize,
      }),
      ragApi.getTraceStats(),
    ])
    traces.value = tRes.data?.items || []
    pagination.value.itemCount = tRes.data?.total || 0
    if (sRes.data) stats.value = sRes.data
  } catch (e) {
    window.$message?.error(t('views.rag.traces.load_failed'))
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
    window.$message?.error(
      t('views.rag.traces.detail_failed', { error: e.response?.data?.detail || e.message })
    )
  }
}

const columns = [
  {
    title: t('views.rag.traces.time'),
    key: 'ts',
    width: 140,
    render: (r) => r.ts?.replace('T', ' ') || '-',
  },
  { title: t('views.rag.traces.user'), key: 'user', width: 80 },
  {
    title: t('views.rag.traces.question'),
    key: 'question',
    ellipsis: { tooltip: true },
    width: 260,
  },
  {
    title: t('views.rag.traces.status'),
    key: 'status',
    width: 70,
    render: (r) =>
      h(NTag, { type: r.status === 'ok' ? 'success' : 'error', size: 'small' }, () => r.status),
  },
  {
    title: t('views.rag.traces.duration'),
    key: 'total_ms',
    width: 80,
    render: (r) => formatMs(r.total_ms),
  },
  { title: t('views.rag.traces.steps'), key: 'step_count', width: 55 },
  { title: 'Token', key: 'tokens', width: 90, render: (r) => r.tokens?.total || 0 },
  {
    title: t('views.rag.traces.cost'),
    key: 'cost_usd',
    width: 100,
    render: (r) => formatCost(r.cost_usd),
  },
  {
    title: t('views.rag.traces.actions'),
    key: 'actions',
    width: 70,
    render: (r) =>
      h(NButton, { size: 'tiny', quaternary: true, onClick: () => showDetail(r) }, () =>
        t('views.rag.traces.detail')
      ),
  },
]

onMounted(refresh)
</script>

<template>
  <CommonPage :title="$t('views.rag.traces.title')">
    <NSpace vertical :size="16">
      <NSpin :show="loading">
        <NGrid :cols="5" :x-gap="12">
          <NGi
            ><NCard size="small"
              ><NStatistic
                :label="$t('views.rag.traces.total_queries')"
                :value="stats.total || 0" /></NCard
          ></NGi>
          <NGi
            ><NCard size="small"
              ><NStatistic :label="$t('views.rag.traces.succeeded')">
                <NTag type="success" size="small">{{ stats.ok || 0 }}</NTag>
              </NStatistic></NCard
            ></NGi
          >
          <NGi
            ><NCard size="small"
              ><NStatistic :label="$t('views.rag.traces.failed')">
                <NTag :type="stats.error ? 'error' : 'default'" size="small">{{
                  stats.error || 0
                }}</NTag>
              </NStatistic></NCard
            ></NGi
          >
          <NGi
            ><NCard size="small"
              ><NStatistic
                :label="$t('views.rag.traces.avg_duration')"
                :value="stats.avg_duration_ms ? formatMs(stats.avg_duration_ms) : '-'" /></NCard
          ></NGi>
          <NGi
            ><NCard size="small"
              ><NStatistic
                :label="$t('views.rag.traces.total_cost')"
                :value="formatCost(stats.total_cost_usd)" /></NCard
          ></NGi>
        </NGrid>
      </NSpin>

      <NButton size="small" :loading="loading" @click="refresh">
        <TheIcon icon="material-symbols:refresh" :size="16" class="mr-1" />{{
          $t('views.rag.traces.refresh')
        }}
      </NButton>

      <NDataTable
        :columns="columns"
        :data="traces"
        :pagination="pagination"
        :bordered="false"
        size="small"
        @update:page="
          (p) => {
            pagination.page = p
            refresh()
          }
        "
      />

      <NModal
        v-model:show="detailVisible"
        :title="$t('views.rag.traces.detail_title')"
        class="trace-modal"
        preset="card"
      >
        <template v-if="detailTrace">
          <div class="trace-detail">
            <section>
              <h3>{{ $t('views.rag.traces.summary') }}</h3>
              <NGrid responsive="screen" :cols="4" :x-gap="12" :y-gap="12">
                <NGi
                  ><span class="detail-label">Trace ID</span
                  ><strong>{{ detailTrace.trace_id }}</strong></NGi
                >
                <NGi
                  ><span class="detail-label">{{ $t('views.rag.traces.time') }}</span
                  ><strong>{{ detailTrace.ts?.replace('T', ' ') || '-' }}</strong></NGi
                >
                <NGi
                  ><span class="detail-label">{{ $t('views.rag.traces.status') }}</span
                  ><NTag :type="detailTrace.status === 'ok' ? 'success' : 'error'" size="small">{{
                    detailTrace.status
                  }}</NTag></NGi
                >
                <NGi
                  ><span class="detail-label">{{ $t('views.rag.traces.user') }}</span
                  ><strong>{{ detailTrace.user || '-' }}</strong></NGi
                >
                <NGi
                  ><span class="detail-label">{{ $t('views.rag.traces.duration') }}</span
                  ><strong>{{ formatMs(detailTrace.total_ms) }}</strong></NGi
                >
                <NGi
                  ><span class="detail-label">Token</span
                  ><strong>{{ detailTrace.tokens?.total || 0 }}</strong></NGi
                >
                <NGi
                  ><span class="detail-label">{{ $t('views.rag.traces.cost') }}</span
                  ><strong>{{ formatCost(detailTrace.cost_usd) }}</strong></NGi
                >
                <NGi
                  ><span class="detail-label">{{ $t('views.rag.traces.source_count') }}</span
                  ><strong>{{ detailSources.length }}</strong></NGi
                >
              </NGrid>
            </section>
            <NDivider />
            <section>
              <h3>{{ $t('views.rag.traces.qa') }}</h3>
              <div class="text-block">
                <span class="detail-label">{{ $t('views.rag.traces.question') }}</span
                >{{ detailTrace.question || '-' }}
              </div>
              <div class="text-block">
                <span class="detail-label">{{ $t('views.rag.traces.answer') }}</span
                >{{ detailTrace.answer || '-' }}
              </div>
              <div v-if="detailTrace.error" class="text-block is-error">
                <span class="detail-label">{{ $t('views.rag.traces.error') }}</span
                >{{ detailTrace.error }}
              </div>
            </section>
            <NDivider />
            <section>
              <h3>{{ $t('views.rag.traces.timeline') }}</h3>
              <NTimeline v-if="detailTrace.steps?.length">
                <NTimelineItem
                  v-for="(s, i) in detailTrace.steps"
                  :key="i"
                  :title="s.name"
                  :time="formatMs(s.ms)"
                >
                  <NSpace vertical :size="4">
                    <NText v-if="s.input" depth="3" class="step-text"
                      >{{ $t('views.rag.traces.input') }}: {{ s.input }}</NText
                    >
                    <NText v-if="s.output" depth="3" class="step-text"
                      >{{ $t('views.rag.traces.output') }}: {{ s.output }}</NText
                    >
                    <template v-if="s.tokens"
                      ><NTag size="tiny" type="info">Token: {{ s.tokens.total }}</NTag></template
                    >
                  </NSpace>
                </NTimelineItem>
              </NTimeline>
              <NEmpty v-else :description="$t('views.rag.traces.no_steps')" />
            </section>
            <NDivider />
            <section>
              <h3>{{ $t('views.rag.traces.sources') }}</h3>
              <div v-if="detailSources.length" class="source-list">
                <article
                  v-for="(source, index) in detailSources"
                  :key="`${source.source}-${index}`"
                  class="source-item"
                >
                  <div class="source-heading">
                    <strong>{{ source.source || $t('views.rag.chat.unknown_source') }}</strong
                    ><NSpace :size="6"
                      ><NTag v-if="source.department" size="tiny" type="info">{{
                        source.department
                      }}</NTag
                      ><NTag v-if="source.score != null" size="tiny" type="success">{{
                        formatPercent(source.score)
                      }}</NTag></NSpace
                    >
                  </div>
                  <NText depth="2" class="source-excerpt">{{ source.excerpt || '-' }}</NText>
                </article>
              </div>
              <NEmpty v-else :description="$t('views.rag.traces.no_sources')" />
            </section>
          </div>
        </template>
      </NModal>
    </NSpace>
  </CommonPage>
</template>

<style scoped>
:deep(.trace-modal) {
  width: min(960px, calc(100vw - 32px));
  max-height: 86vh;
}
:deep(.trace-modal .n-card__content) {
  max-height: calc(86vh - 72px);
  overflow-y: auto;
}
.trace-detail h3 {
  margin: 0 0 12px;
  font-size: 15px;
}
.detail-label {
  display: block;
  margin-bottom: 4px;
  color: #7b878d;
  font-size: 12px;
}
.text-block {
  margin-top: 10px;
  padding: 12px;
  border-left: 3px solid rgba(24, 160, 88, 0.55);
  background: rgba(128, 128, 128, 0.06);
  white-space: pre-wrap;
  line-height: 1.7;
}
.text-block.is-error {
  border-left-color: #d03050;
}
.step-text {
  display: block;
  white-space: pre-wrap;
  font-size: 12px;
}
.source-list {
  display: grid;
  gap: 10px;
}
.source-item {
  padding: 12px 0;
  border-bottom: 1px solid rgba(128, 128, 128, 0.18);
}
.source-item:last-child {
  border-bottom: 0;
}
.source-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.source-excerpt {
  display: block;
  margin-top: 8px;
  white-space: pre-wrap;
  line-height: 1.65;
}
@media (max-width: 640px) {
  .source-heading {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
