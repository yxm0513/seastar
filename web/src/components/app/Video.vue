<template>
  <div class="table-container">
      <div class="table-toolbar desktop-toolbar">
        <span v-if="selected.length" class="selected-note">
          {{ $t('video.selectedCount', [String(selected.length)]) }}
        </span>
        <el-dropdown
          class="dropdown"
          trigger="click"
          @command="onBatchCommand"
        >
          <el-button class="dropbtn" size="small" :disabled="selected.length === 0">
            {{ $t('video.batchAction') }} <i class="fas fa-caret-down"></i>
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="update">{{ $t('video.batchEdit') }}</el-dropdown-item>
              <el-dropdown-item v-if="isAdmin" command="delete" divided>{{ $t('video.batchDelete') }}</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>

      <div v-loading="loading" class="mobile-view">
        <div class="mobile-bar">
          <label class="mobile-select-all">
            <input
              type="checkbox"
              :checked="videos.length > 0 && selected.length === videos.length"
              :disabled="!videos.length"
              @change="toggleSelectAll($event.target.checked)"
            />
            {{ $t('video.selectAll') }} ({{ selected.length }}/{{ videos.length }})
          </label>
          <div class="mobile-batch">
            <el-button size="small" :disabled="selected.length === 0" @click="batchUpdate">{{ $t('video.batchEdit') }}</el-button>
            <el-button v-if="isAdmin" size="small" type="danger" plain :disabled="selected.length === 0" @click="batchDelete">{{ $t('video.batchDelete') }}</el-button>
          </div>
        </div>
        <p v-if="!videos.length" class="mobile-empty">{{ $t('video.noData') }}</p>
        <article v-for="row in videos" :key="row.id" class="media-card">
          <div class="media-card-head">
            <label class="media-card-title">
              <input type="checkbox" :value="row" v-model="selected" />
              <span :title="row.file">{{ row.file }}</span>
            </label>
            <el-tag v-if="isPending(row)" size="small" type="info" effect="plain">{{ $t('video.pending') }}</el-tag>
            <el-tag v-if="isMissing(row)" size="small" type="warning" effect="plain">{{ $t('video.missing') }}</el-tag>
          </div>
          <div class="media-card-rtsp">
            <span class="media-card-label">{{ $t('video.rtsp') }}</span>
            <template v-if="row.rtsp">
              <span class="media-card-url" :title="row.rtsp">{{ row.rtsp }}</span>
              <button type="button" class="media-card-copy" :title="$t('video.copyRtsp')" @click="copyText(row.rtsp)">
                <i class="fas fa-copy"></i>
              </button>
            </template>
            <span v-else class="muted">{{ isPending(row) ? $t('video.pendingAssignment') : '—' }}</span>
          </div>
          <div v-if="row.tags && row.tags.trim()" class="media-card-tags">
            <el-tag v-for="tag in row.tags.split(',')" :key="tag" size="small" effect="plain">{{ tag.trim() }}</el-tag>
          </div>
          <div class="media-card-actions">
            <button type="button" class="media-card-btn" @click="toggleMobilePreview(row)">
              <i class="fas fa-play"></i> {{ expandedMobileId === row.id ? $t('video.hidePreview') : $t('video.preview') }}
            </button>
            <button type="button" class="media-card-btn" @click="editVideo(row)">
              <i class="fas fa-tags"></i> {{ $t('video.edit') }}
            </button>
            <button
              v-if="isAdmin && last_action != 'getDeletedVideos'"
              type="button"
              class="media-card-btn danger"
              @click="deleteVideo(row.id, row.file)"
            >
              <i class="fas fa-trash"></i> {{ $t('video.delete') }}
            </button>
          </div>
          <div v-if="expandedMobileId === row.id" class="media-card-preview">
            <video :src="get_video_url(row)" controls class="media-card-video"></video>
            <dl class="media-card-meta">
              <div><dt>{{ $t('video.scanId') }}</dt><dd>{{ row.scan_id }}</dd></div>
              <div><dt>{{ $t('video.engineConfig') }}</dt><dd>{{ row.ff_conf || '—' }}</dd></div>
              <div><dt>{{ $t('video.path') }}</dt><dd>{{ row.path }}</dd></div>
              <div><dt>{{ $t('video.comments') }}</dt><dd>{{ row.comments || '—' }}</dd></div>
              <div><dt>{{ $t('video.sameFileRtsp') }}</dt><dd>{{ md5_rtsp.join(', ') || '—' }}</dd></div>
              <div>
                <dt>{{ $t('video.expandDetails') }}</dt>
                <dd><el-link type="primary" @click="get_detail(row.id)">{{ $t('查看') }}</el-link></dd>
              </div>
            </dl>
          </div>
        </article>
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
          <template #default="props">
            <el-row :gutter="12">
              <el-col :xs="24" :sm="12">
                <video
                  :src="get_video_url(props.row)"
                  class="video"
                  id="video"
                  controls
                  style="width: 100%; max-height: 320px; background: #000"
                ></video>
              </el-col>
              <el-col :xs="24" :sm="12">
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
                <template #label>{{ $t('video.sameFileRtsp') }}</template>
                {{ md5_rtsp.join(', ') || '—' }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template #label>{{ $t('video.expandDetails') }}</template>
                <el-link
                  type="primary"
                  @click="get_detail(props.row.id)"
                  style="font-size: 12px"
                  >{{ $t('查看') }}</el-link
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
                <span class="file-name-cell">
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
              <span class="rtsp-text" :title="row.rtsp">{{ row.rtsp }}</span>
              <button
                type="button"
                class="copy-btn"
                :title="$t('video.copyRtsp')"
                @click="copyText(row.rtsp)"
              >
                <i class="fas fa-copy"></i>
              </button>
            </template>
            <span v-else class="muted">
              {{ isPending(row) ? $t('video.pendingAssignment') : '—' }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="tags" :label="$t('video.tags')" sortable>
          <template v-slot="scope">
            <div v-if="scope.row.tags && scope.row.tags.trim() !== ''" class="tag-list">
            <el-tag
              v-for="tag in scope.row.tags.split(',')"
              :key="tag"
              size="small"
              effect="plain"
              style="margin: 1px 2px;"
            >
              {{ tag.trim() }}
            </el-tag>
            </div>
      </template>
        </el-table-column>
        <el-table-column :label="$t('video.actions')" width="96">
          <template #default="props">
            <span
              class="myhover sf-action action-icon"
              :title="$t('video.edit')"
              @click="editVideo(props.row)"
              ><i class="fas fa-tags"></i
            ></span>
            <span
              class="myhover action-icon danger"
              :title="$t('video.deleteAdmin')"
              @click="deleteVideo(props.row.id, props.row.file)"
              v-if="isAdmin && last_action != 'getDeletedVideos'"
              ><i class="fas fa-trash"></i
            ></span>
          </template>
        </el-table-column>
        <template #empty>
          <div class="table-empty">{{ $t('video.noData') }}</div>
        </template>
      </el-table>
      <div class="pagination-container">
        <el-pagination
          background
          layout="prev, pager, next"
          @current-change="getChange"
          :current-page="page"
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
        :saving="saving"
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
        :saving="saving"
        @hide-update="closeBatchUpdate"
        @hide-delete="batchDeleteVisible = false"
        @update-submit="batchUpdateSubmit"
        @delete-submit="batchDeleteSubmit"
      />
    </div>
</template>

<script>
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
      saving: false,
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
      expandedMobileId: null,
    };
  },
  created:function() {
    // Support landing on /media with ?search_value=... (Search is in the header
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
    async copyText(text) {
      if (!text) return;
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(text);
        } else {
          const input = document.createElement('input');
          input.value = text;
          input.style.position = 'fixed';
          input.style.opacity = '0';
          document.body.appendChild(input);
          input.select();
          document.execCommand('copy');
          document.body.removeChild(input);
        }
        this.$message.success(this.$t('video.copied'));
      } catch (e) {
        this.$message.error(this.$t('video.copyFailed'));
      }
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
          that.$message.error(errorMessage(error, that.$t('video.loadDetailError')));
        });
    },
    getRowKeys(row) {
        return row.id;
    },
    handleExpandChange(row, expandedRows) {
      const rows = Array.isArray(expandedRows) ? expandedRows : [];
      const open = rows.some((r) => r.id === row.id);
      this.expands = open ? [row.id] : [];
      this.md5_rtsp = [];
      if (open) this.getMd5RTSP(row);
    },
    getMd5RTSP(row) {
      if (!row || !row.md5) {
        this.md5_rtsp = [];
        return;
      }
      this.$axios
        .get("md5/" + row.md5)
        .then((res) => {
          const body = res.data || {};
          const list = Array.isArray(body.data) ? body.data : [];
          this.md5_rtsp = list.map((r) => r.rtsp).filter(Boolean);
        })
        .catch(() => {
          this.md5_rtsp = [];
        });
    },
    handleSelectionChange(val) {
      this.selected = val;
    },
    toggleSelectAll(checked) {
      this.selected = checked ? this.videos.slice() : [];
    },
    clearSelection() {
      this.selected = [];
      this.$nextTick(() => {
        if (this.$refs.table && this.$refs.table.clearSelection) {
          this.$refs.table.clearSelection();
        }
      });
    },
    syncAfterLoad() {
      this.clearSelection();
      if (this.expandedMobileId != null && !this.videos.some((v) => v.id === this.expandedMobileId)) {
        this.expandedMobileId = null;
      }
      if (this.expands.length && !this.videos.some((v) => v.id === this.expands[0])) {
        this.expands = [];
        this.md5_rtsp = [];
      }
    },
    refreshCurrent() {
      if (this.last_action === "search") {
        this.search(this.page);
      } else {
        this.getVideos(this.page);
      }
    },
    toggleMobilePreview(row) {
      if (this.expandedMobileId === row.id) {
        this.expandedMobileId = null;
        this.md5_rtsp = [];
        return;
      }
      this.expandedMobileId = row.id;
      this.md5_rtsp = [];
      this.getMd5RTSP(row);
    },
    onBatchCommand(command) {
      if (!this.selected.length) {
        this.$message.info(this.$t('video.selectFirst'));
        return;
      }
      if (command === "update") this.batchUpdate();
      else if (command === "delete") this.batchDelete();
    },
    batchUpdate() {
      if (!this.selected.length) {
        this.$message.info(this.$t('video.selectFirst'));
        return;
      }
      this.tag = "";
      this.tags = [];
      this.form = {
        file: "",
        mp4: "",
        rtsp: "",
        tags: "",
        comments: "",
        files: this.selected.map((element) => element.file),
      };
      this.batchUpdateVisible = true;
    },
    closeBatchUpdate() {
      this.batchUpdateVisible = false;
      this.tag = "";
      this.tags = [];
      this.form.comments = "";
    },
    batchUpdateSubmit() {
      if (this.saving) return;
      const ids = this.selected.map((element) => element.id);
      if (!ids.length) {
        this.closeBatchUpdate();
        return;
      }
      const count = ids.length;
      const tags = this.tags.map((t) => t.text).join(",");
      const comments = this.form.comments || "";
      this.saving = true;
      this.$axios
        .put("rtsps", { ids: ids, form: { tags: tags, comments: comments } })
        .then(() => {
          this.batchUpdateVisible = false;
          this.tag = "";
          this.tags = [];
          this.form.comments = "";
          this.clearSelection();
          this.refreshCurrent();
          this.$message.success(this.$t('video.batchUpdated', [String(count)]));
        })
        .catch((error) => {
          this.$message.error(errorMessage(error, this.$t('video.updateError')));
        })
        .then(() => {
          this.saving = false;
        });
    },
    batchDelete() {
      if (!this.selected.length) {
        this.$message.info(this.$t('video.selectFirst'));
        return;
      }
      this.form.files = this.selected.map((element) => element.file);
      this.batchDeleteVisible = true;
    },
    batchDeleteSubmit() {
      if (this.saving) return;
      const ids = this.selected.map((element) => element.id);
      if (!ids.length) {
        this.batchDeleteVisible = false;
        return;
      }
      const count = ids.length;
      this.saving = true;
      this.$axios
        .post("rtsps", { ids: ids })
        .then((res) => {
          const body = res.data || {};
          const d = body.data || {};
          const deleted = Array.isArray(d.deleted) ? d.deleted.length : count;
          const failed = Array.isArray(d.failed) ? d.failed : [];
          this.batchDeleteVisible = false;
          this.form.files = [];
          const remaining = Math.max(0, this.total - deleted);
          const maxPage = Math.max(1, Math.ceil(remaining / this.pageSize));
          if (this.page > maxPage) this.page = maxPage;
          this.clearSelection();
          this.refreshCurrent();
          if (failed.length) {
            this.$message.warning(this.$t('video.batchDeletePartial', [String(deleted), String(failed.length)]));
          } else {
            this.$message.success(this.$t('video.batchDeleted', [String(deleted)]));
          }
        })
        .catch((error) => {
          this.$message.error(errorMessage(error, this.$t('video.batchDeleteError')));
        })
        .then(() => {
          this.saving = false;
        });
    },
    getVideos(val) {
      this.page = Math.max(1, Number(val) || 1);
      this.last_action = "getVideos";
      this.loading = true;
      this.$axios
        .get("rtsps/" + this.page)
        .then((res) => {
          const d = res.data.data || {};
          this.videos = d.items || [];
          this.total = d.total || 0;
          this.loading = false;
          this.syncAfterLoad();
        })
        .catch((error) => {
          this.loading = false;
          this.$message.error(errorMessage(error, this.$t('video.loadError')));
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
        this.$t('video.deleteConfirmBody', [name]),
        this.$t('video.deleteConfirmTitle'),
        {
          confirmButtonText: this.$t('video.deleteConfirmButton'),
          cancelButtonText: this.$t('common.cancel'),
          type: "warning",
          confirmButtonClass: "el-button--danger",
          closeOnClickModal: false,
        }
      ).then(() => {
        this.$axios
          .delete("rtsp/" + id)
          .then(() => {
            this.$message.success(this.$t('video.deleted', [name]));
            if (this.expandedMobileId === id) this.expandedMobileId = null;
            const remaining = Math.max(0, this.total - 1);
            const maxPage = Math.max(1, Math.ceil(remaining / this.pageSize));
            if (this.page > maxPage) this.page = maxPage;
            this.refreshCurrent();
          })
          .catch((error) => {
            this.$message.error(errorMessage(error, this.$t('video.deleteError')));
          });
      }).catch(() => {});
    },
    editVideo(obj) {
      this.tag = "";
      // Work on a copy so cancelling never mutates the table row.
      this.form = Object.assign({}, obj, { files: [] });
      const tagText = String(obj.tags || "").trim();
      this.tags = tagText
        ? tagText
            .split(",")
            .map((item) => item.trim())
            .filter((text) => text)
            .map((text) => ({ text: text, tiClasses: ["ti-valid"] }))
        : [];
      this.editVisible = true;
    },
    handleCloseEdit(){
      this.editVisible = false;
      this.tag = "";
      this.tags = [];
    },
    submitVideo(id) {
      if (this.saving) return;
      const payload = {
        tags: this.tags.map((tag) => tag.text).join(","),
        comments: this.form.comments || "",
      };
      const fileLabel = this.form.file || String(id);
      this.saving = true;
      this.$axios
        .put("rtsp/" + id, payload)
        .then(() => {
          this.editVisible = false;
          this.tag = "";
          this.tags = [];
          this.$message.success(this.$t('video.updated', [fileLabel]));
          this.refreshCurrent();
        })
        .catch((error) => {
          this.$message.error(errorMessage(error, this.$t('video.updateError')));
        })
        .then(() => {
          this.saving = false;
        });
    },
    search(val) {
      this.last_action = "search";
      this.loading = true;
      this.page = Math.max(1, Number(val) || 1);
      this.$axios
        .get("search", { params: { q: this.$store.state.search_value, page: this.page } })
        .then((res) => {
          const body = res.data || {};
          const d = body.data !== undefined && body.data !== null ? body.data : body;
          this.videos = (d && d.items) || [];
          this.total = (d && d.total) || 0;
          this.loading = false;
          this.syncAfterLoad();
        })
        .catch((error) => {
          this.loading = false;
          this.$message.error(errorMessage(error, this.$t('video.searchError')));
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

.table-toolbar {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  margin: 2px 0 10px;
}
.selected-note {
  font-size: 12px;
  color: var(--sf-text-secondary);
}
.dropdown {
  margin: 0;
}
.dropbtn {
  border-radius: 5px;
}
.dropbtn i {
  margin-left: 2px;
}
.rtsp-text {
  font-family: var(--sf-font-mono);
  font-size: 12px;
  color: var(--sf-text);
}
.copy-btn {
  border: 1px solid var(--sf-border);
  background: var(--sf-surface-2);
  color: var(--sf-accent-text);
  border-radius: var(--sf-radius);
  width: 26px;
  height: 26px;
  margin-left: 6px;
  cursor: pointer;
  vertical-align: middle;
}
.copy-btn:hover {
  border-color: var(--sf-border-strong);
}
.action-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  margin-right: 4px;
  color: var(--sf-text-secondary);
}
.action-icon:hover {
  background: var(--sf-surface-2);
  color: var(--sf-accent-text);
}
.action-icon.danger {
  color: var(--sf-danger);
}
.action-icon.danger:hover {
  color: var(--sf-danger);
}
.file-name-cell {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
}
.table-empty {
  padding: 24px 0;
  color: var(--sf-text-secondary);
  font-size: 13px;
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

.mobile-view {
  display: none;
}

@media (max-width: 640px) {
  .table-container {
    overflow-x: visible;
  }
  .desktop-toolbar,
  .table-container > .el-table {
    display: none !important;
  }
  .mobile-view {
    display: block;
  }
  .mobile-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 12px;
    flex-wrap: wrap;
  }
  .mobile-select-all {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    color: var(--sf-text-secondary);
    cursor: pointer;
  }
  .mobile-batch {
    display: flex;
    gap: 6px;
  }
  .mobile-empty {
    padding: 24px 12px;
    text-align: center;
    color: var(--sf-text-secondary);
    font-size: 13px;
    border: 1px solid var(--sf-border);
    border-radius: var(--sf-radius-lg);
  }
  .media-card {
    background: var(--sf-surface);
    border: 1px solid var(--sf-border);
    border-radius: var(--sf-radius-lg);
    padding: 12px 14px;
    margin-bottom: 10px;
  }
  .media-card-head {
    display: flex;
    align-items: flex-start;
    gap: 6px;
    flex-wrap: wrap;
  }
  .media-card-title {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    flex: 1 1 100%;
    min-width: 0;
    font-size: 14px;
    font-weight: 600;
    color: var(--sf-ink);
    cursor: pointer;
  }
  .media-card-title input {
    margin-top: 2px;
    flex: none;
  }
  .media-card-title span {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .media-card-rtsp {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-top: 8px;
    min-width: 0;
  }
  .media-card-label {
    flex: none;
    font-size: 11px;
    font-weight: 600;
    color: var(--sf-text-secondary);
    letter-spacing: 0.03em;
  }
  .media-card-url {
    flex: 1 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-family: var(--sf-font-mono);
    font-size: 12px;
    color: var(--sf-text);
  }
  .media-card-copy {
    flex: none;
    border: 1px solid var(--sf-border);
    background: var(--sf-surface-2);
    color: var(--sf-accent-text);
    border-radius: var(--sf-radius);
    width: 28px;
    height: 28px;
    cursor: pointer;
  }
  .media-card-tags {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    margin-top: 8px;
  }
  .media-card-actions {
    display: flex;
    gap: 8px;
    margin-top: 10px;
    padding-top: 10px;
    border-top: 1px solid var(--sf-border);
  }
  .media-card-btn {
    border: 1px solid var(--sf-border);
    background: var(--sf-surface);
    color: var(--sf-text);
    border-radius: var(--sf-radius);
    padding: 5px 10px;
    font-size: 12px;
    cursor: pointer;
  }
  .media-card-btn.danger {
    color: var(--sf-danger);
    border-color: var(--sf-border);
  }
  .media-card-preview {
    margin-top: 10px;
    padding-top: 10px;
    border-top: 1px solid var(--sf-border);
  }
  .media-card-video {
    width: 100%;
    max-height: 220px;
    border-radius: var(--sf-radius);
    background: #000;
  }
  .media-card-meta {
    margin: 10px 0 0;
    font-size: 12px;
  }
  .media-card-meta > div {
    display: flex;
    gap: 10px;
    padding: 4px 0;
    border-bottom: 1px solid var(--sf-border);
  }
  .media-card-meta dt {
    flex: none;
    width: 76px;
    color: var(--sf-text-secondary);
  }
  .media-card-meta dd {
    margin: 0;
    min-width: 0;
    overflow-wrap: anywhere;
    color: var(--sf-text);
  }
}
</style>
