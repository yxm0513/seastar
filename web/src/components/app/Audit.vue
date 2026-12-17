<template>
  <div class="audit-page">
    <div class="page-head">
      <div>
        <h3 class="page-title">{{ $t('audit.title') }}</h3>
        <div class="muted">{{ $t('audit.subtitle') }}</div>
      </div>
      <div class="head-actions">
        <el-button size="mini" icon="el-icon-refresh" :loading="loading" @click="load">
          {{ $t('common.refresh') }}
        </el-button>
      </div>
    </div>

    <el-card class="filter-card" shadow="never">
      <div class="filters">
        <div class="filter-field">
          <label class="filter-label">{{ $t('audit.filters.action') }}</label>
          <el-input
            v-model="filters.action"
            size="mini"
            clearable
            :placeholder="$t('audit.filters.actionPlaceholder')"
            @keyup.enter.native="applyFilters"
            @clear="applyFilters"
          ></el-input>
        </div>
        <div class="filter-field">
          <label class="filter-label">{{ $t('audit.filters.actor') }}</label>
          <el-input
            v-model="filters.actor"
            size="mini"
            clearable
            :placeholder="$t('audit.filters.actorPlaceholder')"
            @keyup.enter.native="applyFilters"
            @clear="applyFilters"
          ></el-input>
        </div>
        <div class="filter-actions">
          <el-button size="mini" type="primary" icon="el-icon-search" :loading="loading" @click="applyFilters">
            {{ $t('audit.filters.apply') }}
          </el-button>
          <el-button size="mini" @click="resetFilters">{{ $t('audit.filters.reset') }}</el-button>
        </div>
      </div>
    </el-card>

    <el-alert
      v-if="loadError"
      type="error"
      :title="loadError"
      :closable="false"
      show-icon
      class="mb"
    >
    </el-alert>

    <div class="meta-line">
      <span class="muted">{{ $t('audit.limitNote', [String(limit), String(rows.length)]) }}</span>
    </div>

    <el-table
      :data="rows"
      v-loading="loading"
      row-key="id"
      stripe
      class="audit-table"
    >
      <el-table-column type="expand">
        <template slot-scope="{ row }">
          <div class="detail-wrap">
            <div class="detail-title">{{ $t('audit.detailTitle') }}</div>
            <pre class="detail-json">{{ prettyDetail(row.detail) }}</pre>
          </div>
        </template>
      </el-table-column>
      <el-table-column :label="$t('audit.table.time')" width="190">
        <template slot-scope="{ row }">
          <div>{{ formatDate(row.created_at) }}</div>
          <div class="muted small">{{ ago(row.created_at) }}</div>
        </template>
      </el-table-column>
      <el-table-column :label="$t('audit.table.actor')" width="130">
        <template slot-scope="{ row }">
          <span>{{ row.actor || '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column :label="$t('audit.table.action')" min-width="170">
        <template slot-scope="{ row }">
          <code class="action-code">{{ row.action || '—' }}</code>
        </template>
      </el-table-column>
      <el-table-column :label="$t('audit.table.target')" min-width="140">
        <template slot-scope="{ row }">
          <span class="target">{{ row.target || '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column :label="$t('audit.table.result')" width="110">
        <template slot-scope="{ row }">
          <el-tag v-if="row.result" :type="resultType(row.result)" size="mini" effect="plain">
            {{ row.result }}
          </el-tag>
          <span v-else class="muted">—</span>
        </template>
      </el-table-column>
    </el-table>

    <div v-if="!loading && !rows.length && !loadError" class="empty-state">
      <i class="el-icon-document"></i>
      <div class="empty-title">{{ $t('audit.empty') }}</div>
      <div class="muted">{{ $t('audit.emptyHint') }}</div>
    </div>
  </div>
</template>

<script>
import { errorMessage, formatAgo, formatDate, unwrap } from "../../utils/api";

export default {
  name: "Audit",
  data() {
    return {
      rows: [],
      loading: false,
      loadError: "",
      limit: 100,
      filters: { action: "", actor: "" },
      applied: { action: "", actor: "" },
    };
  },
  created() {
    this.load();
  },
  methods: {
    formatDate,
    ago(value) {
      return formatAgo(value);
    },
    resultType(result) {
      const s = String(result || "").toLowerCase();
      if (["ok", "success", "allowed", "completed", "done"].indexOf(s) !== -1) return "success";
      if (["fail", "failed", "error", "denied", "rejected"].indexOf(s) !== -1) return "danger";
      if (["warn", "warning", "blocked", "skipped"].indexOf(s) !== -1) return "warning";
      return "info";
    },
    prettyDetail(detail) {
      if (detail === null || detail === undefined || detail === "") return "—";
      if (typeof detail === "object") {
        try {
          return JSON.stringify(detail, null, 2);
        } catch (e) {
          return String(detail);
        }
      }
      if (typeof detail === "string") {
        const s = detail.trim();
        if (!s) return "—";
        try {
          return JSON.stringify(JSON.parse(s), null, 2);
        } catch (e) {
          return detail;
        }
      }
      return String(detail);
    },
    applyFilters() {
      this.applied = {
        action: String(this.filters.action || "").trim(),
        actor: String(this.filters.actor || "").trim(),
      };
      this.load();
    },
    resetFilters() {
      this.filters = { action: "", actor: "" };
      this.applied = { action: "", actor: "" };
      this.load();
    },
    load() {
      if (this.loading) return;
      this.loading = true;
      this.loadError = "";
      const params = { limit: this.limit };
      if (this.applied.action) params.action = this.applied.action;
      if (this.applied.actor) params.actor = this.applied.actor;
      this.$axios
        .get("audit", { params: params })
        .then((res) => {
          const d = unwrap(res.data || {});
          const rows = Array.isArray(d) ? d : (Array.isArray(d.items) ? d.items : []);
          this.rows = rows.slice(0, this.limit);
        })
        .catch((error) => {
          this.loadError = errorMessage(error, this.$t('audit.loadError'));
        })
        .then(() => {
          this.loading = false;
        });
    },
  },
};
</script>

<style scoped>
.audit-page {
  width: 100%;
  padding-bottom: 24px;
}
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
.muted {
  color: #909399;
  font-size: 12px;
}
.small {
  font-size: 11px;
}
.mb {
  margin-bottom: 10px;
}
.filter-card {
  margin-bottom: 10px;
  border-radius: 8px;
}
.filter-card >>> .el-card__body {
  padding: 12px;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 10px 14px;
}
.filter-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex: 1 1 200px;
  min-width: 160px;
  max-width: 320px;
}
.filter-label {
  font-size: 12px;
  color: #606266;
  font-weight: 600;
}
.filter-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  padding-bottom: 1px;
}
.meta-line {
  margin: 0 0 8px 2px;
}
.action-code {
  background: #f5f7fa;
  padding: 1px 5px;
  border-radius: 3px;
  font-size: 12px;
  color: #303133;
  word-break: break-all;
}
.target {
  word-break: break-all;
}
.detail-wrap {
  padding: 6px 16px 12px;
}
.detail-title {
  font-size: 12px;
  font-weight: 600;
  color: #606266;
  margin-bottom: 6px;
}
.detail-json {
  margin: 0;
  padding: 10px;
  background: #1e1e1e;
  color: #e6e6e6;
  border-radius: 6px;
  font-size: 12px;
  line-height: 1.45;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 320px;
  overflow: auto;
}
.empty-state {
  text-align: center;
  color: #606266;
  padding: 40px 20px;
}
.empty-state i {
  font-size: 36px;
  color: #c0c4cc;
}
.empty-title {
  font-size: 15px;
  margin: 8px 0 4px;
}
@media (max-width: 600px) {
  .filter-field {
    max-width: none;
    flex-basis: 100%;
  }
  .filter-actions {
    width: 100%;
  }
}
</style>
