<script setup>
import { h, onMounted, ref, watch } from 'vue'
import { NButton, NForm, NFormItem, NInput, NModal, NPopconfirm, NSelect, NSpace, NTag, NUpload, useMessage } from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import QueryBarItem from '@/components/query-bar/QueryBarItem.vue'
import CrudTable from '@/components/table/CrudTable.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import ragApi from '@/api/rag'
import api from '@/api'
import { formatSize } from '@/utils/format'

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

// 知识库/部门下拉数据(部门按所选 KB 的 department_ids 过滤)
const _kbList = ref([])
const _allDepts = ref([])
// 文档所属知识库名映射(表格列展示用)
const kbMap = ref({})

const building = ref(false)

async function handleDelete(params) {
  try {
    await ragApi.deleteDocument({ id: params.id })
    message.success('删除成功')
    $table.value?.handleSearch()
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
    uploadKb.value = null
    uploadDept.value = null
    $table.value?.handleSearch()
  } catch (e) {
    message.error('上传失败: ' + (e.response?.data?.detail || e.message))
  } finally { uploading.value = false }
}

// 选中知识库后,部门下拉只显示该 KB 关联的部门(RBAC 联动)
watch(uploadKb, (kbId) => {
  if (!kbId) { deptOptions.value = [..._allDepts.value]; uploadDept.value = null; return }
  const kb = _kbList.value.find(k => k.id === kbId)
  if (!kb || !kb.department_ids?.length) { deptOptions.value = [..._allDepts.value]; return }
  const allowed = new Set(kb.department_ids)
  deptOptions.value = _allDepts.value.filter(d => allowed.has(d.value))
  // 当前选中的部门不在允许集合内时清空
  if (uploadDept.value && !allowed.has(uploadDept.value)) uploadDept.value = null
})

onMounted(() => {
  $table.value?.handleSearch()
  ragApi.getKnowledgeBases({ page_size: 200 }).then((res) => {
    const items = res.data || []
    _kbList.value = items
    kbOptions.value = items.map((kb) => ({ label: kb.name, value: kb.id }))
    items.forEach(kb => { kbMap.value[kb.id] = kb.name })
  })
  api.getDepts().then((res) => {
    _allDepts.value = (res.data || []).filter(d => !d.is_deleted).map((d) => ({ label: d.name, value: d.id }))
    deptOptions.value = [..._allDepts.value]
  })
})

const columns = [
  { title: '文件名', key: 'filename', width: 180, align: 'center', ellipsis: { tooltip: true } },
  { title: '所属知识库', key: 'knowledge_base_id', width: 140, align: 'center',
    render: (row) => kbMap.value[row.knowledge_base_id] || '-' },
  { title: '状态', key: 'status', width: 90, align: 'center',
    render: (row) => h(NTag, { type: statusTypes[row.status] || 'default', size: 'small' }, () => statusLabels[row.status] || row.status) },
  { title: '类型', key: 'media_type', width: 80, align: 'center' },
  { title: '大小', key: 'byte_size', width: 80, align: 'center', render: (row) => formatSize(row.byte_size) },
  {
    title: '操作', key: 'actions', width: 100, align: 'center',
    render(row) {
      return [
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
          <NButton type="primary" @click="uploadVisible = true" v-permission="'post/api/v1/rag/documents/upload'">
            <TheIcon icon="material-symbols:upload" :size="18" class="mr-1" />上传文件
          </NButton>
          <NButton type="warning" :loading="building" @click="buildIndex" v-permission="'post/api/v1/rag/index/build'">
            <TheIcon icon="material-symbols:build" :size="18" class="mr-1" />构建索引
          </NButton>
        </NSpace>
      </template>
    </CrudTable>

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
