<template>
  <div class="ffserver-page">
    <div class="page-head">
      <div>
        <h3 class="page-title">
          Engine instances
          <el-tag v-if="agentOnline === false" type="danger" size="mini" class="ml">Agent offline</el-tag>
          <el-tag v-if="observeWouldBlock" type="info" size="mini" class="ml">Observe mode</el-tag>
          <el-tag v-if="capacity && capacity.full" type="danger" size="mini" class="ml">Capacity full</el-tag>
        </h3>
        <div class="muted">
          MediaMTX engines managed by the agent. State changes are applied asynchronously and polled every 2s.
          <span v-if="lastUpdated"> · Updated {{ updatedAgo }}</span>
        </div>
      </div>
      <div class="head-actions">
        <el-button size="mini" icon="el-icon-refresh" :loading="loading" @click="load(true)">Refresh</el-button>
      </div>
    </div>

    <div class="capacity-strip" v-if="capacity">
      <span>Instances <b>{{ liveInstances }}/{{ maxInstances }}</b> live <span class="muted">({{ capacity.instance_rows || 0 }} total)</span></span>
      <span class="sep">·</span>
      <span>Streams <b>{{ capacity.streams == null ? '—' : capacity.streams }}/{{ capacity.streams_max == null ? '—' : capacity.streams_max }}</b></span>
      <span class="sep">·</span>
      <span :class="{ 'text-warn': Number(capacity.pending_streams) > 0 }">Pending <b>{{ capacity.pending_streams || 0 }}</b></span>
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
      v-if="agentOnline === false"
      type="warning"
      title="The agent is offline. Observed states are stale; start/stop actions are queued through desired state and take effect when the agent returns."
      :closable="false"
      show-icon
      class="mb"
    />
    <el-alert
      v-if="startBlocked && !observeWouldBlock"
      type="warning"
      :title="'New starts and restarts are blocked by resource admission' + blockReasonText + '. Use the global alerts above for details.'"
      :closable="false"
      show-icon
      class="mb"
    />

    <div v-if="isAdmin && selection.length" class="bulk-bar">
      <span class="bulk-count">{{ selection.length }} selected</span>
      <el-button size="mini" type="success" plain :disabled="busy || startBlocked || bulkCount('start') === 0" @click="onBulk('start')">Start</el-button>
      <el-button size="mini" plain :disabled="busy || bulkCount('stop') === 0" @click="onBulk('stop')">Stop</el-button>
      <el-button size="mini" plain :disabled="busy || startBlocked || bulkCount('restart') === 0" @click="onBulk('restart')">Restart</el-button>
      <el-button size="mini" plain :disabled="busy || bulkCount('drain') === 0" @click="onBulk('drain')">Drain</el-button>
      <el-button size="mini" plain :disabled="busy || bulkCount('cancel_drain') === 0" @click="onBulk('cancel_drain')">Cancel drain</el-button>
    </div>

    <el-table
      ref="table"
      :data="items"
      v-loading="loading"
      row-key="id"
      stripe
      @selection-change="onSelectionChange"
    >
      <el-table-column v-if="isAdmin" type="selection" width="46" />
      <el-table-column label="Engine" min-width="170">
        <template slot-scope="{ row }">
          <div class="engine-name">{{ row.filename || row.port + ".yml" }}</div>
          <div class="muted">port {{ row.port }} · API {{ row.api_port == null ? '—' : row.api_port }}</div>
          <el-tooltip v-if="row.last_error" :content="row.last_error" placement="top">
            <div class="row-error">{{ truncate(row.last_error, 60) }}</div>
          </el-tooltip>
        </template>
      </el-table-column>
      <el-table-column label="State" width="150">
        <template slot-scope="{ row }">
          <el-tag :type="stateType(row.state)" size="mini" effect="plain">{{ stateLabel(row.state) }}</el-tag>
          <el-tooltip v-if="showDesired(row)" :content="'Desired state: ' + row.desired" placement="top">
            <i class="el-icon-info muted-icon"></i>
          </el-tooltip>
          <div v-if="row.auto_evicted" class="muted small">auto-evicted</div>
          <div v-if="row.desired && row.desired !== row.state" class="muted small">desired: {{ stateLabel(row.desired) }}</div>
        </template>
      </el-table-column>
      <el-table-column label="Streams" width="80">
        <template slot-scope="{ row }">{{ row.streams == null ? '—' : row.streams }}</template>
      </el-table-column>
      <el-table-column label="Readers" width="80">
        <template slot-scope="{ row }">{{ row.readers == null ? '—' : row.readers }}</template>
      </el-table-column>
      <el-table-column label="PID" width="76">
        <template slot-scope="{ row }">{{ row.pid || '—' }}</template>
      </el-table-column>
      <el-table-column label="Resident / CPU" width="140">
        <template slot-scope="{ row }">
          <span>{{ row.rss_bytes == null ? '—' : formatBytes(row.rss_bytes) }}</span>
          <span v-if="row.cpu_pct != null" class="muted"> · {{ fmtNum(row.cpu_pct) }}%</span>
        </template>
      </el-table-column>
      <el-table-column label="Started" width="150">
        <template slot-scope="{ row }">
          <span>{{ formatDate(row.started_at) }}</span>
          <div v-if="row.started_at" class="muted small">{{ ago(row.started_at) }}</div>
        </template>
      </el-table-column>
      <el-table-column label="Actions" :width="isAdmin ? 330 : 80">
        <template slot-scope="{ row }">
          <template v-if="isAdmin">
            <el-button
              v-if="canPerform(row, 'start')"
              size="mini"
              type="success"
              plain
              :loading="busy && pendingRowId === row.id && pendingAction === 'start'"
              :disabled="busy || startBlocked"
              @click="onAction(row, 'start')"
            >{{ row.state === 'failed' ? 'Retry' : 'Start' }}</el-button>
            <el-button
              v-if="canPerform(row, 'stop')"
              size="mini"
              type="danger"
              plain
              :loading="busy && pendingRowId === row.id && pendingAction === 'stop'"
              :disabled="busy"
              @click="onAction(row, 'stop')"
            >{{ row.state === 'draining' ? 'Stop now' : 'Stop' }}</el-button>
            <el-button
              v-if="canPerform(row, 'restart')"
              size="mini"
              plain
              :loading="busy && pendingRowId === row.id && pendingAction === 'restart'"
              :disabled="busy || startBlocked"
              @click="onAction(row, 'restart')"
            >Restart</el-button>
            <el-button
              v-if="canPerform(row, 'drain')"
              size="mini"
              plain
              :loading="busy && pendingRowId === row.id && pendingAction === 'drain'"
              :disabled="busy"
              @click="onAction(row, 'drain')"
            >Drain</el-button>
            <el-button
              v-if="canPerform(row, 'cancel_drain')"
              size="mini"
              plain
              :loading="busy && pendingRowId === row.id && pendingAction === 'cancel_drain'"
              :disabled="busy"
              @click="onAction(row, 'cancel_drain')"
            >Cancel drain</el-button>
            <el-button
              v-if="canPerform(row, 'remove')"
              size="mini"
              type="text"
              :disabled="busy"
              @click="onRemove(row)"
            >Remove</el-button>
          </template>
          <span v-else class="muted">Read-only</span>
        </template>
      </el-table-column>
    </el-table>

    <div v-if="!loading && !items.length && !loadError" class="empty-state">
      <i class="el-icon-cpu"></i>
      <div class="empty-title">No engine instances yet</div>
      <div class="muted">Instances are created automatically when a scan assigns streams. Run a scan and watch pending streams get placed.</div>
      <el-button v-if="isAdmin" size="mini" type="primary" class="mt" @click="$router.push('/vms/scan')">Go to Scan</el-button>
    </div>
  </div>
</template>

<script>
import {
  errorMessage,
  formatAgo,
  formatBytes,
  formatDate,
  fmtNum,
  requestId,
} from "../../utils/api";

const STATE_TYPES = {
  running: "success",
  starting: "warning",
  draining: "warning",
  stopping: "warning",
  failed: "danger",
  stopped: "info",
  unknown: "info",
};

export default {
  name: "FFserver",
  data() {
    return {
      items: [],
      capacity: null,
      agentOnline: null,
      revision: null,
      loading: false,
      inFlight: false,
      loadedOnce: false,
      loadError: "",
      lastUpdated: 0,
      selection: [],
      busy: false,
      pendingRowId: null,
      pendingAction: "",
      timer: null,
      mounted: false,
    };
  },
  computed: {
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
    stats() {
      return this.$store.state.system.stats || {};
    },
    admission() {
      return this.stats.admission || {};
    },
    liveInstances() {
      const v = this.capacity && this.capacity.live_instances;
      return v === undefined || v === null ? "—" : v;
    },
    maxInstances() {
      const v = this.capacity && this.capacity.max_instances;
      return v === undefined || v === null ? "—" : v;
    },
    startBlocked() {
      return !!this.admission.block_starts;
    },
    observeWouldBlock() {
      return (
        this.admission.enforced === false &&
        !!this.admission.would_block_starts
      );
    },
    blockReasonText() {
      const reasons = Array.isArray(this.admission.reasons)
        ? this.admission.reasons
        : [];
      return reasons.length ? " (" + reasons.map((r) => r.code || "").filter(Boolean).join(", ") + ")" : "";
    },
    updatedAgo() {
      return formatAgo(this.lastUpdated);
    },
  },
  created() {
    this.load(false);
    if (this.$store.state.token && !this.$store.state.system.stats) {
      this.$store.dispatch("fetchStats").catch(() => {});
    }
    this.schedule();
  },
  mounted() {
    this.mounted = true;
    document.addEventListener("visibilitychange", this.onVisibility);
  },
  beforeDestroy() {
    this.mounted = false;
    this.stopPolling();
    document.removeEventListener("visibilitychange", this.onVisibility);
  },
  methods: {
    formatBytes,
    formatDate,
    fmtNum,
    ago(value) {
      return formatAgo(value);
    },
    truncate(text, len) {
      const s = String(text == null ? "" : text);
      return s.length > len ? s.slice(0, len) + "…" : s;
    },
    stateType(state) {
      return STATE_TYPES[state] || "info";
    },
    stateLabel(state) {
      const labels = {
        stopped: "Stopped",
        starting: "Starting",
        running: "Running",
        draining: "Draining",
        stopping: "Stopping",
        failed: "Failed",
        unknown: "Unknown",
      };
      return labels[state] || (state ? String(state) : "Unknown");
    },
    showDesired(row) {
      if (!row.desired) return false;
      return row.desired !== row.state;
    },
    canPerform(row, action) {
      const state = row.state || "unknown";
      const desired = row.desired || "";
      switch (action) {
        case "start":
          return state === "stopped" || state === "failed";
        case "stop":
          return !(state === "stopped" && desired === "stopped") && state !== "stopping";
        case "restart":
          return state !== "draining" && state !== "stopping" && desired !== "draining";
        case "drain":
          return (state === "running" || state === "starting") && desired !== "draining";
        case "cancel_drain":
          return desired === "draining" && state !== "stopping";
        case "remove":
          return state === "stopped" && (row.streams == null || Number(row.streams) === 0);
        default:
          return false;
      }
    },
    onSelectionChange(rows) {
      this.selection = rows || [];
    },
    bulkCount(action) {
      return this.selection.filter((row) => this.canPerform(row, action)).length;
    },
    // --- data loading / polling -------------------------------------------
    schedule() {
      this.stopPolling();
      this.timer = setTimeout(async () => {
        if (this.mounted && !document.hidden) {
          await this.load(false);
        }
        if (this.mounted) this.schedule();
      }, 2000);
    },
    stopPolling() {
      if (this.timer) {
        clearTimeout(this.timer);
        this.timer = null;
      }
    },
    onVisibility() {
      if (!document.hidden && this.mounted) this.load(false);
    },
    async load(manual) {
      if (this.inFlight) return;
      this.inFlight = true;
      if (manual || !this.loadedOnce) this.loading = true;
      try {
        const res = await this.$axios.get("ffservers");
        const body = res.data || {};
        const d =
          body.data && typeof body.data === "object" ? body.data : body;
        this.items = Array.isArray(d.items) ? d.items : [];
        this.capacity = d.capacity || {};
        this.agentOnline = d.agent_online === undefined ? null : !!d.agent_online;
        this.revision = d.revision;
        this.loadError = "";
        this.lastUpdated = Date.now();
        this.loadedOnce = true;
      } catch (error) {
        this.loadError =
          errorMessage(error, "Could not load engine instances.") +
          " Use Refresh to retry.";
      } finally {
        this.loading = false;
        this.inFlight = false;
      }
    },
    refreshStats() {
      if (this.$store.state.token) {
        this.$store.dispatch("fetchStats").catch(() => {});
      }
    },
    // --- actions ------------------------------------------------------------
    async confirmBox(title, body, confirmText, type) {
      try {
        await this.$confirm(body, title, {
          confirmButtonText: confirmText || "Confirm",
          cancelButtonText: "Cancel",
          type: type || "warning",
          closeOnClickModal: false,
        });
        return true;
      } catch (e) {
        return false;
      }
    },
    async onAction(row, action) {
      if (action === "remove") {
        await this.onRemove(row);
        return;
      }
      if (action === "start" && this.startBlocked) {
        this.$Message.error("New starts are currently blocked by resource admission.");
        return;
      }
      if (action === "cancel_drain") {
        await this.sendAction(action, [row.id], { fromState: row.state, row });
        return;
      }
      const spec = this.confirmSpec(action, [row]);
      const ok = await this.confirmBox(spec.title, spec.body, spec.confirmText, spec.type);
      if (!ok) return;
      await this.sendAction(action, [row.id], { fromState: row.state, row });
    },
    async onRemove(row) {
      const ok = await this.confirmBox(
        "Remove engine " + (row.filename || row.port) + "?",
        "The stopped engine row and its generated config file will be removed. Streams assigned to it must be removed first (it must have 0 streams).",
        "Remove",
        "warning"
      );
      if (!ok) return;
      this.busy = true;
      this.pendingRowId = row.id;
      this.pendingAction = "remove";
      try {
        await this.$axios.delete("ffservers/" + encodeURIComponent(row.id));
        this.$Message.success("Engine removed.");
      } catch (error) {
        this.$Message.error(errorMessage(error, "Could not remove the engine."));
      } finally {
        this.busy = false;
        this.pendingRowId = null;
        this.pendingAction = "";
        await this.load(false);
        this.refreshStats();
      }
    },
    async onBulk(action) {
      const rows = this.selection.filter((row) => this.canPerform(row, action));
      if (!rows.length) {
        this.$Message.info("No selected engines support this action.");
        return;
      }
      if (action === "start" && this.startBlocked) {
        this.$Message.error("New starts are currently blocked by resource admission.");
        return;
      }
      const spec = this.confirmSpec(action, rows);
      const ok = await this.confirmBox(spec.title, spec.body, spec.confirmText, spec.type);
      if (!ok) return;
      await this.sendAction(action, rows.map((row) => row.id), { rows });
    },
    confirmSpec(action, rows) {
      const n = rows.length;
      const one = n === 1 ? rows[0] : null;
      const name = one
        ? one.filename || "engine " + one.port
        : n + " engine" + (n === 1 ? "" : "s");
      const readers = rows.reduce(
        (sum, row) => sum + (Number(row.readers) || 0),
        0
      );
      const stateCount = {};
      rows.forEach((r) => {
        stateCount[r.state || "unknown"] = (stateCount[r.state || "unknown"] || 0) + 1;
      });
      const stateSummary = Object.keys(stateCount)
        .map((s) => stateCount[s] + " " + s)
        .join(", ");
      switch (action) {
        case "stop": {
          const stopNow = rows.some((r) => r.state === "draining");
          const readerText = readers > 0
            ? readers + " active reader" + (readers === 1 ? "" : "s") + " will be disconnected."
            : "No active readers are reported; the process will be stopped.";
          return {
            title: stopNow ? "Stop " + name + " now?" : "Stop " + name + "?",
            body:
              (one ? "" : stateSummary + ". ") +
              readerText +
              " Desired state is set to stopped and the agent applies it asynchronously.",
            confirmText: stopNow ? "Stop now" : "Stop",
            type: "warning",
          };
        }
        case "restart":
          return {
            title: "Restart " + name + "?",
            body:
              (one ? "" : stateSummary + ". ") +
              "Active readers will be disconnected briefly while the agent stops and starts the engine. New clients may retry once it is running.",
            confirmText: "Restart",
            type: "warning",
          };
        case "drain":
          return {
            title: "Drain " + name + "?",
            body:
              "New streams will stop being served on " + name + ". Existing readers can finish for up to the configured drain timeout, after which the engine stops.",
            confirmText: "Drain",
            type: "warning",
          };
        case "cancel_drain":
          return {
            title: "Cancel drain on " + name + "?",
            body: "The engine will return to desired state running and continue serving new streams.",
            confirmText: "Cancel drain",
            type: "warning",
          };
        case "start":
          return {
            title: "Start " + name + "?",
            body:
              (one ? "" : stateSummary + ". ") +
              "Desired state is set to running; the agent starts the engine and assigns pending streams as capacity allows.",
            confirmText: "Start",
            type: "info",
          };
        default:
          return {
            title: "Apply " + action + " to " + name + "?",
            body: "",
            confirmText: "Confirm",
            type: "warning",
          };
      }
    },
    async sendAction(action, targets, opts) {
      opts = opts || {};
      this.busy = true;
      this.pendingAction = action;
      this.pendingRowId = targets.length === 1 ? targets[0] : null;
      try {
        const payload = {
          action: action,
          targets: targets,
          request_id: requestId(),
        };
        if (opts.fromState) payload.from_state = opts.fromState;
        const res = await this.$axios.post("ffservers/actions", payload);
        const body = res.data || {};
        const d =
          body.data && typeof body.data === "object" ? body.data : body;
        const results = Array.isArray(d.results) ? d.results : [];
        const failed = results.filter((r) => r && r.ok === false);
        const okCount = results.filter((r) => r && r.ok !== false).length;
        if (failed.length) {
          const msg =
            (okCount ? okCount + " accepted; " : "") +
            failed.length +
            " skipped: " +
            failed
              .map((r) => {
                const err = r.error || {};
                const text =
                  typeof err === "string"
                    ? err
                    : err.code || err.msg || "not applied";
                return (r.id != null ? "#" + r.id + " " : "") + text;
              })
              .join("; ");
          this.$Message.warning(msg);
        } else {
          const titles = {
            start: "Start requested",
            stop: "Stop requested",
            restart: "Restart requested",
            drain: "Drain requested",
            cancel_drain: "Drain cancelled",
          };
          this.$Message.success(
            (titles[action] || "Action requested") +
              (targets.length > 1 ? " for " + targets.length + " engines" : "") +
              "."
          );
        }
      } catch (error) {
        this.$Message.error(errorMessage(error, "Action failed."));
      } finally {
        this.busy = false;
        this.pendingRowId = null;
        this.pendingAction = "";
        await this.load(false);
        this.refreshStats();
      }
    },
  },
};
</script>

<style scoped>
.ffserver-page {
  width: 100%;
}
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 12px;
  gap: 12px;
}
.page-title {
  margin: 0 0 4px 0;
}
.ml {
  margin-left: 6px;
  vertical-align: middle;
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
.mt {
  margin-top: 10px;
}
.capacity-strip {
  background: #f5f7fa;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
  padding: 8px 12px;
  margin-bottom: 10px;
  font-size: 13px;
}
.sep {
  margin: 0 8px;
  color: #c0c4cc;
}
.text-warn {
  color: #e6a23c;
  font-weight: 600;
}
.engine-name {
  font-weight: 600;
}
.row-error {
  color: #f56c6c;
  font-size: 11px;
  margin-top: 2px;
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.muted-icon {
  margin-left: 4px;
  color: #909399;
  cursor: help;
}
.bulk-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  padding: 8px 12px;
  background: #f0f9eb;
  border: 1px solid #e1f3d8;
  border-radius: 6px;
}
.bulk-count {
  font-size: 13px;
  margin-right: 4px;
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
