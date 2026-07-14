<script setup>
import { h, onMounted, ref, watch } from 'vue'
import { NButton, NForm, NFormItem, NInput, NInputNumber, NModal, NPopconfirm, NSelect, NSpace, NTag, NText, NUpload, useMessage } from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import QueryBarItem from '@/components/query-bar/QueryBarItem.vue'
import CrudModal from '@/components/table/CrudModal.vue'
import CrudTable from '@/components/table/CrudTable.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import { useCRUD } from '@/composables'
import ragApi from '@/api/rag'
import api from '@/api'

defineOptions({ name: '文档管理' })

const message = useMessage()
const $table = ref(null)
const queryItems = ref({})
const kbOptions = ref([])
const deptOptions = ref([])
const uploadVisible = ref(false)
const uploadKb = ref(null)
const uploadDept = ref(null)
const uploadFileList = ref([])
const uploading = ref(false)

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
  ragApi.getKnowledgeBases({ page_size: 200 }).then((res) => {
    const items = res.data?.items || []
    // Store full KB objects with department_ids for filtering
    _kbList.value = items
    kbOptions.value = items.map((kb) => ({ label: kb.name, value: kb.id }))
    items.forEach(kb => { kbMap.value[kb.id] = kb.name })
  })
  api.getDepts().then((res) => {
    _allDepts.value = (res.data || []).filter(d => !d.is_deleted).map((d) => ({ label: d.name, value: d.id }))
    deptOptions.value = [..._allDepts.value]
  })
})

const _kbList = ref([])
const _allDepts = ref([])

// When KB changes, filter dept dropdown to only linked departments
watch(uploadKb, (kbId) => {
  if (!kbId) { deptOptions.value = [..._allDepts.value]; uploadDept.value = null; return }
  const kb = _kbList.value.find(k => k.id === kbId)
  if (!kb || !kb.department_ids?.length) { deptOptions.value = [..._allDepts.value]; return }
  const allowed = new Set(kb.department_ids)
  deptOptions.value = _allDepts.value.filter(d => allowed.has(d.value))
  // Clear selection if current dept not in allowed set
  if (uploadDept.value && !allowed.has(uploadDept.value)) uploadDept.value = null
})

const kbMap = ref({})

const building = ref(false)
async function buildIndex() {
  building.value = true
  try {
    const res = await ragApi.buildIndex()
    const d = res.data || {}
    message.success('索引构建完成: ' + (d.chunks || 0) + ' 个块, ' + (d.documents || 0) + ' 个文档')
  } catch (e) {
    message.error('构建失败: ' + (e.response?.data?.detail || e.message))
  } finally { building.value = false }
}

async function doUpload() {
  if (!uploadFileList.value.length) { message.warning('请选择文件'); return }
  if (!uploadKb.value) { message.warning('请选择知识库'); return }
  if (!uploadDept.value) { message.warning('请选择部门'); return }
  uploading.value = true
  const file = uploadFileList.value[0].file
  const fd = new FormData()
  fd.append('file', file)
  fd.append('knowledge_base_id', uploadKb.value)
  fd.append('dept_id', uploadDept.value)
  try {
    await ragApi.uploadDocument(fd)
    message.success('上传成功: ' + file.name)
    uploadVisible.value = false
    uploadFileList.value = []
    $table.value?.handleSearch()
  } catch (e) {
    message.error('上传失败: ' + (e.response?.data?.detail || e.message))
  } finally { uploading.value = false }
}

function formatSize(bytes) {
  if (!bytes) return '—'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}

const columns = [
  { title: '文件名', key: 'filename', width: 180, align: 'center', ellipsis: { tooltip: true } },
  { title: '所属知识库', key: 'knowledge_base_id', width: 140, align: 'center',
    render: (row) => kbMap.value[row.knowledge_base_id] || '-' },
  { title: '状态', key: 'status', width: 90, align: 'center',
    render: (row) => h(NTag, { type: statusTypes[row.status] || 'default', size: 'small' }, () => statusLabels[row.status] || row.status) },
  { title: '类型', key: 'media_type', width: 80, align: 'center' },
  { title: '大小', key: 'byte_size', width: 80, align: 'center', render: (row) => formatSize(row.byte_size) },
  {
    title: '操作', key: 'actions', width: 150, align: 'center',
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
        <NSpace>
          <NButton type="primary" @click="uploadVisible = true">
            <TheIcon icon="material-symbols:upload" :size="18" class="mr-1" />上传文件
          </NButton>
          <NButton @click="handleAdd">
            <TheIcon icon="material-symbols:add" :size="18" class="mr-1" />新建记录
          </NButton>
          <NButton type="warning" :loading="building" @click="buildIndex">
            <TheIcon icon="material-symbols:build" :size="18" class="mr-1" />构建索引
          </NButton>
        </NSpace>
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

    <NModal v-model:show="uploadVisible" title="上传文档" preset="card" style="width:500px">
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
          <NFormItem label="知识库" :rule="{ required: true, message: '请选择' }">
            <NSelect v-model:value="uploadKb" :options="kbOptions" placeholder="选择知识库" />
          </NFormItem>
          <NFormItem label="部门" :rule="{ required: true, message: '请选择' }">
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
