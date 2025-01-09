<template>
    <div class="md-container">
      <div  @click="toggle_scan" v-if="!loading">
        <el-button :type="getTypeByScaning" circle class="scan">
          <span v-if="scanning">
            <i class="el-icon-loading switch-button"></i>
          </span>
          <span v-else>
            <i class="el-icon-switch-button switch-button" ></i>
          </span>
        </el-button>
      </div>

      <el-dialog
      title="确认停止扫描"
      :visible.sync="dialogVisible"
      width="30%">
      <span>确定要停止扫描吗？</span>
      <span slot="footer" class="dialog-footer">
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="confirm_stop_scan">确认</el-button>
      </span>
    </el-dialog>
      <el-table
        :data="scans"
        ref="scanTable"
        v-loading="loading"
        :cell-style="{ padding: '2', height: '8px' }"
        row-key="id"
        :expand-row-keys="expands"
        @expand-change="handleExpandChange"
      >
        <el-table-column type="expand">
          <template slot-scope="scope">
            <h5>{{$t('扫描日志')}}</h5>
            <pre>{{ scope.row.log }}</pre>
          </template>
        </el-table-column>
        <el-table-column prop="id" label="ID" width="90"> </el-table-column>
        <el-table-column label="Percentage">
          <template slot-scope="scope">
            <el-progress
              :text-inside="true"
              :stroke-width="26"
              :percentage="scope.row.percentage"
            ></el-progress>
          </template>
        </el-table-column>
        <el-table-column label="Status" width="150">
          <template slot-scope="scope">
            <el-button
              :type="getTypeByValue(scope.row.status)"
              style="width: 100%; height: 50%"
              >{{ getStatusByValue(scope.row.status) }}</el-button
            >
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
      scanning: false,
      percentage: 0,
      scans: [],
      type: "primary",
      timer: "",
      lastest_id: 0,
      loading: true,
      expands: [],
      dialogVisible: false,
    };
  },
  methods: {
    getRowKeys(row) {
      return row.id;
    },
    handleExpandChange(row) {
      const id = row.id;
      const lastId = this.expands[0];
      this.expands = id === lastId ? [] : [id];
      if (this.expands.length) {
        this.$store.commit("set_expand", this.expands[0]);
      } else {
        this.$store.commit("set_expand", "");
      }
    },
    start_scan() {
      this.$axios
        .post("action", { event_id: 1 })
        .then((res) => {
          if (res.data.status === "ok") {
            this.scanning = true;
            this.$Message.success(i18n.t('扫描启动'));
            // 等待数据库已经有新记录
            const self = this;
            const t = setTimeout(function () {
              // 第一次scan 或者新的一次未完成的scan, 一直查询
              if (
                typeof self.latest_id == "undefined" ||
                self.scans[0].id == self.latest_id
              ) {
                self.get_scans();
              }
            }, 1000);
          } else {
            this.scanning = false;
            this.$Message.error(i18n.t('失败 : {0}', [res.data.msg]));
          }
        })
        .catch((error) => {
          console.log(error);
        });
    },
    stop_scan() {
      this.$axios
        .post("action", { event_id: 3 })
        .then((res) => {
          console.log(res.data);
        })
        .catch((error) => {
          console.log(error);
        });
    },
    toggle_scan() {
      if (this.scanning) {
        this.show_stop_confirm();
      } else {
        this.start_scan();
      }
    },
    show_stop_confirm() {
      this.dialogVisible = true;
    },
    confirm_stop_scan() {
      this.dialogVisible = false;
      this.stop_scan();
    },
    get_scans() {
      this.$axios
        .get("scans")
        .then((res) => {
          this.scans = res.data.data;
          this.loading = false;
          this.expands = [this.$store.state.expand_row];
          // 最新的scan 未完成
          if (
            this.scans.length > 0 &&
            (typeof this.scans[0].status === "undefined" ||
              this.scans[0].status === null)
          ) {
            this.scanning = true;
            this.lastest_id = this.scans[0].id;
          } else {
            this.scanning = false;
          }
        })
        .catch((error) => {
          console.log(error);
        });
    },
    get_last_scan() {
      this.$axios
        .post("action", { event_id: 2 })
        .then((res) => {
          console.log(res.data);
        })
        .catch((error) => {
          console.log(error);
        });
    },
  },
  created() {
    this.get_scans();
    const self = this;
    this.timer = setInterval(function () {
      if (self.scanning) {
        self.get_scans();
      }
    }, 1000);
  },
  computed: {
    getTypeByScaning() {
      if (this.scanning) {
        return "warning";
      } else {
        return "info";
      }
    },
    getStatusByValue() {
      return function (value) {
        if (value == -1) {
          return "FAIL";
        }
        if (value == 1) {
          return "SUCCESS";
        }
        if (value == 2) {
          return "STOP";
        }
        return "In Progress";
      };
    },
    getTypeByValue() {
      return function (value) {
        if (value == -1) {
          return "danger";
        }
        if (value == 1) {
          return "success";
        }
        if (value == 2) {
          // stopped
          return "info";
        }
        // in progress
        return "warning";
      };
    },
  },
  beforeDestroy() {
    clearInterval(this.timer);
  },
};
</script>

<style scoped>
.scan {
  margin-right: 40px;
  float: right;
  font-weight: bold;
  background-color: transparent;
}

.switch-button {
  font-weight: bold;
  color: #985f0d;
}

.switch-button:hover {
  color: black;
  cursor: pointer;
}
.el-button.is-circle {
  padding: 8px;
}
button {
  padding: 8px 13px;
  line-height: 1;
  font-family: inherit;
  font-size: 0.7rem;
  color: black;
}

pre {
  white-space: pre-wrap;
}
</style>
