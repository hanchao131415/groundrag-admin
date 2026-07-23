<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components'
import VChart from 'vue-echarts'
import { NEmpty } from 'naive-ui'

use([CanvasRenderer, LineChart, GridComponent, TooltipComponent, LegendComponent])

const props = defineProps({
  daily: { type: Array, default: () => [] },
})

const { t } = useI18n()

const option = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { top: 0 },
  grid: { left: 48, right: 56, top: 36, bottom: 28 },
  xAxis: { type: 'category', data: props.daily.map((d) => d.day) },
  yAxis: [
    { type: 'value', name: t('views.rag.dashboard.trend_axis_tokens') },
    { type: 'value', name: t('views.rag.dashboard.trend_axis_queries') },
  ],
  series: [
    {
      name: t('views.rag.dashboard.trend_input'),
      type: 'line',
      smooth: true,
      data: props.daily.map((d) => d.input_tokens),
    },
    {
      name: t('views.rag.dashboard.trend_output'),
      type: 'line',
      smooth: true,
      data: props.daily.map((d) => d.output_tokens),
    },
    {
      name: t('views.rag.dashboard.trend_queries'),
      type: 'line',
      yAxisIndex: 1,
      smooth: true,
      data: props.daily.map((d) => d.total),
    },
  ],
}))
</script>

<template>
  <VChart v-if="daily.length" class="trend-chart" :option="option" autoresize />
  <NEmpty v-else :description="$t('views.rag.dashboard.no_trend')" />
</template>

<style scoped>
.trend-chart {
  height: 280px;
}
</style>
