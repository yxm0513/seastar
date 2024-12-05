<template>
  <Main>
    <div>
      <div>
        <el-row :gutter="20">
          <el-col :span="20">视频总数: {{ total }}</el-col>
          <el-col :span="4">
            <el-button
              type="primary"
              size="mini"
              @click="batchUpdate"
              :disabled="selected.length == 0"
            >
              批量更新
            </el-button>
            <el-button
              type="danger"
              size="mini"
              @click="batchDelete"
              :disabled="selected.length == 0"
            >
              批量删除
            </el-button>
          </el-col>
        </el-row>
      </div>
      <el-table
        :data="videos"
        ref="table"
        v-loading="loading"
        :row-key="getRowKeys"
        :expand-row-keys="expands"
        @expand-change="handleExpandChange"
        stripe
        @selection-change="handleSelectionChange"
      >
        <el-table-column type="selection" width="55"> </el-table-column>
        <el-table-column type="expand">
          <template slot-scope="props">
            <el-row>
              <el-col :span="12">
                <img
                  :src="
                    'http://' +
                    $config.ip +
                    ':'+this.$config.port + '/thumbnail/' +
                    props.row.thumbnail
                  "
                />
              </el-col>
              <el-col :span="12">
            <el-descriptions
              class="margin-top"
              :column="1"
              size="mini"
              border
              style="margin-top: 8px"
            >
              <el-descriptions-item>
                <template slot="label"> Scan ID: </template>
                {{ props.row.scan_id }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label"> MD5: </template>
                {{ props.row.md5 }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label"> Added Time: </template>
                {{ props.row.date_added }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label"> FFserver Config: </template>
                {{ props.row.ff_conf }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label"> Path: </template>
                {{ props.row.path }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label"> Comments: </template>
                {{ props.row.comments }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label"> 同一文件的RTSP </template>
                {{ md5_rtsp }}
              </el-descriptions-item>
              <el-descriptions-item>
                <el-drawer :visible.sync="drawer" :with-header="false">
                  <span
                    ><b>Info:</b>
                    <pre>{{ detail }} </pre>
                  </span>
                </el-drawer>
                <template slot="label"> 详情： </template>
                <el-link
                  type="info"
                  icon="el-icon-info"
                  @click="get_detail(props.row.id)"
                  style="font-size: 0.7rem"
                  >查看</el-link
                >
              </el-descriptions-item>
            </el-descriptions>
              </el-col>
            </el-row>
          </template>
        </el-table-column>
        <el-table-column prop="file" label="File" sortable> </el-table-column>
        <el-table-column prop="rtsp" label="RTSP" sortable> </el-table-column>
        <el-table-column prop="tags" label="Tags" sortable> </el-table-column>
        <el-table-column label="Actions" width="100px">
          <template slot-scope="props">
            <span
              style="color: Dodgerblue; margin-right: 10px"
              class="myhover"
              @click="editVideo(props.row)"
              ><i class="el-icon-collection-tag"></i
            ></span>
            <span
              style="color: Tomato"
              class="myhover"
              @click="deleteVideo(props.row.id, props.row.file)"
              v-if="last_action != 'getDeletedVideos'"
              ><i class="el-icon-delete"></i
            ></span>
          </template>
        </el-table-column>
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
          @current-change="getChange"
          :page-size="pageSize"
          :total="total"
        >
        </el-pagination>
      </div>
      <el-dialog
        title="更新"
        :close-on-click-modal="false"
        :visible.sync="editVisible"
      >
        <el-form :model="form">
          <el-form-item label="文件名" :label-width="formLabelWidth">
            <el-input
              v-model="form.file"
              placeholder=""
              autocomplete="off"
              disabled
              size="mini"
            ></el-input>
          </el-form-item>
          <el-form-item label="Tags" :label-width="formLabelWidth">
            <el-input
              v-model="form.tags"
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
          <el-form-item label="备注" :label-width="formLabelWidth">
            <el-input
              v-model="form.comments"
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
        </el-form>
        <div slot="footer" class="dialog-footer">
          <el-button @click="editVisible = false" size="mini">取 消</el-button>
          <el-button type="primary" @click="submitVideo(form.id)" size="mini"
            >确 定</el-button
          >
        </div>
      </el-dialog>
      <el-dialog
        title="批量更新"
        :close-on-click-modal="false"
        :visible.sync="batchUpdateVisible"
      >
        <el-form :model="form">
          <el-form-item label="文件名" :label-width="formLabelWidth">
            <ul>
              <li
                v-for="file in form.files"
                size="mini"
                style="
                  list-style-type: none;
                  padding: 0;
                  mrgin: 0;
                  line-height: 18px;
                "
              >
                {{ file }}
              </li>
            </ul>
          </el-form-item>
          <el-form-item label="Tags" :label-width="formLabelWidth">
            <el-input
              v-model="form.tags"
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
          <el-form-item label="备注" :label-width="formLabelWidth">
            <el-input
              v-model="form.comments"
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
        </el-form>
        <div slot="footer" class="dialog-footer">
          <el-button @click="batchUpdateVisible = false" size="mini"
            >取 消</el-button
          >
          <el-button type="primary" @click="batchUpdateSubmit" size="mini"
            >确 定</el-button
          >
        </div>
      </el-dialog>
      <el-dialog title="批量删除" :visible.sync="batchDeleteVisible">
        <el-form :model="form">
          <el-form-item label="文件名" :label-width="formLabelWidth">
            <ul>
              <li
                v-for="file in form.files"
                size="mini"
                style="
                  list-style-type: none;
                  padding: 0;
                  mrgin: 0;
                  line-height: 18px;
                "
              >
                {{ file }}
              </li>
            </ul>
          </el-form-item>
        </el-form>
        <div slot="footer" class="dialog-footer">
          <el-button @click="batchDeleteVisible = false" size="mini"
            >取 消</el-button
          >
          <el-button type="primary" @click="batchDeleteSubmit" size="mini"
            >确 定</el-button
          >
        </div>
      </el-dialog>
    </div>
  </Main>
</template>

<script>
import Main from "./Main.vue";
export default {
  components: {
    Main,
  },
  data() {
    return {
      editVisible: false,
      batchUpdateVisible: false,
      batchDeleteVisible: false,
      video_info: {},
      videos: [],
      selected: [],
      form: {
        file: "",
        mp4: "",
        rtsp: "",
        tags: "",
        comments: "",
      },
      formLabelWidth: "120px",
      loading: true,
      last_action: "",
      value: [],
      expands: [],
      pageSize: 30,
      page: 1,
      total: 0,
      md5_rtsp: [],
      drawer: false,
      detail: "",
    };
  },
  created:function() {
    this.getVideos(this.page);
  },
  methods: {
    get_detail(id) {
      var that = this;
      this.$axios({
        method: "get",
        url: "rtsp/" + id,
      })
        .then((res) => {
          that.detail = res.data.info.replace(/(^[ \t]*\n)/gm, "");
          that.drawer = true;
        })
        .catch((error) => {
          console.log(error);
        });
    },
    getRowKeys(row) {
        return row.id;
    },
    handleExpandChange(row) {
      const id = row.id;
      const lastId = this.expands[0];
      this.expands = id === lastId ? [] : [id];
      this.getMd5RTSP(row);
    },
    getMd5RTSP(row) {
      var that = this;
      this.$axios
        .get("md5/" + row.md5)
        .then((res) => {
          that.md5_rtsp = [];

          res.data.data.forEach(function (r) {
            that.md5_rtsp.push(r.rtsp);
          });
        })
        .catch((error) => {
          console.log(error);
        });
    },
    handleSelectionChange(val) {
      this.selected = val;
    },
    batchUpdate() {
      const files = this.selected.map(function (element) {
        return element.file;
      });
      this.form.files = files;
      this.batchUpdateVisible = true;
    },
    batchUpdateSubmit() {
      const ids = this.selected.map(function (element) {
        return element.id;
      });
      const data = { ids: ids, form: this.form };
      this.$axios
        .put("rtsps", data)
        .then((res) => {
          this.batchUpdateVisible = false;
          if (this.last_action == "search") {
            this.search(this.page);
          } else if (this.last_action == "getDeletedVideos") {
            this.getDeletedVideos();
          } else {
            this.getVideos(this.page);
          }
          this.$Message.success(`批量更新成功`);
        })
        .catch((error) => {
          console.log(error);
        });
    },
    batchDelete() {
      const files = this.selected.map(function (element) {
        return element.file;
      });
      this.form.files = files;
      this.batchDeleteVisible = true;
    },
    batchDeleteSubmit() {
      const ids = this.selected.map(function (element) {
        return element.id;
      });
      const data = { ids: ids };
      this.$axios
        .post("rtsps", data)
        .then((res) => {
          this.batchDeleteVisible = false;
          if (this.last_action == "search") {
            this.search(this.page);
          } else {
            this.getVideos(this.page);
          }
          this.$Message.success(`批量删除成功`);
        })
        .catch((error) => {
          console.log(error);
        });
    },
    getVideos(val) {
      this.page = val;
      this.last_action = "getVideos";
      this.loading = true;
      this.$axios
        .get("rtsps/" + val)
        .then((res) => {
          this.videos = res.data.data.items;
          this.total = res.data.data.total;
          this.loading = false;
        })
        .catch((error) => {
          console.log(error);
        });
    },
    getChange(val) {
      if (this.last_action === "getVideos") {
        this.getVideos(val);
      } else {
        this.search(val);
      }
    },
    getVideoInfo(id) {
      this.$axios
        .get("trsp/" + id)
        .then((res) => {
          this.video_info = res.data.data;
        })
        .catch((error) => {
          console.log(error);
        });
    },
    deleteVideo(id, name) {
      this.$confirm(
        "此操作将删除数据库记录，并移动文件到deleted, 是否继续?",
        "提示",
        {
          confirmButtonText: "确定",
          cancelButtonText: "取消",
          type: "warning",
        }
      ).then(() => {
        this.$axios
          .delete("rtsp/" + id)
          .then((res) => {
            this.$Message.success(`删除 ${name} 成功.`);
            const index = this.videos.findIndex((video) => video.id === id);
            if (~index) this.videos.splice(index, 1);
          })
          .catch((error) => {
            console.log(error);
          });
      });
    },
    editVideo(obj) {
      this.editVisible = true;
      this.form = obj;
    },
    submitVideo(id) {
      this.editVisible = false;
      this.$axios
        .put("rtsp/" + id, this.form)
        .then((res) => {
          this.$Message.success(`更新 ${name} 成功.`);
        })
        .catch((error) => {
          console.log(error);
        });
    },
    search(val) {
      this.last_action = "search";
      this.loading = true;
      this.page = val;
      this.$axios
        .get("search?q=" + this.$store.state.search_value + "&page=" + val)
        .then((res) => {
          this.videos = res.data.data.items;
          this.total = res.data.data.total;
          this.loading = false;
        })
        .catch((error) => {
          console.log(error);
        });
    },
    handleSelect(event, element) {
      if (element === "全部") {
        this.getVideos();
      }
      if (element === "已删除") {
        this.getDeletedVideos();
      }
    },
  },
  watch: {
    // 如果是搜索，search.vue 点击之后会往router里push 也就是跳转
    $route(to, from) {
      if (to.query.search_value) {
        this.search(1);
      }else{
        this.$router.go(0)
      }
    }
  }
};
</script>

<style>
</style>
