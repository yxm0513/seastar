<template>
    <div class="md-container">
      <el-table :data="ffservers" v-loading="loading"
        :row-key="getRowKeys"
        @expand-change="expandSelect"
        stripe
      >
        <el-table-column prop="conf" label="Conf" sortable> </el-table-column>
        <el-table-column prop="status" label="Status" sortable> </el-table-column>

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
      switch: true,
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
</style>
