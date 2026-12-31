<template>
  <div class="alerts-page">
    <div class="page-head">
      <div>
        <h3 class="page-title">{{ $t('alerts.title') }}</h3>
        <div class="muted">{{ $t('alerts.subtitle') }}</div>
      </div>
      <div class="head-actions">
        <el-button size="small" :loading="loading" @click="load()">
          {{ $t('common.refresh') }}
        </el-button>
      </div>
    </div>

    <el-alert
      v-if="loadError"
      type="error"
      :title="loadError"
      :closable="false"
      show-icon
      class="mb"
    />

    <el-alert
      v-if="observe"
      type="info"
      :title="$t('alerts.observe.title')"
      :description="observeText"
      :closable="false"
      show-icon
      class="mb"
    />

    <el-alert
      v-if="!isAdmin"
      type="info"
      :title="$t('alerts.readOnly')"
      :closable="false"
      show-icon
      class="mb"
    />

    <div class="summary-row">
      <div class="summary-tile tone-danger">
        <span class="tile-value">{{ summary.unhandled || 0 }}</span>
        <span class="tile-label">{{ $t('alerts.summary.unhandled') }}</span>
      </div>
      <div class="summary-tile tone-warning">
        <span class="tile-value">{{ summary.critical || 0 }}</span>
        <span class="tile-label">{{ $t('alerts.summary.critical') }}</span>
      </div>
      <div class="summary-tile tone-success">
        <span class="tile-value">{{ summary.handled || 0 }}</span>
        <span class="tile-label">{{ $t('alerts.summary.handled') }}</span>
      </div>
      <div class="summary-tile tone-muted">
        <span class="tile-value">{{ resolved.length }}</span>
        <span class="tile-label">{{ $t('alerts.summary.resolved') }}</span>
      </div>
    </div>

    <div class="filter-row">
      <el-radio-group v-model="filter" size="small">
        <el-radio-button value="open">
          {{ $t('alerts.filters.open') }} ({{ summary.active || 0 }})
        </el-radio-button>
        <el-radio-button value="unhandled">
          {{ $t('alerts.filters.unhandled') }} ({{ summary.unhandled || 0 }})
        </el-radio-button>
        <el-radio-button value="handled">
          {{ $t('alerts.filters.handled') }} ({{ summary.handled || 0 }})
        </el-radio-button>
        <el-radio-button value="resolved">
          {{ $t('alerts.filters.resolved') }} ({{ resolved.length }})
        </el-radio-button>
      </el-radio-group>
    </div>

    <div v-loading="loading && !loaded" class="alert-list">
      <div
        v-for="item in visibleAlerts"
        :key="item.id"
        class="alert-card"
        :class="['is-' + item.severity, 'status-' + item.status]"
      >
        <div class="alert-icon">
          <i :class="severityIcon(item.severity)"></i>
        </div>
        <div class="alert-main">
          <div class="alert-head">
            <span class="alert-title">{{ alertTitle(item) }}</span>
            <el-tag
              size="small"
              :type="item.severity === 'critical' ? 'danger' : 'warning'"
              effect="plain"
            >
              {{ $t('alerts.severity.' + item.severity) }}
            </el-tag>
            <el-tag size="small" :type="statusTagType(item.status)" effect="plain">
              {{ $t('alerts.status.' + item.status) }}
            </el-tag>
          </div>

          <div class="alert-desc">{{ alertDescription(item) }}</div>

          <div class="alert-meta">
            <span>{{ $t('alerts.meta.firstSeen') }}: {{ formatDate(item.first_seen_at) }}</span>
            <span>{{ $t('alerts.meta.lastSeen') }}: {{ ago(item.last_seen_at) }}</span>
            <span v-if="item.acked_at">
              {{ $t('alerts.meta.handledBy', [item.acked_by || '—']) }} ·
              {{ formatDate(item.acked_at) }}
            </span>
            <span v-if="item.resolved_at">
              {{ $t('alerts.meta.resolvedAt') }}: {{ formatDate(item.resolved_at) }}
            </span>
          </div>

          <div v-if="item.ack_note" class="alert-note">
            <span class="note-label">{{ $t('alerts.meta.note') }}:</span>
            {{ item.ack_note }}
          </div>

          <div v-if="isAdmin && item.status !== 'resolved'" class="alert-actions">
            <el-button
              v-if="item.status === 'unhandled'"
              size="small"
              type="primary"
              :loading="busyId === item.id && busyAction === 'ack'"
              :disabled="busyId !== null"
              @click="promptAck(item)"
            >
              {{ $t('alerts.actions.markHandled') }}
            </el-button>
            <el-button
              v-else
              size="small"
              :loading="busyId === item.id && busyAction === 'unack'"
              :disabled="busyId !== null"
              @click="unack(item)"
            >
              {{ $t('alerts.actions.reopen') }}
            </el-button>
          </div>
        </div>
      </div>

      <div v-if="loaded && !visibleAlerts.length && !loadError" class="empty-state">
        <i class="fas fa-bell-slash"></i>
        <div class="empty-title">{{ $t(emptyKey) }}</div>
      </div>
    </div>
  </div>
</template>

<script>
import { ElMessage, ElMessageBox } from "element-plus";
import { errorMessage, formatAgo, formatDate, unwrap } from "../../utils/api";

export default {
  name: "Alerts",
  data() {
    return {
      open: [],
      resolved: [],
      summary: { active: 0, unhandled: 0, handled: 0, critical: 0 },
      admission: {},
      filter: "open",
      loading: false,
      loaded: false,
      loadError: "",
      busyId: null,
      busyAction: "",
      timer: null,
      inFlight: false,
    };
  },
  computed: {
    token() {
      return this.$store.state.token;
    },
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
    visibleAlerts() {
      if (this.filter === "resolved") return this.resolved;
      let rows = this.open;
      if (this.filter === "unhandled") rows = rows.filter((a) => a.status === "unhandled");
      else if (this.filter === "handled") rows = rows.filter((a) => a.status === "handled");
      return rows;
    },
    emptyKey() {
      if (this.filter === "resolved") return "alerts.empty.resolved";
      if (!this.open.length) return "alerts.empty.open";
      return "alerts.empty.none";
    },
    observe() {
      const adm = this.admission || {};
      return (
        adm.enforced === false &&
        Boolean(adm.would_block_starts || adm.would_block_scans || adm.would_block_new_streams)
      );
    },
    observeText() {
      const adm = this.admission || {};
      const parts = [];
      if (adm.would_block_starts) parts.push(this.$t("alerts.observe.wouldStarts"));
      if (adm.would_block_scans) parts.push(this.$t("alerts.observe.wouldScans"));
      if (adm.would_block_new_streams) parts.push(this.$t("alerts.observe.wouldNewStreams"));
      return this.$t("alerts.observe.desc", [parts.join(", ")]);
    },
  },
  watch: {
    token: {
      immediate: true,
      handler(value) {
        if (value) this.start();
        else this.stop();
      },
    },
  },
  created() {
    this.load();
  },
  mounted() {
    document.addEventListener("visibilitychange", this.onVisibility);
  },
  beforeUnmount() {
    this.stop();
    document.removeEventListener("visibilitychange", this.onVisibility);
  },
  methods: {
    formatDate,
    ago(value) {
      return formatAgo(value);
    },
    severityIcon(severity) {
      return severity === "critical" ? "fas fa-times-circle" : "fas fa-exclamation-triangle";
    },
    statusTagType(status) {
      if (status === "handled") return "success";
      if (status === "resolved") return "info";
      return "danger";
    },
    alertTitle(item) {
      const code = item.code || "unknown";
      if (code === "agent_offline" || code === "metrics_stale") {
        const key = "alerts.titles." + code;
        if (this.$te(key)) return this.$t(key);
      }
      const codeKey = "alerts.codes." + code;
      const label = this.$te(codeKey) ? this.$t(codeKey) : this.$t("alerts.titles.other", [String(code)]);
      const key = item.severity === "critical" ? "alerts.titles.critical" : "alerts.titles.warning";
      return this.$t(key, [label]);
    },
    alertDescription(item) {
      const code = item.code;
      const params = item.params || {};
      if (code === "agent_offline") return this.$t("alerts.desc.agentOffline");
      if (code === "metrics_stale") {
        const age = params.age_s;
        return typeof age === "number" && isFinite(age)
          ? this.$t("alerts.desc.metricsStale", [String(Math.round(age))])
          : this.$t("alerts.desc.metricsStaleNoAge");
      }
      if (code === "disk_reserve" && params.free_gb != null) {
        return this.$t("alerts.desc.diskReserve", [String(params.free_gb), String(params.min_free_gb)]);
      }
      if (typeof item.value_pct === "number" && isFinite(item.value_pct)) {
        const pct = Number(item.value_pct).toFixed(1);
        if (typeof item.threshold_pct === "number") {
          return this.$t("alerts.desc.currentWithThreshold", [pct, String(item.threshold_pct)]);
        }
        return this.$t("alerts.desc.currentOnly", [pct]);
      }
      return "";
    },
    setFilter(value) {
      this.filter = value;
    },
    start() {
      this.stop();
      if (!this.token) return;
      this.timer = setInterval(() => {
        if (!document.hidden && this.token && !this.inFlight) this.load(true);
      }, 5000);
    },
    stop() {
      if (this.timer) {
        clearInterval(this.timer);
        this.timer = null;
      }
    },
    onVisibility() {
      if (!document.hidden && this.token) this.load(true);
    },
    async load(silent = false) {
      if (this.inFlight) return;
      this.inFlight = true;
      if (!silent) this.loading = true;
      this.loadError = "";
      try {
        const res = await this.$axios.get("alerts");
        const d = unwrap(res.data || {});
        this.open = Array.isArray(d.open) ? d.open : [];
        this.resolved = Array.isArray(d.resolved) ? d.resolved : [];
        this.summary = d.summary || { active: 0, unhandled: 0, handled: 0, critical: 0 };
        this.admission = d.admission || {};
        this.loaded = true;
      } catch (error) {
        this.loadError = errorMessage(error, this.$t("alerts.loadError"));
      } finally {
        this.inFlight = false;
        if (!silent) this.loading = false;
      }
    },
    promptAck(item) {
      const noteTooLong = this.$t("apiErrors.note_too_long");
      ElMessageBox.prompt(this.$t("alerts.ackPrompt.message"), this.$t("alerts.ackPrompt.title"), {
        confirmButtonText: this.$t("alerts.ackPrompt.confirm"),
        cancelButtonText: this.$t("alerts.ackPrompt.cancel"),
        inputPlaceholder: this.$t("alerts.ackPrompt.placeholder"),
        inputType: "textarea",
        inputValidator: (value) => !value || String(value).length <= 500 || noteTooLong,
        distinguishCancelAndClose: true,
      })
        .then(({ value }) => this.doAck(item, value || ""))
        .catch(() => {});
    },
    async doAck(item, note) {
      this.busyId = item.id;
      this.busyAction = "ack";
      try {
        await this.$axios.post(`alerts/${item.id}/ack`, { note });
        ElMessage.success(this.$t("alerts.ackDone"));
        await this.load(true);
        this.$store.dispatch("fetchStats").catch(() => {});
      } catch (error) {
        ElMessage.error(errorMessage(error, this.$t("alerts.ackFailed")));
        await this.load(true);
      } finally {
        this.busyId = null;
        this.busyAction = "";
      }
    },
    async unack(item) {
      this.busyId = item.id;
      this.busyAction = "unack";
      try {
        await this.$axios.post(`alerts/${item.id}/unack`, {});
        ElMessage.success(this.$t("alerts.unackDone"));
        await this.load(true);
        this.$store.dispatch("fetchStats").catch(() => {});
      } catch (error) {
        ElMessage.error(errorMessage(error, this.$t("alerts.unackFailed")));
        await this.load(true);
      } finally {
        this.busyId = null;
        this.busyAction = "";
      }
    },
  },
};
</script>

<style scoped>
.alerts-page {
  width: 100%;
  padding-bottom: 24px;
}
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}
.page-title {
  margin: 0 0 4px 0;
}
.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.muted {
  color: var(--sf-text-secondary);
  font-size: 12px;
}
.mb {
  margin-bottom: 10px;
}
.summary-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
.summary-tile {
  background: var(--sf-surface);
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius-lg);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  box-shadow: none;
}
.tile-value {
  font-size: 24px;
  font-weight: 500;
  line-height: 1.1;
  letter-spacing: -0.022em;
  color: var(--sf-ink);
}
.tile-label {
  font-size: 12px;
  color: var(--sf-text-secondary);
}
.tone-danger .tile-value {
  color: var(--sf-danger);
}
.tone-warning .tile-value {
  color: var(--sf-warning);
}
.tone-success .tile-value {
  color: var(--sf-success);
}
.tone-muted .tile-value {
  color: var(--sf-text-secondary);
}
.filter-row {
  margin-bottom: 14px;
  overflow-x: auto;
}
.filter-row :deep(.el-radio-group) {
  flex-wrap: nowrap;
}
.alert-list {
  min-height: 120px;
}
.alert-card {
  display: flex;
  gap: 14px;
  background: var(--sf-surface);
  border: 1px solid var(--sf-border);
  border-left-width: 3px;
  border-radius: var(--sf-radius-lg);
  padding: 14px 16px;
  margin-bottom: 10px;
  box-shadow: none;
}
.alert-card.is-warning {
  border-left-color: var(--sf-warning);
}
.alert-card.is-critical {
  border-left-color: var(--sf-danger);
}
.alert-card.status-handled {
  background: var(--sf-surface-2);
}
.alert-card.status-resolved {
  background: var(--sf-surface-2);
  border-left-color: var(--sf-border-strong);
}
.alert-icon {
  flex: 0 0 auto;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
}
.is-warning .alert-icon {
  background: rgba(217, 119, 6, 0.08);
  color: #b45309;
}
.is-critical .alert-icon {
  background: rgba(220, 38, 38, 0.08);
  color: #b91c1c;
}
.status-resolved .alert-icon {
  background: rgba(29, 36, 47, 0.04);
  color: var(--sf-fog);
}
.alert-main {
  flex: 1 1 auto;
  min-width: 0;
}
.alert-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}
.alert-title {
  font-size: 14px;
  font-weight: 500;
  color: var(--sf-ink);
}
.alert-desc {
  font-size: 13px;
  color: var(--sf-ink);
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.alert-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin-top: 8px;
  font-size: 12px;
  color: var(--sf-fog);
}
.alert-note {
  margin-top: 8px;
  padding: 8px 10px;
  background: var(--sf-surface-2);
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius);
  font-size: 12px;
  color: var(--sf-ink);
  overflow-wrap: anywhere;
}
.note-label {
  font-weight: 500;
  color: var(--sf-fog);
}
.alert-actions {
  margin-top: 10px;
  display: flex;
  gap: 8px;
}
.empty-state {
  text-align: center;
  color: var(--sf-fog);
  padding: 40px 20px;
}
.empty-state i {
  font-size: 32px;
  color: var(--sf-border-strong);
}
.empty-title {
  font-size: 14px;
  margin-top: 10px;
}
@media (max-width: 700px) {
  .summary-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }
  .summary-tile {
    padding: 12px;
  }
  .tile-value {
    font-size: 21px;
  }
  .alert-card {
    padding: 12px;
    gap: 10px;
  }
}
</style>
