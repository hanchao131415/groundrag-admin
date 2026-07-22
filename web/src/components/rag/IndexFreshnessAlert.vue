<script setup>
import { computed } from 'vue'
import { NAlert, NButton, NSpace } from 'naive-ui'
import { useI18n } from 'vue-i18n'

import TheIcon from '@/components/icon/TheIcon.vue'
import { freshnessAlert } from '@/utils/rag-freshness'

const props = defineProps({
  status: { type: Object, default: () => ({}) },
  showBuildAction: { type: Boolean, default: false },
  building: { type: Boolean, default: false },
})
const emit = defineEmits(['build'])
const { t, locale } = useI18n()

const presentation = computed(() => freshnessAlert(props.status))
const canBuild = computed(
  () =>
    props.showBuildAction && ['stale', 'failed', 'missing'].includes(props.status.index_freshness)
)

function displayTime(value) {
  if (!value) return t('views.rag.freshness.unknown_time')
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString(locale.value === 'en' ? 'en-US' : 'zh-CN')
}

const detail = computed(() => {
  const state = props.status.index_freshness || 'missing'
  if (state === 'stale') {
    return t(presentation.value.detailKey, {
      count: props.status.pending_document_changes || 0,
      changedAt: displayTime(props.status.latest_document_change_at),
    })
  }
  if (state === 'building') {
    return t(presentation.value.detailKey, {
      stage: t(`views.rag.freshness.stage_${props.status.build_stage || 'loading'}`),
    })
  }
  if (state === 'failed') {
    return t(presentation.value.detailKey, {
      error: props.status.last_error || t('views.rag.freshness.unknown_error'),
    })
  }
  if (state === 'current') {
    return t(presentation.value.detailKey, { indexedAt: displayTime(props.status.last_indexed_at) })
  }
  return t(presentation.value.detailKey)
})
</script>

<template>
  <NAlert :type="presentation.type" :title="$t(presentation.titleKey)" :bordered="false">
    <NSpace justify="space-between" align="center" :wrap="true" class="freshness-content">
      <span>{{ detail }}</span>
      <NButton
        v-if="canBuild"
        v-permission="'post/api/v1/rag/index/build'"
        type="primary"
        size="small"
        :loading="building"
        @click="emit('build')"
      >
        <template #icon><TheIcon icon="material-symbols:build" :size="16" /></template>
        {{ $t('views.rag.freshness.build_action') }}
      </NButton>
    </NSpace>
  </NAlert>
</template>

<style scoped>
.freshness-content {
  width: 100%;
  min-width: 0;
}
.freshness-content span {
  min-width: 0;
  overflow-wrap: anywhere;
}
</style>
