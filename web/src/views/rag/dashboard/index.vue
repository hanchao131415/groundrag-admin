<script setup>
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  NAlert,
  NButton,
  NCard,
  NEmpty,
  NGi,
  NGrid,
  NProgress,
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

defineOptions({ name: 'RagDashboard' })

const { t } = useI18n()
const loading = ref(false)
const data = ref(null)

const operational = computed(() => data.value?.operational || {})
const tokenUsage = computed(() => data.value?.token_usage || {})
const evaluation = computed(() => data.value?.evaluation || {})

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

function percent(value) {
  return Math.round((value || 0) * 100)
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

        <NGrid responsive="screen" cols="1 l:2" :x-gap="16" :y-gap="16">
          <NGi>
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
              </div>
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

        <NCard :title="$t('views.rag.dashboard.retrieval_quality')" size="small">
          <NAlert
            v-if="!evaluation.has_data"
            type="info"
            :title="$t('views.rag.dashboard.no_eval_title')"
          >
            {{ $t('views.rag.dashboard.no_eval_detail') }}
          </NAlert>
          <NGrid v-else responsive="screen" cols="1 s:3" :x-gap="24" :y-gap="16">
            <NGi
              v-for="metric in ['precision', 'recall', 'f1']"
              :key="metric"
              class="quality-metric"
            >
              <NProgress
                type="circle"
                :percentage="percent(evaluation[`avg_${metric}`])"
                :height="92"
              />
              <NText strong>{{ $t(`views.rag.dashboard.${metric}`) }}</NText>
            </NGi>
          </NGrid>
          <div v-if="evaluation.has_data" class="quality-footer">
            <NText depth="3">{{
              $t('views.rag.dashboard.eval_samples', {
                samples: evaluation.evaluated,
                k: evaluation.k,
              })
            }}</NText>
          </div>
        </NCard>
      </NSpace>
      <NEmpty v-else-if="!loading" :description="$t('views.rag.dashboard.empty')" />
    </NSpin>
  </CommonPage>
</template>

<style scoped>
.usage-footer,
.quality-footer {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid rgba(128, 128, 128, 0.18);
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
.quality-metric {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 8px;
}
@media (max-width: 640px) {
  .distribution {
    grid-template-columns: 1fr;
  }
}
</style>
