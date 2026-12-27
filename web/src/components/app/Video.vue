<template>
  <div class="table-container">
      <div class="sf-toolbar">
        <div>
          <h3 class="sf-toolbar-title">{{ $t('文件') }}</h3>
          <span class="sf-toolbar-sub">Media assets and RTSP stream endpoints</span>
        </div>
        <el-dropdown class="dropdown">
          <el-button class="dropbtn" type="primary" plain size="small">
            <i class="fas fa-tasks"></i> {{$t('批量')}} <i class="fas fa-chevron-down"></i>
          </el-button>
        <template #dropdown><el-dropdown-menu class="dropdown-menu">
          <el-dropdown-item>
            <span @click="batchUpdate" :disabled="selected.length == 0">{{$t('更新')}}</span>
          </el-dropdown-item>
          <el-dropdown-item>
            <span @click="batchDelete" :disabled="selected.length == 0">{{$t('删除')}}</span>
          </el-dropdown-item>
        </el-dropdown-menu></template>
        </el-dropdown>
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
          <template v-slot="props">
            <el-row>
              <el-col :span="12">
                <video
                  :src="get_video_url(props.row)"
                  class="video"
                  id="video"
                  controls
                  style="width: 95%; height: 95%"
                ></video>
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
                <template #label> Scan ID: </template>
                {{ props.row.scan_id }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label> MD5: </template>
                {{ props.row.md5 }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label> Added Time: </template>
                {{ props.row.date_added }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label> FFserver Config: </template>
                {{ props.row.ff_conf }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label> Path: </template>
                {{ props.row.path }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label> Comments: </template>
                {{ props.row.comments }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label>{{$t('同一文件的RTSP')}}</template>
                {{ md5_rtsp }}
              </el-descriptions-item>
              <el-descriptions-item>
                <el-drawer v-model="drawer" :with-header="false">
                  <span
                    ><H2 style="text-align: center"> Info </H2>
                    <pre class="details">{{ detail }} </pre>
                  </span>
                </el-drawer>
                <template #label>{{$t('详情：')}}</template>
                <el-link
                  type="info"
                  @click="get_detail(props.row.id)"
                  style="font-size: 0.7rem"
                  ><i class="fas fa-info-circle"></i> {{$t('查看')}}</el-link
                >
              </el-descriptions-item>
            </el-descriptions>
              </el-col>
            </el-row>
          </template>
        </el-table-column>
        <el-table-column prop="file" :label="$t('文件')" sortable>
          <template v-slot="props">
            <el-popover placement="top-start" width="200" trigger="hover">
              <el-image :src="get_image(props.row)"></el-image>
              <template #reference><span>{{ props.row.file }}</span></template>
            </el-popover>
          </template>
        </el-table-column>
        <el-table-column prop="rtsp" label="RTSP" sortable>
          <template #default="{ row }">
            <span class="sf-mono rtsp-text">{{ row.rtsp }}</span>
            <i v-if="row.rtsp"
               class="fas fa-copy copy-icon"
               title="Copy RTSP URL"
               @click="copyText(row.rtsp)"></i>
          </template>
        </el-table-column>
        <el-table-column :label="$t('标签')" sortable>
          <template v-slot="scope">
            <div v-if="scope.row.tags && scope.row.tags.trim() !== ''">
            <el-tag
              v-for="tag in scope.row.tags.split(',')"
              :key="tag"
              style="margin: 0px 2px;"
            >
              {{ tag.trim() }}
            </el-tag>
            </div>
      </template>
        </el-table-column>
        <el-table-column :label="$t('执行')" width="100px">
          <template v-slot="props">
            <span
              class="sf-action"
              title="Edit tags"
              @click="editVideo(props.row)"
              ><i class="fas fa-tag"></i
            ></span>
            <span
              class="sf-action sf-action--danger"
              title="Delete"
              @click="deleteVideo(props.row.id, props.row.file)"
              v-if="last_action != 'getDeletedVideos'"
              ><i class="fas fa-trash-alt"></i
            ></span>
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination-container">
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
        :title="$t('更新')"
        :close-on-click-modal="false"
        v-model="editVisible"
        @close="handleCloseEdit"
      >
        <el-form :model="form" label-position="left">
          <el-form-item :label="$t('文件名')" :label-width="formLabelWidth">
            <el-input
              v-model="form.file"
              placeholder=""
              autocomplete="off"
              disabled
              size="mini"
            ></el-input>
          </el-form-item>
          <el-form-item label="Tags" :label-width="formLabelWidth">
            <vue-tags-input
              v-model="tag"
              :tags="tags"
              @tags-changed="newTags => tags = newTags"
              class="tags-input"
            />
          </el-form-item>
          <el-form-item :label="$t('备注')" :label-width="formLabelWidth">
            <el-input
              v-model="form.comments"
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
        </el-form>
        <template #footer><div class="dialog-footer">
          <el-button @click="editVisible = false" size="mini">{{$t('取 消')}}</el-button>
          <el-button type="primary" @click="submitVideo(form.id)" size="mini"
            >{{$t('确 定')}}</el-button
          >
        </div></template>
      </el-dialog>
      <el-dialog
        :title="$t('批量更新')"
        :close-on-click-modal="false"
        v-model="batchUpdateVisible"
      >
        <el-form :model="form">
          <el-form-item :label="$t('文件名')" :label-width="formLabelWidth">
            <div class="flex-container">
              <span v-for="file in form.files">
                {{ file }}
              </span>
            </div>

          </el-form-item>
          <el-form-item label="Tags" :label-width="formLabelWidth">
            <vue-tags-input
              v-model="tag"
              :tags="tags"
              @tags-changed="newTags => tags = newTags"
              class="tags-input"
            />
          </el-form-item>
          <el-form-item :label="$t('备注')" :label-width="formLabelWidth">
            <el-input
              v-model="form.comments"
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
        </el-form>
        <template #footer><div class="dialog-footer">
          <el-button @click="batchUpdateVisible = false" size="mini"
            >{{$t('取 消')}}</el-button
          >
          <el-button type="primary" @click="batchUpdateSubmit" size="mini"
            >{{$t('确 定')}}</el-button
          >
        </div></template>
      </el-dialog>
      <el-dialog :title="deletedialogTitle" v-model="batchDeleteVisible">
        <el-form :model="form">
          <el-form-item :label="$t('文件名')" :label-width="formLabelWidth">
            <span v-for="file in form.files">
              {{ file }}
            </span>
          </el-form-item>
        </el-form>
        <template #footer><div class="dialog-footer">
          <el-button @click="batchDeleteVisible = false" size="mini"
            >{{$t('取 消')}}</el-button
          >
          <el-button type="primary" @click="batchDeleteSubmit" size="mini"
            >{{$t('确 定')}}</el-button
          >
        </div></template>
      </el-dialog>
    </div>
</template>

<script>
import i18n from '../../lang/index'
import VueTagsInput from '@sipec/vue3-tags-input';

export default {
  components: {
    VueTagsInput
  },
  data() {
    return {
      tag: '',
      tags: [],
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
        files:[],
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
  computed: {
    deletedialogTitle() {
      console.log(this.form)
      if (this.form.files){
        return this.$t('批量删除') + ':' + this.form.files.length + ' ' + this.$t('文件');
      }
    }
  },
  methods: {
    get_video_url(row) {
      return "http://" + this.$config.ip + ":" + this.$config.port + "/video/" + row.id;
    },
    get_image(row) {
      return "http://" + this.$config.ip + ":" + this.$config.port + "/thumbnail/" + row.thumbnail;
    },
    copyText(text) {
      const input = document.createElement('input');
      input.value = text;
      document.body.appendChild(input);
      input.select();
      document.execCommand('copy');
      document.body.removeChild(input);
      this.$message.success('复制成功');
    },
    get_detail(id) {
      var that = this;
      this.$axios.get("rtsp/" + id)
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
      if(this.selected.length > 0){
        this.batchUpdateVisible = true;
        const files = this.selected.map(function (element) {
          return element.file;
        });
        this.form.files = files;
      }else{
        this.$Message.info(i18n.t('请先选择文件'));
      }
    },
    batchUpdateSubmit() {
      const ids = this.selected.map(function (element) {
        return element.id;
      });
      this.form.tags = this.tags.map(tag => tag.text).join(',');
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
          this.$Message.success(i18n.t('批量更新成功'));
        })
        .catch((error) => {
          console.log(error);
        });
    },
    batchDelete() {
      if(this.selected.length > 0){
        const files = this.selected.map(function (element) {
          return element.file;
        });
        this.form.files = files;
        this.batchDeleteVisible = true;
      }else{
        this.$Message.info(i18n.t('请先选择文件'));
      }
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
          this.$Message.success(i18n.t('批量删除成功'));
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
        i18n.t('此操作将删除数据库记录，并移动文件到deleted, 是否继续?'),
        i18n.t('提示'),
        {
          confirmButtonText: i18n.t('确定'),
          cancelButtonText: i18n.t('取消'),
          type: "warning",
        }
      ).then(() => {
        this.$axios
          .delete("rtsp/" + id)
          .then((res) => {
            this.$Message.success(i18n.t('删除 {0} 成功.', [name]));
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
      if(this.form.tags.includes(',')){
        this.tags = this.form.tags.split(',').map(item => ({
          text: item.trim(),
          tiClasses: ["ti-valid"]
        }));
      } else{
        if(this.form.tags.trim() && !this.tags.includes(this.form.tags.trim())) {
          this.tags.push({text: this.form.tags.trim(), tiClasses: ["ti-valid"]});
        }else{
          this.tags = []
        }
      }
      this.form.tags = '';
    },
    handleCloseEdit(){
      this.editVisible = false;
      this.form.tags = this.tags.map(tag => tag.text).join(',');
      this.tags = [];
    },
    submitVideo(id) {
      this.editVisible = false;
      this.form.tags = this.tags.map(tag => tag.text).join(',');
      this.$axios
        .put("rtsp/" + id, this.form)
        .then((res) => {
          this.$Message.success(i18n.t('更新 {0} 成功.', [name]));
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
      if (element === i18n.t('全部')) {
        this.getVideos();
      }
      if (element === i18n.t('已删除')) {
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
.table-container {
  position: relative;
  width: 100%;
  background: var(--sf-surface);
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius-lg);
  box-shadow: var(--sf-shadow-sm);
  padding: 18px 20px 12px;
  box-sizing: border-box;
}
.sf-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.sf-toolbar-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--sf-text);
}
.sf-toolbar-sub {
  font-size: 12px;
  color: var(--sf-text-muted);
}
.dropdown {
  display: inline-block;
}
.dropbtn {
  border-radius: var(--sf-radius);
}
.rtsp-text {
  color: var(--sf-text-secondary);
  word-break: break-all;
}
.copy-icon {
  margin-left: 8px;
  color: var(--sf-text-muted);
  cursor: pointer;
  font-size: 12px;
  transition: color 0.15s ease;
}
.copy-icon:hover {
  color: var(--sf-brand);
}
.sf-action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  margin-right: 4px;
  border-radius: 6px;
  color: var(--sf-brand);
  cursor: pointer;
  font-size: 12px;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.sf-action:hover {
  background: var(--sf-brand-soft);
}
.sf-action--danger {
  color: var(--sf-danger);
}
.sf-action--danger:hover {
  background: var(--sf-danger-soft);
}
.pagination-container {
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 20px 0 8px 0;
}
.details {
  padding: 5px;
  text-wrap: normal;
}
.tags-input {
  width: 100%;
  max-width: unset !important;
  height: 28px;
  line-height: 28px;
  border-radius: 4px;
}
.ti-input {
  padding: 0px !important;
}

.flex-container {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  padding: 1px;
}
</style>
