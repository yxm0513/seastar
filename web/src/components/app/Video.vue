<template>
  <div class="table-container">
      <el-dropdown class="dropdown">
        <el-button class="dropbtn" type="success" plain size="small">{{$t('批量')}} <i class="fas fa-caret-right "></i></el-button>
        <template #dropdown>
        <el-dropdown-menu class="dropdown-menu">
          <el-dropdown-item>
            <span @click="batchUpdate" :disabled="selected.length == 0">{{$t('更新')}}</span>
          </el-dropdown-item>
          <el-dropdown-item v-if="isAdmin">
            <span @click="batchDelete" :disabled="selected.length == 0">{{$t('删除')}}</span>
          </el-dropdown-item>
        </el-dropdown-menu>
        </template>
      </el-dropdown>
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
          <template #default="props">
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
              size="small"
              border
              style="margin-top: 8px"
            >
              <el-descriptions-item>
                <template #label>{{ $t('video.scanId') }}:</template>
                {{ props.row.scan_id }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label>{{ $t('video.md5') }}:</template>
                {{ props.row.md5 }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label>{{ $t('video.addedTime') }}:</template>
                {{ props.row.date_added }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label>{{ $t('video.engineConfig') }}:</template>
                {{ props.row.ff_conf }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label>{{ $t('video.path') }}:</template>
                {{ props.row.path }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label>{{ $t('video.comments') }}:</template>
                {{ props.row.comments }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label>{{$t('同一文件的RTSP')}}</template>
                {{ md5_rtsp }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label>{{$t('详情：')}}</template>
                <el-link
                  type="info"
                  @click="get_detail(props.row.id)"
                  style="font-size: 0.7rem"
                  >{{$t('查看')}}</el-link
                >
              </el-descriptions-item>
            </el-descriptions>
              </el-col>
            </el-row>
          </template>
        </el-table-column>
        <el-table-column prop="file" :label="$t('文件')" sortable>
          <template #default="props">
            <el-popover placement="top-start" width="200" trigger="hover">
              <el-image v-if="props.row.thumbnail" :src="get_image(props.row)"></el-image>
              <span v-else class="muted">{{ $t('video.noThumbnail') }}</span>
              <template #reference>
                <span>
                {{ props.row.file }}
                <el-tag v-if="isPending(props.row)" size="small" type="info" effect="plain">{{ $t('video.pending') }}</el-tag>
                <el-tag v-if="isMissing(props.row)" size="small" type="warning" effect="plain">{{ $t('video.missing') }}</el-tag>
                </span>
              </template>
            </el-popover>
          </template>
        </el-table-column>
        <el-table-column prop="rtsp" :label="$t('video.rtsp')" sortable>
          <template #default="{ row }">
            <template v-if="row.rtsp">
              <el-link :underline="false">{{ row.rtsp }}</el-link>
              <i
                style="margin-left: 4px; cursor: pointer"
                class="fas fa-copy"
                :title="$t('video.copyRtsp')"
                @click="copyText(row.rtsp)"
              ></i>
            </template>
            <span v-else class="muted">
              {{ isPending(row) ? $t('video.pendingAssignment') : '—' }}
            </span>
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
          <template #default="props">
            <span
              style="color: var(--sf-fog); margin-right: 10px"
              class="myhover sf-action"
              @click="editVideo(props.row)"
              ><i class="fas fa-tags"></i
            ></span>
            <span
              style="color: var(--sf-danger)"
              class="myhover"
              :title="$t('video.deleteAdmin')"
              @click="deleteVideo(props.row.id, props.row.file)"
              v-if="isAdmin && last_action != 'getDeletedVideos'"
              ><i class="fas fa-trash"></i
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
      <video-detail-drawer v-model:visible="drawer" :detail="detail" />
      <video-edit-dialog
        v-model:visible="editVisible"
        :form="form"
        v-model:tag="tag"
        v-model:tags="tags"
        :form-label-width="formLabelWidth"
        @submit="submitVideo(form.id)"
        @close="handleCloseEdit"
      />
      <video-batch-dialogs
        :update-visible="batchUpdateVisible"
        :delete-visible="batchDeleteVisible"
        :files="form.files"
        v-model:tag="tag"
        v-model:tags="tags"
        v-model:comments="form.comments"
        :form-label-width="formLabelWidth"
        @hide-update="batchUpdateVisible = false"
        @hide-delete="batchDeleteVisible = false"
        @update-submit="batchUpdateSubmit"
        @delete-submit="batchDeleteSubmit"
      />
    </div>
</template>

<script>
import i18n from '../../lang/index'
import { encodePath, errorMessage, mediaUrl } from '../../utils/api';
import VideoDetailDrawer from './video/VideoDetailDrawer.vue';
import VideoEditDialog from './video/VideoEditDialog.vue';
import VideoBatchDialogs from './video/VideoBatchDialogs.vue';

export default {
  components: {
    VideoDetailDrawer,
    VideoEditDialog,
    VideoBatchDialogs,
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
    // Support landing on /vms with ?search_value=... (Search is in the header
    // on every page, so the component may be created with a search already set).
    if (this.$route.query && this.$route.query.search_value) {
      this.$store.commit("set_search", this.$route.query.search_value);
      this.search(1);
    } else {
      this.getVideos(1);
    }
  },
  computed: {
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
  },
  methods: {
    get_video_url(row) {
      return mediaUrl("/video/" + encodeURIComponent(row.id));
    },
    get_image(row) {
      if (!row.thumbnail) return "";
      return mediaUrl("/thumbnail/" + encodePath(row.thumbnail));
    },
    isPending(row) {
      if (!row) return false;
      if (row.state) return row.state === "pending";
      return !row.rtsp;
    },
    isMissing(row) {
      return !!row && row.state === "missing";
    },
    copyText(text) {
      const input = document.createElement('input');
      input.value = text;
      document.body.appendChild(input);
      input.select();
      document.execCommand('copy');
      document.body.removeChild(input);
      this.$message.success(this.$t('video.copied'));
    },
    get_detail(id) {
      var that = this;
      this.$axios.get("rtsp/" + id)
        .then((res) => {
          const body = res.data || {};
          const d = body.data !== undefined && body.data !== null ? body.data : body;
          that.detail = String((d && d.info) || body.info || "").replace(/(^[ \t]*\n)/gm, "");
          that.drawer = true;
        })
        .catch((error) => {
          that.$Message.error(errorMessage(error, that.$t('video.loadDetailError')));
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
          this.$Message.error(errorMessage(error, this.$t('video.batchDeleteError')));
        });
    },
    getVideos(val) {
      this.page = val;
      this.last_action = "getVideos";
      this.loading = true;
      this.$axios
        .get("rtsps/" + val)
        .then((res) => {
          const d = res.data.data || {};
          this.videos = d.items || [];
          this.total = d.total || 0;
          this.loading = false;
        })
        .catch((error) => {
          this.loading = false;
          this.$Message.error(errorMessage(error, this.$t('video.loadError')));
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
        .get("rtsp/" + id)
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
            if (this.total > 0) this.total -= 1;
          })
          .catch((error) => {
            this.$Message.error(errorMessage(error, this.$t('video.deleteError')));
          });
      }).catch(() => {});
    },
    editVideo(obj) {
      this.editVisible = true;
      // Work on a copy so cancelling never mutates the table row.
      this.form = Object.assign({}, obj, { files: this.form.files || [] });
      const tagText = String(obj.tags || "").trim();
      this.tags = tagText
        ? tagText
            .split(",")
            .map((item) => item.trim())
            .filter((text) => text)
            .map((text) => ({ text: text, tiClasses: ["ti-valid"] }))
        : [];
    },
    handleCloseEdit(){
      this.editVisible = false;
      this.form.tags = this.tags.map(tag => tag.text).join(',');
      this.tags = [];
    },
    submitVideo(id) {
      const payload = Object.assign({}, this.form, {
        tags: this.tags.map((tag) => tag.text).join(","),
        comments: this.form.comments || "",
      });
      const fileLabel = payload.file || String(id);
      this.editVisible = false;
      this.$axios
        .put("rtsp/" + id, payload)
        .then((res) => {
          this.$Message.success(i18n.t('更新 {0} 成功.', [fileLabel]));
          this.tags = [];
          this.getVideos(this.page);
        })
        .catch((error) => {
          this.$Message.error(errorMessage(error, this.$t('video.updateError')));
        });
    },
    search(val) {
      this.last_action = "search";
      this.loading = true;
      this.page = val;
      this.$axios
        .get("search", { params: { q: this.$store.state.search_value, page: val } })
        .then((res) => {
          const body = res.data || {};
          const d = body.data !== undefined && body.data !== null ? body.data : body;
          this.videos = (d && d.items) || [];
          this.total = (d && d.total) || 0;
          this.loading = false;
        })
        .catch((error) => {
          this.loading = false;
          this.$Message.error(errorMessage(error, this.$t('video.searchError')));
        });
    },
  },
  watch: {
    // Search.vue pushes { path: '/', query: { search_value } }.
    $route(to, from) {
      const toSearch = to.query && to.query.search_value;
      const fromSearch = from && from.query && from.query.search_value;
      if (toSearch) {
        this.search(1);
      } else if (fromSearch) {
        this.getVideos(1);
      }
    },
  }
};
</script>

<style>
.table-container {
  position: relative;
  width: 100%;
  overflow-x: auto;
}

.dropdown {
  float: right;
  margin: 3px 20px;
}

.dropbtn {
  border-radius: 5px;
  margin-right: 15px;
}
.pagination-container {
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 20px 0 30px 0;
}
.muted {
  color: var(--sf-text-secondary);
  font-size: 12px;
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
