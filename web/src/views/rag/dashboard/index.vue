<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  NButton,
  NCard,
  NEmpty,
  NGi,
  NGrid,
  NSpace,
  NSpin,
  NStatistic,
  NTag,
  NText,
} from 'naive-ui'

import ragApi from '@/api/rag'
import TheIcon from '@/components/icon/TheIcon.vue'
import CommonPage from '@/components/page/CommonPage.vue'
import { formatCost, formatMs } from '@/utils/format'
import RagTrendChart from './RagTrendChart.vue'

defineOptions({ name: 'RagDashboard' })

const { t } = useI18n()
const loading = ref(false)
const data = ref(null)

const operational = computed(() => data.value?.operational || {})
const tokenUsage = computed(() => data.value?.token_usage || {})
const daily = computed(() => data.value?.daily || [])

const cost7d = computed(() => daily.value.reduce((sum, d) => sum + (d.cost_usd || 0), 0))

async function refresh() {
  loading.value = true
  try {
    const response = await ragApi.getDashboard()
    data.value = response.data
  } catch (error) {
    window.$message?.error(t('views.rag.dashboard.load_failed'))
  } finally {
    loading.value = false
  }
}

onMounted(refresh)
</script>

<template>
  <CommonPage :title="$t('views.rag.dashboard.title')">
    <template #action>
      <NButton size="small" :loading="loading" @click="refresh">
        <TheIcon icon="material-symbols:refresh" :size="16" />
        {{ $t('views.rag.dashboard.refresh') }}
      </NButton>
    </template>

    <NSpin :show="loading">
      <NSpace v-if="data" vertical :size="16">
        <NGrid responsive="screen" cols="1 s:2 l:4" :x-gap="12" :y-gap="12">
          <NGi
            ><NCard size="small"
              ><NStatistic
                :label="$t('views.rag.dashboard.total_queries')"
                :value="operational.total_queries || 0" /></NCard
          ></NGi>
          <NGi
            ><NCard size="small"
              ><NStatistic
                :label="$t('views.rag.dashboard.success_rate')"
                :value="`${operational.success_rate || 0}%`" /></NCard
          ></NGi>
          <NGi
            ><NCard size="small"
              ><NStatistic
                :label="$t('views.rag.dashboard.avg_latency')"
                :value="formatMs(data.latency?.avg_ms || 0)" /></NCard
          ></NGi>
          <NGi
            ><NCard size="small"
              ><NStatistic
                :label="$t('views.rag.dashboard.total_cost')"
                :value="formatCost(operational.total_cost_usd || 0)" /></NCard
          ></NGi>
        </NGrid>

        <NCard :title="$t('views.rag.dashboard.token_usage')" size="small">
          <NGrid :cols="3" :x-gap="12">
            <NGi
              ><NStatistic
                :label="$t('views.rag.dashboard.input_tokens')"
                :value="tokenUsage.input_tokens || 0"
            /></NGi>
            <NGi
              ><NStatistic
                :label="$t('views.rag.dashboard.output_tokens')"
                :value="tokenUsage.output_tokens || 0"
            /></NGi>
            <NGi
              ><NStatistic
                :label="$t('views.rag.dashboard.total_tokens')"
                :value="tokenUsage.total_tokens || 0"
            /></NGi>
          </NGrid>
          <div class="usage-footer">
            <NText depth="3">{{
              $t('views.rag.dashboard.avg_usage', {
                input: tokenUsage.avg_input_tokens || 0,
                output: tokenUsage.avg_output_tokens || 0,
              })
            }}</NText>
            <NText depth="3">{{
              $t('views.rag.dashboard.cost_7d', {
                total: formatCost(cost7d),
                avg: formatCost(daily.length ? cost7d / daily.length : 0),
              })
            }}</NText>
          </div>
        </NCard>

        <NGrid responsive="screen" cols="1 l:2" :x-gap="16" :y-gap="16">
          <NGi>
            <NCard :title="$t('views.rag.dashboard.trend_title')" size="small">
              <RagTrendChart :daily="daily" />
            </NCard>
          </NGi>
          <NGi>
            <NCard :title="$t('views.rag.dashboard.latency_distribution')" size="small">
              <div class="distribution">
                <div
                  v-for="item in ['fast', 'medium', 'slow', 'timeout']"
                  :key="item"
                  class="distribution-row"
                >
                  <NText depth="2">{{ $t(`views.rag.dashboard.latency_${item}`) }}</NText>
                  <NTag
                    :type="
                      item === 'fast'
                        ? 'success'
                        : item === 'timeout'
                        ? 'error'
                        : item === 'slow'
                        ? 'warning'
                        : 'info'
                    "
                    size="small"
                  >
                    {{ data.latency?.distribution?.[item] || 0 }}
                  </NTag>
                </div>
              </div>
            </NCard>
          </NGi>
        </NGrid>
      </NSpace>
      <NEmpty v-else-if="!loading" :description="$t('views.rag.dashboard.empty')" />
    </NSpin>
  </CommonPage>
</template>

<style scoped>
.usage-footer {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid rgba(128, 128, 128, 0.18);
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
}
.distribution {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 20px;
}
.distribution-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 28px;
}
@media (max-width: 640px) {
  .distribution {
    grid-template-columns: 1fr;
  }
}
</style>
