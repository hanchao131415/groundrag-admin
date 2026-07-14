<script setup>
import { h, onMounted, ref } from 'vue'
import { NButton, NForm, NFormItem, NInput, NInputNumber, NPopconfirm, NSelect, NTag } from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import QueryBarItem from '@/components/query-bar/QueryBarItem.vue'
import CrudModal from '@/components/table/CrudModal.vue'
import CrudTable from '@/components/table/CrudTable.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import { useCRUD } from '@/composables'
import ragApi from '@/api/rag'

defineOptions({ name: '文档管理' })

const $table = ref(null)
const queryItems = ref({})
const kbOptions = ref([])

const statusLabels = {
  pending_upload: '待上传',
  uploaded: '已上传',
  parsing: '解析中',
  ready: '就绪',
  error: '失败',
}
const statusTypes = {
  pending_upload: 'default',
  uploaded: 'info',
  parsing: 'warning',
  ready: 'success',
  error: 'error',
}

const {
  modalVisible, modalTitle, modalLoading, handleSave,
  modalForm, modalFormRef, handleEdit, handleDelete, handleAdd,
} = useCRUD({
  name: '文档',
  initForm: { knowledge_base_id: null, dept_id: null, filename: '', media_type: 'application/pdf', byte_size: 0, sha256: '' },
  doCreate: ragApi.createDocument,
  doUpdate: (data) => ragApi.updateDocument({ ...data, id: data.id }),
  doDelete: (params) => ragApi.deleteDocument({ id: params.id }),
  refresh: () => $table.value?.handleSearch(),
})

onMounted(() => {
  $table.value?.handleSearch()
  ragApi.getKnowledgeBases({ page_size: 100 }).then((res) => {
    kbOptions.value = (res.data?.items || []).map((kb) => ({ label: kb.name, value: kb.id }))
  })
})

function formatSize(bytes) {
  if (!bytes) return '—'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}

const columns = [
  { title: '文件名', key: 'filename', width: 200, align: 'center', ellipsis: { tooltip: true } },
  {
    title: '状态', key: 'status', width: 100, align: 'center',
    render: (row) => h(NTag, { type: statusTypes[row.status] || 'default', size: 'small' }, () => statusLabels[row.status] || row.status),
  },
  { title: '类型', key: 'media_type', width: 100, align: 'center' },
  { title: '大小', key: 'byte_size', width: 90, align: 'center', render: (row) => formatSize(row.byte_size) },
  { title: 'SHA256', key: 'sha256', width: 120, align: 'center', ellipsis: { tooltip: true }, render: (row) => (row.sha256 || '').slice(0, 12) + '...' },
  {
    title: '操作', key: 'actions', width: 200, align: 'center',
    render(row) {
      if (row.status !== 'pending_upload') return null
      return [
        h(NButton, { size: 'small', quaternary: true, onClick: () => handleEdit(row) }, () => '编辑'),
        h(NPopconfirm, { onPositiveClick: () => handleDelete({ id: row.id }) }, {
          trigger: () => h(NButton, { size: 'small', quaternary: true, type: 'error' }, () => '删除'),
          default: () => '确认删除？',
        }),
      ]
    },
  },
]
</script>

<template>
  <CommonPage title="文档管理">
    <CrudTable
      ref="$table" :columns="columns" :get-data="ragApi.getDocuments"
      :query-items="queryItems" :is-paginate="true"
    >
      <template #queryBar>
        <QueryBarItem label="文件名" :is-show="true">
          <NInput v-model:value="queryItems.filename" placeholder="搜索文件名" clearable />
        </QueryBarItem>
      </template>
      <template #tableHeader>
        <NButton type="primary" @click="handleAdd">
          <TheIcon icon="material-symbols:add" :size="18" class="mr-1" />新建文档
        </NButton>
      </template>
    </CrudTable>

    <CrudModal v-model:visible="modalVisible" :title="modalTitle" :loading="modalLoading" @save="handleSave">
      <NForm ref="modalFormRef" label-placement="left" label-width="90" :model="modalForm">
        <NFormItem label="知识库" path="knowledge_base_id" :rule="{ required: true, type: 'number', message: '请选择知识库' }">
          <NSelect v-model:value="modalForm.knowledge_base_id" :options="kbOptions" placeholder="选择知识库" />
        </NFormItem>
        <NFormItem label="部门ID" path="dept_id" :rule="{ required: true, type: 'number', message: '请输入部门ID' }">
          <NInputNumber v-model:value="modalForm.dept_id" :min="1" placeholder="部门ID" />
        </NFormItem>
        <NFormItem label="文件名" path="filename" :rule="{ required: true, message: '请输入文件名' }">
          <NInput v-model:value="modalForm.filename" placeholder="文件名" />
        </NFormItem>
        <NFormItem label="媒体类型" path="media_type">
          <NInput v-model:value="modalForm.media_type" placeholder="application/pdf" />
        </NFormItem>
        <NFormItem label="大小(字节)" path="byte_size">
          <NInputNumber v-model:value="modalForm.byte_size" :min="1" placeholder="文件大小" />
        </NFormItem>
        <NFormItem label="SHA256" path="sha256" :rule="{ required: true, message: '请输入SHA256', min: 64 }">
          <NInput v-model:value="modalForm.sha256" placeholder="64位SHA256哈希" />
        </NFormItem>
      </NForm>
    </CrudModal>
  </CommonPage>
</template>
