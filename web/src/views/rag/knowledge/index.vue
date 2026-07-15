<script setup>
import { h, onMounted, ref } from 'vue'
import { NButton, NForm, NFormItem, NInput, NPopconfirm, NSelect, NSpace, NSwitch, NTag } from 'naive-ui'

import CommonPage from '@/components/page/CommonPage.vue'
import QueryBarItem from '@/components/query-bar/QueryBarItem.vue'
import CrudModal from '@/components/table/CrudModal.vue'
import CrudTable from '@/components/table/CrudTable.vue'
import TheIcon from '@/components/icon/TheIcon.vue'

import { renderIcon } from '@/utils'
import { useCRUD } from '@/composables'
import ragApi from '@/api/rag'
import api from '@/api'

defineOptions({ name: '知识库管理' })

const $table = ref(null)
const queryItems = ref({})
const deptOptions = ref([])
const deptMap = ref({})

const {
  modalVisible,
  modalTitle,
  modalLoading,
  handleSave,
  modalForm,
  modalFormRef,
  handleEdit,
  handleDelete,
  handleAdd,
} = useCRUD({
  name: '知识库',
  initForm: { name: '', description: '', department_ids: [] },
  doCreate: ragApi.createKnowledgeBase,
  doUpdate: (data) => ragApi.updateKnowledgeBase({ ...data, id: data.id }),
  doDelete: (params) => ragApi.deleteKnowledgeBase({ id: params.id }),
  refresh: () => $table.value?.handleSearch(),
})

onMounted(() => {
  $table.value?.handleSearch()
  api.getDepts().then((res) => {
    const depts = res.data || []
    deptOptions.value = depts.map((d) => ({ label: d.name, value: d.id }))
    depts.forEach(d => { deptMap.value[d.id] = d.name })
  })
})

const rules = {
  name: [{ required: true, message: '请输入知识库名称', trigger: ['input', 'blur'] }],
  department_ids: [{ required: true, message: '请选择部门', trigger: ['change'], type: 'array', min: 1 }],
}

const columns = [
  { title: '名称', key: 'name', width: 200, align: 'center', ellipsis: { tooltip: true } },
  { title: '描述', key: 'description', align: 'center', ellipsis: { tooltip: true } },
  {
    title: '启用',
    key: 'is_enabled',
    width: 80,
    align: 'center',
    render: (row) => h(NTag, { type: row.is_enabled ? 'success' : 'default', size: 'small' }, () => row.is_enabled ? '是' : '否'),
  },
  {
    title: '关联部门',
    key: 'department_ids',
    width: 240,
    align: 'center',
    render: (row) => {
      const ids = row.department_ids || []
      if (!ids.length) return '—'
      return h(NSpace, { size: 4, wrap: true }, () =>
        ids.map(id => h(NTag, { size: 'small', type: 'info', bordered: false }, () => deptMap.value[id] || `#${id}`))
      )
    },
  },
  {
    title: '操作',
    key: 'actions',
    width: 200,
    align: 'center',
    render(row) {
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
  <CommonPage title="知识库管理">
    <CrudTable
      ref="$table"
      :columns="columns"
      :get-data="ragApi.getKnowledgeBases"
      :query-items="queryItems"
      :is-paginate="true"
    >
      <template #queryBar>
        <QueryBarItem label="名称" :is-show="true">
          <NInput v-model:value="queryItems.name" placeholder="搜索知识库名称" clearable />
        </QueryBarItem>
      </template>
      <template #tableHeader>
        <NButton type="primary" @click="handleAdd">
          <TheIcon icon="material-symbols:add" :size="18" class="mr-1" />
          新建知识库
        </NButton>
      </template>
    </CrudTable>

    <CrudModal
      v-model:visible="modalVisible"
      :title="modalTitle"
      :loading="modalLoading"
      @save="handleSave"
    >
      <NForm
        ref="modalFormRef"
        :model="modalForm"
        :rules="rules"
        label-placement="left"
        label-width="80"
      >
        <NFormItem label="名称" path="name">
          <NInput v-model:value="modalForm.name" placeholder="知识库名称" />
        </NFormItem>
        <NFormItem label="描述" path="description">
          <NInput v-model:value="modalForm.description" placeholder="知识库描述" type="textarea" />
        </NFormItem>
        <NFormItem label="关联部门" path="department_ids">
          <NSelect
            v-model:value="modalForm.department_ids"
            :options="deptOptions"
            multiple
            placeholder="选择可访问的部门"
          />
        </NFormItem>
        <NFormItem label="启用">
          <NSwitch v-model:value="modalForm.is_enabled" />
        </NFormItem>
      </NForm>
    </CrudModal>
  </CommonPage>
</template>
