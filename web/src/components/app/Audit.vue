<template>
  <div class="audit-page">
    <div class="page-head">
      <div>
        <h3 class="page-title">{{ $t('audit.title') }}</h3>
        <div class="muted">{{ $t('audit.subtitle') }}</div>
      </div>
      <div class="head-actions">
        <el-button size="small" :loading="loading" @click="load">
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
            size="small"
            clearable
            :placeholder="$t('audit.filters.actionPlaceholder')"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          ></el-input>
        </div>
        <div class="filter-field">
          <label class="filter-label">{{ $t('audit.filters.actor') }}</label>
          <el-input
            v-model="filters.actor"
            size="small"
            clearable
            :placeholder="$t('audit.filters.actorPlaceholder')"
            @keyup.enter="applyFilters"
            @clear="applyFilters"
          ></el-input>
        </div>
        <div class="filter-actions">
          <el-button size="small" type="primary" :loading="loading" @click="applyFilters">
            {{ $t('audit.filters.apply') }}
          </el-button>
          <el-button size="small" @click="resetFilters">{{ $t('audit.filters.reset') }}</el-button>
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
        <template #default="{ row }">
          <div class="detail-wrap">
            <div class="detail-title">{{ $t('audit.detailTitle') }}</div>
            <pre class="detail-json">{{ prettyDetail(row.detail) }}</pre>
          </div>
        </template>
      </el-table-column>
      <el-table-column :label="$t('audit.table.time')" width="172">
        <template #default="{ row }">
          <div>{{ formatDate(row.created_at) }}</div>
          <div class="muted small">{{ ago(row.created_at) }}</div>
        </template>
      </el-table-column>
      <el-table-column :label="$t('audit.table.actor')" width="112">
        <template #default="{ row }">
          <span>{{ row.actor || '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column :label="$t('audit.table.action')" min-width="150">
        <template #default="{ row }">
          <code class="action-code">{{ row.action || '—' }}</code>
        </template>
      </el-table-column>
      <el-table-column :label="$t('audit.table.target')" min-width="120">
        <template #default="{ row }">
          <span class="target">{{ row.target || '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column :label="$t('audit.table.result')" width="102">
        <template #default="{ row }">
          <el-tag v-if="row.result" :type="resultType(row.result)" size="small" effect="plain" :title="row.result">
            {{ resultLabel(row.result) }}
          </el-tag>
          <span v-else class="muted">—</span>
        </template>
      </el-table-column>
      <template #empty>
        <div v-if="!loadError" class="empty-state">
          <i class="fas fa-file-alt"></i>
          <div class="empty-title">{{ $t('audit.empty') }}</div>
          <div class="muted">{{ $t('audit.emptyHint') }}</div>
        </div>
      </template>
    </el-table>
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
      if (["fail", "failed", "failure", "error", "denied", "rejected"].indexOf(s) !== -1) return "danger";
      if (["warn", "warning", "blocked", "skipped", "throttled"].indexOf(s) !== -1) return "warning";
      return "info";
    },
    resultLabel(result) {
      const code = String(result || "").toLowerCase();
      const key = "audit.results." + code;
      return this.$te(key) ? this.$t(key) : String(result);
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
  color: var(--sf-text-secondary);
  font-size: 12px;
}
.small {
  font-size: 11px;
}
.mb {
  margin-bottom: 10px;
}
.filter-card {
  margin-bottom: 12px;
  border-radius: 10px;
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
  color: var(--sf-text-secondary);
  font-weight: 500;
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
  background: var(--sf-surface-2);
  border: 1px solid var(--sf-border);
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 12px;
  color: var(--sf-ink);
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
  font-weight: 500;
  color: var(--sf-text-secondary);
  margin-bottom: 6px;
}
.detail-json {
  margin: 0;
  padding: 10px;
  background: var(--sf-surface-2);
  border: 1px solid var(--sf-border);
  color: var(--sf-ink);
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.45;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 320px;
  overflow: auto;
}
.empty-state {
  text-align: center;
  color: var(--sf-text-secondary);
  padding: 36px 20px;
}
.empty-state i {
  font-size: 32px;
  color: var(--sf-border-strong);
}
.empty-title {
  font-size: 14px;
  font-weight: 500;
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
