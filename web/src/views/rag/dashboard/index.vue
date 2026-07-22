<script setup>
import { onMounted, ref } from 'vue'
import {
  NCard,
  NDivider,
  NGi,
  NGrid,
  NProgress,
  NSpin,
  NStatistic,
  NTag,
  NSpace,
  NButton,
  NText,
} from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import ragApi from '@/api/rag'
import { formatMs } from '@/utils/format'

defineOptions({ name: '统计仪表板' })

const loading = ref(true)
const data = ref(null)

async function refresh() {
  loading.value = true
  try {
    const res = await ragApi.getDashboard()
    data.value = res.data
  } catch (e) {
    window.$message?.error('加载失败: ' + (e.response?.data?.detail || e.message))
  } finally {
    loading.value = false
  }
}

function pct(v) {
  return v != null ? (v * 100).toFixed(1) + '%' : '-'
}

onMounted(refresh)
</script>

<template>
  <CommonPage title="统计仪表板">
    <NSpace vertical :size="16">
      <NButton size="small" :loading="loading" @click="refresh">
        <TheIcon icon="material-symbols:refresh" :size="16" class="mr-1" />刷新
      </NButton>

      <NSpin :show="loading">
        <template v-if="data">
          <NText strong style="font-size: 16px">运营指标</NText>
          <NGrid :cols="6" :x-gap="12" :y-gap="12" style="margin-top: 8px">
            <NGi
              ><NCard size="small"
                ><NStatistic label="总查询" :value="data.operational?.total_queries || 0" /></NCard
            ></NGi>
            <NGi
              ><NCard size="small"
                ><NStatistic label="成功率">
                  <NTag
                    :type="(data.operational?.success_rate || 0) >= 90 ? 'success' : 'warning'"
                    size="small"
                  >
                    {{ data.operational?.success_rate || 0 }}%
                  </NTag>
                </NStatistic></NCard
              ></NGi
            >
            <NGi
              ><NCard size="small"
                ><NStatistic label="成功" :value="data.operational?.succeeded || 0" /></NCard
            ></NGi>
            <NGi
              ><NCard size="small"
                ><NStatistic label="失败" :value="data.operational?.failed || 0" /></NCard
            ></NGi>
            <NGi
              ><NCard size="small"
                ><NStatistic
                  label="Token用量"
                  :value="data.operational?.total_tokens || 0" /></NCard
            ></NGi>
            <NGi
              ><NCard size="small"
                ><NStatistic
                  label="成本(USD)"
                  :value="'$' + (data.operational?.total_cost_usd || 0).toFixed(6)" /></NCard
            ></NGi>
          </NGrid>

          <NText strong style="font-size: 16px; margin-top: 16px">延迟分布</NText>
          <NGrid :cols="5" :x-gap="12" style="margin-top: 8px">
            <NGi
              ><NCard size="small"
                ><NStatistic label="平均延迟" :value="formatMs(data.latency?.avg_ms || 0)" /></NCard
            ></NGi>
            <NGi
              ><NCard size="small"
                ><NStatistic label="快速(<500ms)"
                  ><NTag type="success" size="small">{{
                    data.latency?.distribution?.fast || 0
                  }}</NTag></NStatistic
                ></NCard
              ></NGi
            >
            <NGi
              ><NCard size="small"
                ><NStatistic label="正常(0.5-2s)"
                  ><NTag type="info" size="small">{{
                    data.latency?.distribution?.medium || 0
                  }}</NTag></NStatistic
                ></NCard
              ></NGi
            >
            <NGi
              ><NCard size="small"
                ><NStatistic label="较慢(2-5s)"
                  ><NTag type="warning" size="small">{{
                    data.latency?.distribution?.slow || 0
                  }}</NTag></NStatistic
                ></NCard
              ></NGi
            >
            <NGi
              ><NCard size="small"
                ><NStatistic label="超时(>5s)"
                  ><NTag type="error" size="small">{{
                    data.latency?.distribution?.timeout || 0
                  }}</NTag></NStatistic
                ></NCard
              ></NGi
            >
          </NGrid>

          <NDivider />
          <NText strong style="font-size: 16px">检索质量评估 (RAG 三元组指标)</NText>
          <NText depth="3" style="margin-left: 8px"
            >基于 {{ data.evaluation?.samples || 0 }} 个评估样本，Top-K={{
              data.evaluation?.k || 5
            }}</NText
          >

          <NGrid :cols="3" :x-gap="12" style="margin-top: 8px">
            <NGi>
              <NCard size="small">
                <NStatistic label="Precision@K (精确率)">
                  <NProgress
                    type="circle"
                    :percentage="(data.evaluation?.avg_precision || 0) * 100"
                    :color="(data.evaluation?.avg_precision || 0) >= 0.7 ? '#18a058' : '#f0a020'"
                    :height="100"
                  />
                  <NText
                    style="font-size: 24px; font-weight: bold; display: block; text-align: center"
                    >{{ pct(data.evaluation?.avg_precision) }}</NText
                  >
                  <NText depth="3" style="font-size: 12px; text-align: center; display: block"
                    >检索结果中相关文档占比</NText
                  >
                </NStatistic>
              </NCard>
            </NGi>
            <NGi>
              <NCard size="small">
                <NStatistic label="Recall@K (召回率)">
                  <NProgress
                    type="circle"
                    :percentage="(data.evaluation?.avg_recall || 0) * 100"
                    :color="(data.evaluation?.avg_recall || 0) >= 0.7 ? '#18a058' : '#f0a020'"
                    :height="100"
                  />
                  <NText
                    style="font-size: 24px; font-weight: bold; display: block; text-align: center"
                    >{{ pct(data.evaluation?.avg_recall) }}</NText
                  >
                  <NText depth="3" style="font-size: 12px; text-align: center; display: block"
                    >相关文档中被检索到的比例</NText
                  >
                </NStatistic>
              </NCard>
            </NGi>
            <NGi>
              <NCard size="small">
                <NStatistic label="F1@K (F1 分数)">
                  <NProgress
                    type="circle"
                    :percentage="(data.evaluation?.avg_f1 || 0) * 100"
                    :color="(data.evaluation?.avg_f1 || 0) >= 0.7 ? '#18a058' : '#f0a020'"
                    :height="100"
                  />
                  <NText
                    style="font-size: 24px; font-weight: bold; display: block; text-align: center"
                    >{{ pct(data.evaluation?.avg_f1) }}</NText
                  >
                  <NText depth="3" style="font-size: 12px; text-align: center; display: block"
                    >Precision 和 Recall 的调和平均</NText
                  >
                </NStatistic>
              </NCard>
            </NGi>
          </NGrid>

          <template v-if="data.daily?.length">
            <NDivider />
            <NText strong style="font-size: 16px">7日趋势</NText>
            <NGrid :cols="7" :x-gap="8" style="margin-top: 8px">
              <NGi v-for="d in data.daily" :key="d.day">
                <NCard size="small"
                  ><NText depth="3" style="font-size: 12px">{{ d.day.slice(5) }}</NText>
                  <NText strong>{{ d.total }}</NText>
                  <NText depth="3" style="font-size: 11px">ok: {{ d.ok }}</NText></NCard
                >
              </NGi>
            </NGrid>
          </template>
        </template>
      </NSpin>
    </NSpace>
  </CommonPage>
</template>
