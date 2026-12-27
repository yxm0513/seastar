<template>
  <div>
    <div class="sf-page-header">
      <div>
        <h1 class="sf-page-title">{{ $t('标签') }} Groups</h1>
        <p class="sf-page-subtitle">Media files grouped by detection tags</p>
      </div>
    </div>
    <div class="md-container">
      <el-table :data="AfterChangeData" v-loading="loading"
        :row-key="getRowKeys"
        :expand-row-keys="expands"
        @expand-change="expandSelect"
        stripe
      >
        <el-table-column type="expand">
          <template v-slot="props">
            <el-row>
              <el-col :span="12">
                <ul>
                  <li
                    v-for="item in props.row.obj"
                    v-if="item.rtsp"
                    class="Selector"
                  >
                    <span @click="getDetail(item)"
                      >{{ item.rtsp }}
                      <i class="fas fa-info-circle" style="margin-left: 10px"></i>
                    </span>
                    <el-divider></el-divider>
                  </li>
                </ul>
              </el-col>
              <el-col
                :span="12"
                v-html="detail"
                style="padding-left: 10px"
              ></el-col>
            </el-row>
          </template>
        </el-table-column>
        <el-table-column :label="$t('标签')" sortable>
          <template v-slot="props">
            <el-tag>{{props.row.tags}}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="count" :label="$t('数量')" sortable> </el-table-column>
      </el-table>
      <div
        style="
          display: flex;
          align-items: center;
          justify-content: center;
          margin: 20px 0 30px 0;
        "
      >
        <el-pagination
        background
        layout="prev, pager, next"
        @current-change="handleCurrentChange"
        :page-size="pageSize"
        :total="total"
        >
      </el-pagination>

      </div>
    </div>
  </div>
</template>

<script>
import i18n from '../../lang/index'

export default {
  components: {
  },
  data() {
    return {
      tags: [],
      pageOfItems: [],
      loading: true,
      detail: "",
      expands: [],
      pageSize: 20,
      page: 1,
      total: 0,
    };
  },
  methods: {
   getRowKeys(row) {  return row.tags },
   expandSelect(row, expandedRows) {
      this.expands = []
      this.detail = ""
      if (expandedRows.length > 0) {
        row ? this.expands.push(row.tags) : ''
      }
    },
   getDetail(item) {
      this.detail =
        "<img src=http://" +
        this.$config.ip +
        ":"+this.$config.port +"/thumbnail/" +
        item.thumbnail +
        ">" +
        "<p><b>Scan ID:</b>   " +
        item.scan_id +
        "</p>" +
        "<p><b>Added Time:</b>   " +
        item.date_added +
        "</p>" +
        "<p><b>FFserver Config:</b>   " +
        item.ff_conf +
        "</p>" +
        "<p><b>Path:</b>   " +
        item.path +
        "</p>" +
        "<p><b>File:</b>   " +
        item.file +
        "</p>" +
        "<p><b>comments:</b>   " +
        item.comments +
        "</p>" +
        "<pre><b>Info:</b>   " +
        item.info +
        "</pre>";
    },
   getTags() {
      this.$axios
        .get("tags")
        .then((res) => {
          this.tags = res.data.data;
          this.total = res.data.data.length;
          this.loading = false;
        })
        .catch((error) => {
          console.log(error);
        });
    },
   handleCurrentChange(val) {
        this.page = val;
   }
  },
  computed: {
    AfterChangeData() {
        let start = (this.page - 1) * this.pageSize;
        let end = this.page * this.pageSize;
        return this.tags.slice(start, end)
    }
  },
  created() {
    this.getTags();
  },
};
</script>

<style scoped>
ul {
  list-style-type: none;
}
.Selector {
  cursor: pointer;
}

</style>
