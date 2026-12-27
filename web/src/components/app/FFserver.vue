<template>
    <div class="md-container">
      <div class="sf-page-header">
        <div>
          <h3 class="sf-toolbar-title">FFserver Instances</h3>
          <span class="sf-toolbar-sub">Live RTSP streaming processes</span>
        </div>
      </div>
      <el-table :data="ffservers" v-loading="loading"
        :row-key="getRowKeys"
        @expand-change="expandSelect"
        stripe
      >
        <el-table-column prop="filename" label="Config File" sortable> </el-table-column>
        <el-table-column prop="pid" label="PID"> </el-table-column>
        <el-table-column label="Status" sortable>
          <template v-slot="scope">
            <el-tag :type="scope.row.live ? 'success' : 'info'" effect="light" size="small">
              <i :class="scope.row.live ? 'fas fa-circle' : 'far fa-circle'"></i>
              {{ scope.row.live ? $t('在线') : $t('离线') }}
            </el-tag>
          </template>
        </el-table-column>
         <el-table-column :label="$t('执行')" width="110px">
          <template v-slot="scope">
            <el-switch
              v-model="scope.row.live"
              active-color="#10b981"
              inactive-color="#cbd5e1">
            </el-switch>
          </template>
        </el-table-column>
      </el-table>
    </div>
</template>

<script>
import i18n from '../../lang/index'

export default {
  components: {
  },
  data() {
    return {
      ffservers: [],
      confs: [],
      value: true,
      loading: true,
    };
  },
  methods: {
   getRowKeys(row) {  return row.confs },
    expandSelect(row, expandedRows) {
      this.expands = []
      this.detail = ""
      if (expandedRows.length > 0) {
        row ? this.expands.push(row.conf) : ''
      }
    },
   getFFservers() {
      this.$axios
        .get("ffservers")
        .then((res) => {
          this.ffservers = res.data.data;
          this.total = res.data.data.length;
          this.loading = false;
        })
        .catch((error) => {
          console.log(error);
        });
    },
  },
  computed: {
  },
  created() {
    this.getFFservers();
  },
};
</script>

<style scoped>
.status-online {
  color: #67b168;
}

.status-offline {
  color: red;
}
</style>
