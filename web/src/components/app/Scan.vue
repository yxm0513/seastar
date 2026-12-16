<template>
  <div class="scan-page">
    <div class="page-head">
      <div>
        <h3 class="page-title">Scan</h3>
        <div class="muted">
          Scans index the video root, create pending streams and let the agent assign them to engine instances. Only one scan runs at a time.
        </div>
      </div>
      <div class="head-actions">
        <el-tooltip :content="actionHint" placement="top" :disabled="!actionHint">
          <span>
            <el-button
              :type="hasActive ? 'warning' : 'primary'"
              :icon="hasActive ? 'el-icon-switch-button' : 'el-icon-video-play'"
              :loading="busy"
              :disabled="actionDisabled"
              @click="onPrimary"
            >{{ primaryLabel }}</el-button>
          </span>
        </el-tooltip>
        <el-button size="mini" icon="el-icon-refresh" :loading="loading" @click="load(true)">Refresh</el-button>
      </div>
    </div>

    <el-alert
      v-if="!isAdmin"
      type="info"
      title="Read-only: admin permission is required to start or stop scans."
      :closable="false"
      show-icon
      class="mb"
    />
    <el-alert
      v-if="loadError"
      type="error"
      :title="loadError"
      :closable="false"
      show-icon
      class="mb"
    />
    <el-alert
      v-if="scanBlocked && !hasActive"
      type="warning"
      title="Resource admission currently blocks scans. Starting may be refused by the server, or the scan may pause at a file boundary until resources recover."
      :closable="false"
      show-icon
      class="mb"
    />

    <div v-if="hasActive" class="active-panel">
      <div class="active-head">
        <span class="active-title">{{ activeTitle }}</span>
        <el-tag :type="stateTagType(active)" size="mini">{{ stateLabel(active) }}</el-tag>
      </div>
      <el-progress
        :percentage="pctOf(active)"
        :stroke-width="8"
        :show-text="false"
        :status="progressStatus(active)"
      ></el-progress>
      <div v-if="active.paused_reason" class="muted small">
        Paused: {{ active.paused_reason }}. Cancel pauses when resources recover, or stop the scan below.
      </div>
      <div v-else class="muted small">
        Progress updates every couple of seconds while a scan is active.
      </div>
    </div>

    <el-table
      :data="scans"
      ref="scanTable"
      v-loading="loading"
      :row-key="getRowKeys"
      :expand-row-keys="expands"
      @expand-change="handleExpandChange"
      stripe
    >
      <el-table-column type="expand">
        <template slot-scope="scope">
          <div class="log-wrap">
            <h5>Scan log</h5>
            <div v-if="logLoading[scope.row.id]" class="muted">Loading log…</div>
            <div v-else-if="logErrors[scope.row.id]" class="row-error">
              Could not load the full log; showing the tail returned with the list.
              <el-button type="text" size="mini" @click="reloadLog(scope.row)">Retry</el-button>
            </div>
            <pre class="scan-log">{{ logText(scope.row) }}</pre>
          </div>
        </template>
      </el-table-column>
      <el-table-column prop="id" label="ID" width="70"></el-table-column>
      <el-table-column label="Progress" min-width="260">
        <template slot-scope="{ row }">
          <el-progress
            :percentage="pctOf(row)"
            :text-inside="true"
            :stroke-width="18"
            :status="progressStatus(row)"
          ></el-progress>
          <div class="muted small">{{ phaseText(row) }}</div>
        </template>
      </el-table-column>
      <el-table-column label="Files" width="100">
        <template slot-scope="{ row }">{{ filesText(row) }}</template>
      </el-table-column>
      <el-table-column label="Status" width="130">
        <template slot-scope="{ row }">
          <el-tag :type="stateTagType(row)" size="mini" effect="plain">{{ stateLabel(row) }}</el-tag>
          <div v-if="row.error" class="row-error" :title="row.error">{{ truncate(row.error, 48) }}</div>
          <div v-if="row.cancel_requested && stateOf(row) !== 'stopping' && stateOf(row) !== 'stopped'" class="muted small">cancel requested</div>
        </template>
      </el-table-column>
      <el-table-column label="Started" width="170">
        <template slot-scope="{ row }">
          <div>{{ formatDate(row.started_at) }}</div>
          <div class="muted small">
            <span v-if="row.started_at">{{ ago(row.started_at) }}</span>
            <span v-if="durationText(row)"> · took {{ durationText(row) }}</span>
          </div>
        </template>
      </el-table-column>
    </el-table>

    <div v-if="!loading && !scans.length && !loadError" class="empty-state">
      <i class="el-icon-folder-opened"></i>
      <div class="empty-title">No scans yet</div>
      <div class="muted">Start a scan to index the video root. New files appear as pending streams until the agent assigns them to an engine.</div>
    </div>
  </div>
</template>

<script>
import {
  clampPct,
  errorMessage,
  formatAgo,
  formatDate,
  toMs,
} from "../../utils/api";

const ACTIVE_STATES = ["queued", "running", "paused", "stopping"];

const STATE_TAG = {
  queued: "info",
  running: "warning",
  paused: "warning",
  stopping: "warning",
  success: "success",
  failed: "danger",
  stopped: "info",
};

const STATE_LABEL = {
  queued: "Queued",
  running: "Running",
  paused: "Paused",
  stopping: "Stopping…",
  success: "Success",
  failed: "Failed",
  stopped: "Stopped",
};

const PHASE_LABEL = {
  queued: "Queued",
  scanning: "Scanning files",
  scanning_files: "Scanning files",
  probing: "Probing files",
  building: "Building engine configs",
  building_configs: "Building engine configs",
  assigning: "Assigning streams",
  verifying: "Verifying database",
  finalizing: "Finalizing",
  done: "Done",
};

export default {
  name: "Scan",
  data() {
    return {
      scans: [],
      active: null,
      loading: true,
      inFlight: false,
      loadedOnce: false,
      busy: false,
      loadError: "",
      timer: null,
      expands: [],
      logs: {},
      logLoading: {},
      logErrors: {},
      mountedFlag: false,
    };
  },
  computed: {
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
    stats() {
      return this.$store.state.system.stats || {};
    },
    scanBlocked() {
      const admission = this.stats.admission || {};
      return !!admission.block_scans;
    },
    hasActive() {
      return !!this.active;
    },
    activeState() {
      return this.active ? this.stateOf(this.active) : "";
    },
    actionHint() {
      if (!this.isAdmin) return "Admin permission required to start or stop scans.";
      if (this.hasActive && this.activeState === "stopping") return "The scan is already stopping.";
      return "";
    },
    actionDisabled() {
      return (
        !this.isAdmin ||
        this.busy ||
        (this.hasActive && this.activeState === "stopping")
      );
    },
    primaryLabel() {
      if (this.busy) return this.hasActive ? "Stopping…" : "Starting…";
      if (this.hasActive) {
        return this.activeState === "stopping" ? "Stopping…" : "Stop scan";
      }
      return "Start scan";
    },
    activeTitle() {
      const s = this.active;
      if (!s) return "";
      const state = this.stateOf(s);
      const pct = Math.round(this.pctOf(s));
      const name =
        state === "queued"
          ? "queued"
          : state === "paused"
          ? "paused"
          : state === "stopping"
          ? "stopping"
          : "running";
      let title = "Scan #" + s.id + " is " + name + " at " + pct + "%";
      if (state === "running" || state === "paused") {
        title += " (" + this.phaseText(s) + ")";
      }
      return title + ".";
    },
  },
  created() {
    this.load(true);
    if (this.$store.state.token && !this.$store.state.system.stats) {
      this.$store.dispatch("fetchStats").catch(() => {});
    }
    this.schedule();
  },
  mounted() {
    this.mountedFlag = true;
    document.addEventListener("visibilitychange", this.onVisibility);
  },
  beforeDestroy() {
    this.mountedFlag = false;
    this.stopPolling();
    document.removeEventListener("visibilitychange", this.onVisibility);
  },
  methods: {
    formatDate,
    ago(value) {
      return formatAgo(value);
    },
    truncate(text, len) {
      const s = String(text == null ? "" : text);
      return s.length > len ? s.slice(0, len) + "…" : s;
    },
    getRowKeys(row) {
      return row.id;
    },
    stateOf(scan) {
      if (!scan) return "";
      if (scan.state) return scan.state;
      const st = scan.status;
      if (st === 1) return "success";
      if (st === -1) return "failed";
      if (st === 2) return "stopped";
      if (st === null || st === undefined) return "running";
      return "unknown";
    },
    isActiveState(state) {
      return ACTIVE_STATES.indexOf(state) !== -1;
    },
    stateTagType(scan) {
      return STATE_TAG[this.stateOf(scan)] || "info";
    },
    stateLabel(scan) {
      return STATE_LABEL[this.stateOf(scan)] || (this.stateOf(scan) || "Unknown");
    },
    pctOf(scan) {
      return clampPct(scan && scan.percentage);
    },
    progressStatus(scan) {
      const state = this.stateOf(scan);
      if (state === "success") return "success";
      if (state === "failed") return "exception";
      return undefined;
    },
    phaseText(scan) {
      if (!scan) return "";
      const state = this.stateOf(scan);
      if (state === "queued") return "Waiting for the agent worker";
      if (state === "stopping") return "Stopping…";
      if (scan.phase && PHASE_LABEL[scan.phase]) {
        if (state === "paused") return PHASE_LABEL[scan.phase] + " (paused)";
        return PHASE_LABEL[scan.phase];
      }
      if (scan.phase) return String(scan.phase).replace(/_/g, " ");
      const pct = this.pctOf(scan);
      let base;
      if (pct >= 100) base = "Done";
      else if (pct >= 80) base = "Verifying database";
      else if (pct >= 60) base = "Building engine configs";
      else base = "Scanning files";
      if (state === "paused") return base + " (paused)";
      if (state === "stopped") return base + " (stopped)";
      if (state === "failed") return base + " (failed)";
      return base;
    },
    filesText(scan) {
      if (!scan) return "—";
      const done = scan.processed_files;
      const total = scan.total_files;
      if (done === null || done === undefined) {
        return total === null || total === undefined ? "—" : "—/" + total;
      }
      return total === null || total === undefined ? String(done) : done + "/" + total;
    },
    durationText(scan) {
      if (!scan) return "";
      const a = toMs(scan.started_at);
      const b = toMs(scan.finished_at);
      if (a === null || b === null || b < a) return "";
      const secs = Math.round((b - a) / 1000);
      if (secs < 60) return secs + "s";
      const m = Math.floor(secs / 60);
      if (m < 60) return m + "m " + (secs % 60) + "s";
      return Math.floor(m / 60) + "h " + (m % 60) + "m";
    },
    // --- polling ------------------------------------------------------------
    stopPolling() {
      if (this.timer) {
        clearTimeout(this.timer);
        this.timer = null;
      }
    },
    schedule() {
      this.stopPolling();
      const delay = this.hasActive || this.busy ? 2000 : 5000;
      this.timer = setTimeout(async () => {
        if (this.mountedFlag && !document.hidden) {
          await this.load(false);
        }
        if (this.mountedFlag) this.schedule();
      }, delay);
    },
    onVisibility() {
      if (!document.hidden && this.mountedFlag) this.load(false);
    },
    deriveActive() {
      const found = (this.scans || []).find((s) =>
        this.isActiveState(this.stateOf(s))
      );
      return found || null;
    },
    async load(manual) {
      if (this.inFlight) return;
      this.inFlight = true;
      if (manual || !this.loadedOnce) this.loading = true;
      try {
        const scansRes = await this.$axios.get("scans");
        const scansBody = scansRes.data || {};
        const scansData =
          scansBody.data !== undefined ? scansBody.data : scansBody;
        let list = [];
        if (Array.isArray(scansData)) list = scansData;
        else if (scansData && Array.isArray(scansData.items)) list = scansData.items;
        else if (scansData && Array.isArray(scansData.scans)) list = scansData.scans;

        let activeApi;
        try {
          const activeRes = await this.$axios.get("scans/active");
          const ab = activeRes.data || {};
          const ad = ab.data !== undefined ? ab.data : ab;
          if (ad && typeof ad === "object" && ad.active !== undefined) {
            activeApi = ad.active || null;
          } else if (ad && typeof ad === "object" && !Array.isArray(ad)) {
            activeApi = ad.id !== undefined || ad.state !== undefined ? ad : null;
          } else {
            activeApi = null;
          }
        } catch (e) {
          activeApi = undefined;
        }

        this.scans = list;
        const derived = this.deriveActive();
        // Trust the authoritative active endpoint when it answered; fall back
        // to the list only if the active call failed.
        this.active =
          activeApi === undefined ? derived : activeApi || derived || null;
        if (this.active && this.active.id !== undefined) {
          // Keep the active row's percentage fresh from whichever copy is newer.
          const row = this.scans.find((s) => s.id === this.active.id);
          if (row && (row.state === "running" || row.state === "paused" || row.state === "queued" || row.state === "stopping")) {
            const rowPct = Number(row.percentage);
            const activePct = Number(this.active.percentage);
            if (isFinite(rowPct) && (!isFinite(activePct) || rowPct > activePct)) {
              this.active = Object.assign({}, this.active, {
                percentage: rowPct,
                phase: row.phase || this.active.phase,
              });
            }
          }
        }
        this.loadError = "";
        this.loadedOnce = true;
      } catch (error) {
        this.loadError =
          errorMessage(error, "Could not load scans.") +
          (this.scans.length ? "" : " Use Refresh to retry.");
      } finally {
        this.loading = false;
        this.inFlight = false;
      }
    },
    // --- actions ------------------------------------------------------------
    async onPrimary() {
      if (this.actionDisabled) return;
      if (this.hasActive) {
        await this.stopScan();
      } else {
        await this.startScan();
      }
    },
    async startScan() {
      if (this.busy) return;
      this.busy = true;
      try {
        await this.$axios.post("scans/start", {});
        this.$Message.success("Scan start requested.");
      } catch (error) {
        if (error && error.response && error.response.data && error.response.data.code === "scan_already_running") {
          this.$Message.info("A scan is already running.");
        } else {
          this.$Message.error(errorMessage(error, "Could not start the scan."));
        }
      } finally {
        this.busy = false;
        await this.load(false);
        this.schedule();
      }
    },
    async stopScan() {
      const scan = this.active || {};
      const pct = Math.round(this.pctOf(scan));
      const phase = this.phaseText(scan);
      let confirmed = false;
      try {
        await this.$confirm(
          "Stop scan #" + (scan.id != null ? scan.id : "?") + "? It is at " + pct + "% (" + phase + "). " +
            "Stopping interrupts the scan; files already indexed remain, and pending engine configs may need another scan. " +
            "确定要停止扫描吗？",
          "Stop scan / 停止扫描",
          {
            confirmButtonText: "Stop scan / 停止扫描",
            cancelButtonText: "Cancel / 取消",
            type: "warning",
            closeOnClickModal: false,
          }
        );
        confirmed = true;
      } catch (e) {
        confirmed = false;
      }
      if (!confirmed) return;
      this.busy = true;
      try {
        await this.$axios.post("scans/stop", {});
        this.$Message.info("Stopping scan…");
      } catch (error) {
        if (error && error.response && error.response.data && error.response.data.code === "no_active_scan") {
          this.$Message.info("No scan is currently running.");
        } else {
          this.$Message.error(errorMessage(error, "Could not stop the scan."));
        }
      } finally {
        this.busy = false;
        await this.load(false);
        this.schedule();
      }
    },
    // --- log expand ---------------------------------------------------------
    handleExpandChange(row, expandedRows) {
      const rows = Array.isArray(expandedRows) ? expandedRows : [];
      const open = rows.some((r) => r.id === row.id);
      this.expands = open ? [row.id] : [];
      if (open) this.fetchLog(row);
    },
    fetchLog(row) {
      if (!row || row.id === undefined) return;
      if (this.logs[row.id] !== undefined || this.logLoading[row.id]) return;
      this.$set(this.logLoading, row.id, true);
      this.$set(this.logErrors, row.id, false);
      this.$axios
        .get("scans/" + row.id)
        .then((res) => {
          const body = res.data || {};
          const d = body.data !== undefined ? body.data : body;
          this.$set(this.logs, row.id, (d && d.log) || row.log || "");
        })
        .catch(() => {
          this.$set(this.logs, row.id, row.log || "");
          this.$set(this.logErrors, row.id, true);
        })
        .then(() => {
          this.$set(this.logLoading, row.id, false);
        });
    },
    reloadLog(row) {
      this.$set(this.logLoading, row.id, false);
      this.$set(this.logErrors, row.id, false);
      this.$delete(this.logs, row.id);
      this.fetchLog(row);
    },
    logText(row) {
      const cached = this.logs[row.id];
      const text = cached !== undefined && cached !== null ? cached : row.log;
      return text && String(text).trim() ? text : "No log output yet.";
    },
  },
};
</script>

<style scoped>
.scan-page {
  width: 100%;
  padding-bottom: 20px;
}
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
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
.active-panel {
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  padding: 10px 14px;
  margin-bottom: 12px;
  background: #fdf6ec;
}
.active-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.active-title {
  font-weight: 600;
  font-size: 13px;
}
.log-wrap {
  padding: 4px 12px 8px;
}
.log-wrap h5 {
  margin: 4px 0 6px;
}
.scan-log {
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 340px;
  overflow: auto;
  background: #1e1e1e;
  color: #e6e6e6;
  padding: 10px;
  border-radius: 6px;
  font-size: 12px;
  line-height: 1.45;
  margin: 0;
}
.row-error {
  color: #f56c6c;
  font-size: 11px;
  margin-top: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 220px;
}
.empty-state {
  text-align: center;
  padding: 48px 20px;
  color: #606266;
}
.empty-state i {
  font-size: 40px;
  color: #c0c4cc;
}
.empty-title {
  font-size: 16px;
  margin: 10px 0 6px;
}
</style>
