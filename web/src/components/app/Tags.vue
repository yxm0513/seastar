<template>
  <div class="md-container tags-page">
    <div class="page-head">
      <div>
        <h3 class="page-title">{{ $t('tags.title') }}</h3>
        <div class="muted">{{ $t('tags.subtitle') }}</div>
      </div>
      <el-button size="small" :loading="loading" @click="getTags">{{ $t('common.refresh') }}</el-button>
    </div>
    <el-alert
      v-if="loadError"
      type="error"
      :title="loadError"
      :closable="false"
      show-icon
      class="mb"
    />
    <el-table
      :data="pagedTags"
      v-loading="loading"
      :row-key="getRowKeys"
      :expand-row-keys="expands"
      @expand-change="expandSelect"
      stripe
    >
      <el-table-column type="expand">
        <template #default="props">
          <el-row :gutter="16">
            <el-col :xs="24" :sm="10">
              <ul class="rtsp-list">
                <li
                  v-for="item in props.row.obj"
                  :key="item.id"
                  class="selector"
                  :class="{ 'is-active': detailItem && detailItem.id === item.id }"
                  role="button"
                  tabindex="0"
                  @click="getDetail(item)"
                  @keyup.enter="getDetail(item)"
                >
                  <span class="selector-main">
                    <template v-if="item.rtsp">
                      <span class="selector-rtsp" :title="item.rtsp">{{ item.rtsp }}</span>
                      <el-tag v-if="item.state === 'missing'" size="small" type="warning" effect="plain" class="icon-gap">{{ $t('video.missing') }}</el-tag>
                    </template>
                    <template v-else>
                      <el-tag size="small" type="info" effect="plain">{{ $t('video.pending') }}</el-tag>
                      <span class="muted"> #{{ item.id }} {{ item.file }}</span>
                    </template>
                  </span>
                  <i class="fas fa-chevron-right selector-arrow"></i>
                </li>
                <li v-if="!props.row.obj || !props.row.obj.length" class="muted">
                  {{ $t('tags.noStreams') }}
                </li>
              </ul>
            </el-col>
            <el-col :xs="24" :sm="14">
              <div v-if="detailItem" class="detail-pane">
                <img
                  v-if="detailThumb"
                  :src="detailThumb"
                  class="detail-thumb"
                  alt="thumbnail"
                />
                <p><b>{{ $t('video.scanId') }}:</b> {{ detailItem.scan_id }}</p>
                <p><b>{{ $t('video.addedTime') }}:</b> {{ formatDate(detailItem.date_added) }}</p>
                <p><b>{{ $t('video.engineConfig') }}:</b> {{ detailItem.ff_conf || '—' }}</p>
                <p><b>{{ $t('video.path') }}:</b> {{ detailItem.path }}</p>
                <p><b>{{ $t('video.file') }}:</b> {{ detailItem.file }}</p>
                <p><b>{{ $t('video.comments') }}:</b> {{ detailItem.comments || '—' }}</p>
                <pre class="detail-info">{{ detailItem.info || '—' }}</pre>
              </div>
              <div v-else class="muted detail-pane detail-empty">
                {{ $t('tags.selectHint') }}
              </div>
            </el-col>
          </el-row>
        </template>
      </el-table-column>
      <el-table-column prop="tags" :label="$t('tags.title')" sortable>
        <template #default="props">
          <el-tag effect="plain">{{ props.row.tags }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="count" :label="$t('数量')" sortable width="120"></el-table-column>
      <template #empty>
        <div class="empty-state">{{ $t('tags.empty') }}</div>
      </template>
    </el-table>
    <div v-if="total > pageSize" class="pagination-wrap">
      <el-pagination
        background
        layout="prev, pager, next"
        @current-change="handleCurrentChange"
        :page-size="pageSize"
        :current-page="page"
        :total="total"
      ></el-pagination>
    </div>
  </div>
</template>

<script>
import { encodePath, errorMessage, formatDate, mediaUrl } from "../../utils/api";

export default {
  name: "Tags",
  data() {
    return {
      tags: [],
      loading: true,
      loadError: "",
      expands: [],
      activeTag: "",
      pageSize: 20,
      page: 1,
      detailItem: null,
    };
  },
  computed: {
    total() {
      return this.tags.length;
    },
    pagedTags() {
      const start = (this.page - 1) * this.pageSize;
      const end = this.page * this.pageSize;
      return this.tags.slice(start, end);
    },
    detailThumb() {
      const item = this.detailItem;
      if (!item || !item.thumbnail) return "";
      return mediaUrl("/thumbnail/" + encodePath(item.thumbnail));
    },
  },
  methods: {
    formatDate,
    getRowKeys(row) {
      return row.tags;
    },
    expandSelect(row, expandedRows) {
      const rows = Array.isArray(expandedRows) ? expandedRows : [];
      const open = rows.some((r) => r.tags === row.tags);
      this.expands = open ? [row.tags] : [];
      if (!open) {
        this.activeTag = "";
        this.detailItem = null;
        return;
      }
      if (this.activeTag !== row.tags) {
        this.activeTag = row.tags;
        this.detailItem = null;
      }
    },
    getDetail(item) {
      this.detailItem = item;
    },
    handleCurrentChange(val) {
      this.page = val;
      this.expands = [];
      this.activeTag = "";
      this.detailItem = null;
    },
    getTags() {
      this.loading = true;
      this.loadError = "";
      this.$axios
        .get("tags")
        .then((res) => {
          const body = res.data || {};
          const d = body.data !== undefined ? body.data : body;
          this.tags = Array.isArray(d) ? d : [];
          if (this.page > 1 && (this.page - 1) * this.pageSize >= this.tags.length) {
            this.page = 1;
          }
          if (!this.tags.some((row) => row.tags === this.activeTag)) {
            this.activeTag = "";
            this.expands = [];
            this.detailItem = null;
          }
        })
        .catch((error) => {
          this.loadError = errorMessage(error, this.$t('tags.loadError'));
        })
        .then(() => {
          this.loading = false;
        });
    },
  },
  created() {
    this.getTags();
  },
};
</script>

<style scoped>
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.page-title {
  margin: 0 0 4px 0;
}
.mb {
  margin-bottom: 10px;
}
.muted {
  color: var(--sf-text-secondary);
  font-size: 12px;
}
.icon-gap {
  margin-left: 8px;
}
.rtsp-list {
  list-style-type: none;
  padding-left: 0;
  margin: 0;
}
.selector {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 6px;
  cursor: pointer;
  word-break: break-all;
  font-size: 13px;
  color: var(--sf-text);
  transition: background 0.12s ease;
}
.selector + .selector {
  margin-top: 2px;
}
.selector:hover {
  background: var(--sf-surface-2);
}
.selector.is-active {
  background: var(--sf-surface-2);
  box-shadow: inset 2px 0 0 var(--sf-accent-text);
}
.selector-main {
  min-width: 0;
  flex: 1 1 auto;
}
.selector-rtsp {
  font-family: var(--sf-font-mono);
  font-size: 12px;
}
.selector-arrow {
  flex: none;
  font-size: 10px;
  color: var(--sf-fog);
}
.detail-pane {
  padding-left: 10px;
  font-size: 13px;
}
.detail-empty {
  padding-top: 8px;
}
.detail-pane p {
  margin: 4px 0;
  overflow-wrap: anywhere;
}
.detail-thumb {
  max-width: 180px;
  max-height: 180px;
  display: block;
  margin-bottom: 8px;
  border-radius: 4px;
}
.detail-info {
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 260px;
  overflow: auto;
  background: var(--sf-surface-2);
  padding: 8px;
  border-radius: 4px;
  font-size: 12px;
}
.pagination-wrap {
  display: flex;
  justify-content: center;
  margin: 20px 0 10px;
}
.empty-state {
  text-align: center;
  color: var(--sf-text-secondary);
  padding: 24px;
  font-size: 13px;
}
@media (max-width: 640px) {
  .detail-pane {
    padding-left: 0;
    margin-top: 12px;
    padding-top: 12px;
    border-top: 1px solid var(--sf-border);
  }
  .detail-empty {
    padding-top: 8px;
  }
}
</style>
