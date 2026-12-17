<template>
  <div>
    <Stat></Stat>
    <div class="md-container">
      <div class="page-head">
        <h3 class="page-title">{{$t('标签')}}</h3>
        <el-button size="mini" icon="el-icon-refresh" :loading="loading" @click="getTags">{{ $t('common.refresh') }}</el-button>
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
          <template slot-scope="props">
            <el-row :gutter="16">
              <el-col :span="10">
                <ul class="rtsp-list">
                  <li
                    v-for="item in props.row.obj"
                    :key="item.id"
                    class="selector"
                  >
                    <span @click="getDetail(item)">
                      <template v-if="item.rtsp">
                        {{ item.rtsp }}
                        <el-tag v-if="item.state === 'missing'" size="mini" type="warning" effect="plain" class="icon-gap">{{ $t('video.missing') }}</el-tag>
                      </template>
                      <template v-else>
                        <el-tag size="mini" type="info" effect="plain">{{ $t('video.pending') }}</el-tag>
                        <span class="muted"> #{{ item.id }} {{ item.file }}</span>
                      </template>
                      <i class="el-icon-info icon-gap"></i>
                    </span>
                    <el-divider></el-divider>
                  </li>
                  <li v-if="!props.row.obj || !props.row.obj.length" class="muted">
                    {{ $t('tags.noStreams') }}
                  </li>
                </ul>
              </el-col>
              <el-col :span="14">
                <div v-if="detailItem" class="detail-pane">
                  <img
                    v-if="detailThumb"
                    :src="detailThumb"
                    class="detail-thumb"
                    alt="thumbnail"
                  />
                  <p><b>{{ $t('video.scanId') }}:</b> {{ detailItem.scan_id }}</p>
                  <p><b>{{ $t('video.addedTime') }}:</b> {{ detailItem.date_added }}</p>
                  <p><b>{{ $t('video.engineConfig') }}:</b> {{ detailItem.ff_conf || '—' }}</p>
                  <p><b>{{ $t('video.path') }}:</b> {{ detailItem.path }}</p>
                  <p><b>{{ $t('video.file') }}:</b> {{ detailItem.file }}</p>
                  <p><b>{{ $t('video.comments') }}:</b> {{ detailItem.comments || '—' }}</p>
                  <pre class="detail-info">{{ detailItem.info || '—' }}</pre>
                </div>
                <div v-else class="muted detail-pane">
                  {{ $t('tags.selectHint') }}
                </div>
              </el-col>
            </el-row>
          </template>
        </el-table-column>
        <el-table-column :label="$t('标签')" sortable>
          <template slot-scope="props">
            <el-tag>{{ props.row.tags }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="count" :label="$t('数量')" sortable></el-table-column>
      </el-table>
      <div v-if="!loading && !tags.length && !loadError" class="empty-state">
        {{ $t('tags.empty') }}
      </div>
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
  </div>
</template>

<script>
import Stat from "components/app/Stat.vue";
import { encodePath, errorMessage, mediaUrl } from "../../utils/api";

export default {
  name: "Tags",
  components: {
    Stat,
  },
  data() {
    return {
      tags: [],
      loading: true,
      loadError: "",
      expands: [],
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
    getRowKeys(row) {
      return row.tags;
    },
    expandSelect(row, expandedRows) {
      const rows = Array.isArray(expandedRows) ? expandedRows : [];
      const open = rows.some((r) => r.tags === row.tags);
      this.expands = open ? [row.tags] : [];
      if (!open) this.detailItem = null;
    },
    getDetail(item) {
      this.detailItem = item;
    },
    handleCurrentChange(val) {
      this.page = val;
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
  align-items: center;
  margin-bottom: 10px;
}
.page-title {
  margin: 0;
}
.mb {
  margin-bottom: 10px;
}
.muted {
  color: #909399;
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
  cursor: pointer;
  word-break: break-all;
}
.detail-pane {
  padding-left: 10px;
  font-size: 13px;
}
.detail-pane p {
  margin: 4px 0;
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
  background: #f5f7fa;
  padding: 8px;
  border-radius: 4px;
  font-size: 12px;
}
.pagination-wrap {
  display: flex;
  justify-content: center;
  margin: 20px 0 30px;
}
.empty-state {
  text-align: center;
  color: #909399;
  padding: 24px;
}
</style>
