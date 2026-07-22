<script setup>
import { h, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  NAlert,
  NButton,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPopconfirm,
  NSelect,
  NSpace,
  NTag,
  NUpload,
  useMessage,
} from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import QueryBarItem from '@/components/query-bar/QueryBarItem.vue'
import CrudTable from '@/components/table/CrudTable.vue'
import TheIcon from '@/components/icon/TheIcon.vue'
import IndexFreshnessAlert from '@/components/rag/IndexFreshnessAlert.vue'

import ragApi from '@/api/rag'
import api from '@/api'
import { formatSize } from '@/utils/format'

defineOptions({ name: '文档管理' })

const message = useMessage()
const { t } = useI18n()
const $table = ref(null)
const queryItems = ref({})
const deptOptions = ref([])
const uploadVisible = ref(false)
const uploadDept = ref(null)
const uploadFileList = ref([])
const uploading = ref(false)

const statusLabels = {
  pending_upload: t('views.rag.documents.status_pending'),
  ready: t('views.rag.documents.status_ready'),
  failed: t('views.rag.documents.status_failed'),
}
const statusTypes = {
  pending_upload: 'default',
  ready: 'success',
  failed: 'error',
}

// 部门 id → 名称映射(表格列展示用)
const deptMap = ref({})

const building = ref(false)
const ragStatus = ref({ index_freshness: 'missing' })

async function refreshIndexStatus() {
  try {
    const res = await ragApi.getRagStatus()
    ragStatus.value = res.data || ragStatus.value
  } catch (e) {
    /* 状态提醒失败不阻断文档管理。 */
  }
}

async function handleDelete(params) {
  try {
    await ragApi.deleteDocument({ id: params.id })
    message.success('删除成功')
    $table.value?.handleSearch()
    await refreshIndexStatus()
  } catch (e) {
    message.error('删除失败: ' + (e.response?.data?.detail || e.message))
  }
}

async function buildIndex() {
  building.value = true
  try {
    const res = await ragApi.buildIndex()
    const d = res.data || {}
    message.success('索引构建完成: ' + (d.chunks || 0) + ' 个块, ' + (d.documents || 0) + ' 个文档')
    await refreshIndexStatus()
  } catch (e) {
    message.error('构建失败: ' + (e.response?.data?.detail || e.message))
  } finally {
    building.value = false
  }
}

async function doUpload() {
  if (!uploadFileList.value.length) {
    message.warning('请选择文件')
    return
  }
  if (!uploadDept.value) {
    message.warning('请选择部门')
    return
  }
  uploading.value = true
  const file = uploadFileList.value[0].file
  const fd = new FormData()
  fd.append('file', file)
  fd.append('dept_id', uploadDept.value)
  try {
    await ragApi.uploadDocument(fd)
    message.success('上传成功: ' + file.name)
    uploadVisible.value = false
    uploadFileList.value = []
    uploadDept.value = null
    $table.value?.handleSearch()
    await refreshIndexStatus()
  } catch (e) {
    message.error('上传失败: ' + (e.response?.data?.detail || e.message))
  } finally {
    uploading.value = false
  }
}

onMounted(() => {
  $table.value?.handleSearch()
  refreshIndexStatus()
  api.getDepts().then((res) => {
    const depts = (res.data || []).filter((d) => !d.is_deleted)
    deptOptions.value = depts.map((d) => ({ label: d.name, value: d.id }))
    depts.forEach((d) => {
      deptMap.value[d.id] = d.name
    })
  })
})

const columns = [
  { title: '文件名', key: 'filename', width: 200, align: 'center', ellipsis: { tooltip: true } },
  {
    title: '所属部门',
    key: 'dept_id',
    width: 140,
    align: 'center',
    render: (row) => deptMap.value[row.dept_id] || '-',
  },
  {
    title: '状态',
    key: 'status',
    width: 90,
    align: 'center',
    render: (row) =>
      h(
        NTag,
        { type: statusTypes[row.status] || 'default', size: 'small' },
        () => statusLabels[row.status] || row.status
      ),
  },
  {
    title: t('views.rag.documents.storage_key'),
    key: 'storage_key',
    width: 240,
    ellipsis: { tooltip: true },
  },
  { title: '类型', key: 'media_type', width: 90, align: 'center' },
  {
    title: '大小',
    key: 'byte_size',
    width: 80,
    align: 'center',
    render: (row) => formatSize(row.byte_size),
  },
  {
    title: '操作',
    key: 'actions',
    width: 100,
    align: 'center',
    render(row) {
      return [
        h(
          NPopconfirm,
          { onPositiveClick: () => handleDelete({ id: row.id }) },
          {
            trigger: () =>
              h(NButton, { size: 'small', quaternary: true, type: 'error' }, () => '删除'),
            default: () => '确认删除？',
          }
        ),
      ]
    },
  },
]
</script>

<template>
  <CommonPage title="文档管理">
    <IndexFreshnessAlert
      class="mb-4"
      :status="ragStatus"
      :building="building"
      :show-build-action="true"
      @build="buildIndex"
    />
    <NAlert type="info" class="mb-4" :title="$t('views.rag.documents.status_help_title')">
      {{ $t('views.rag.documents.status_help_detail') }}
      <br />
      {{ $t('views.rag.documents.storage_root') }}
    </NAlert>
    <CrudTable
      ref="$table"
      :columns="columns"
      :get-data="ragApi.getDocuments"
      :query-items="queryItems"
      :is-paginate="true"
    >
      <template #queryBar>
        <QueryBarItem label="文件名" :is-show="true">
          <NInput v-model:value="queryItems.filename" placeholder="搜索文件名" clearable />
        </QueryBarItem>
      </template>
      <template #tableHeader>
        <NSpace>
          <NButton
            v-permission="'post/api/v1/rag/documents/upload'"
            type="primary"
            @click="uploadVisible = true"
          >
            <TheIcon icon="material-symbols:upload" :size="18" class="mr-1" />上传文件
          </NButton>
        </NSpace>
      </template>
    </CrudTable>

    <NModal v-model:show="uploadVisible" title="上传文档" preset="card" style="width: 500px">
      <NSpace vertical :size="16">
        <NUpload
          v-model:file-list="uploadFileList"
          :max="1"
          accept=".pdf,.docx,.xlsx,.md,.txt,.csv,.json"
          list-type="text"
        >
          <NButton>选择文件</NButton>
        </NUpload>
        <NForm label-placement="left" label-width="80">
          <NFormItem label="部门" :rule="{ required: true, message: '请选择部门' }">
            <NSelect v-model:value="uploadDept" :options="deptOptions" placeholder="选择部门" />
          </NFormItem>
        </NForm>
        <NButton type="primary" block :loading="uploading" @click="doUpload">
          <TheIcon icon="material-symbols:cloud-upload" :size="18" class="mr-1" />上传
        </NButton>
      </NSpace>
    </NModal>
  </CommonPage>
</template>
