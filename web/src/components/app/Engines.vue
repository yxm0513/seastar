<template>
  <div class="engines-page">
    <div class="page-head">
      <div>
        <h3 class="page-title">
          {{ $t('engines.title') }}
          <el-tag v-if="agentOnline === false" type="danger" size="small" class="ml">{{ $t('engines.agentOffline') }}</el-tag>
          <el-tag v-if="observeWouldBlock" type="info" size="small" class="ml">{{ $t('engines.observeMode') }}</el-tag>
          <el-tag v-if="capacity && capacity.full" type="danger" size="small" class="ml">{{ $t('engines.capacityFull') }}</el-tag>
        </h3>
        <div class="muted">
          {{ $t('engines.subtitle') }}
          <span v-if="lastUpdated"> · {{ $t('engines.updated', [updatedAgo]) }}</span>
        </div>
      </div>
      <div class="head-actions">
        <el-button size="small" :loading="loading" @click="load(true)">{{ $t('common.refresh') }}</el-button>
      </div>
    </div>

    <div class="capacity-strip" v-if="capacity">
      <span>{{ $t('engines.capacity.instances') }} <b>{{ liveInstances }}/{{ maxInstances }}</b> {{ $t('engines.capacity.live') }} <span class="muted">({{ $t('engines.capacity.total', [String(capacity.instance_rows || 0)]) }})</span></span>
      <span class="sep">·</span>
      <span>{{ $t('engines.capacity.streams') }} <b>{{ capacity.streams == null ? '—' : capacity.streams }}/{{ capacity.streams_max == null ? '—' : capacity.streams_max }}</b></span>
      <span class="sep">·</span>
      <span :class="{ 'text-warn': Number(capacity.pending_streams) > 0 }">{{ $t('engines.capacity.pending') }} <b>{{ capacity.pending_streams || 0 }}</b></span>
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
      :title="$t('engines.agentOfflineHint')"
      :closable="false"
      show-icon
      class="mb"
    />
    <el-alert
      v-if="startBlocked && !observeWouldBlock"
      type="warning"
      :title="$t('engines.startBlocked') + blockReasonText"
      :closable="false"
      show-icon
      class="mb"
    />

    <div v-if="isAdmin && selection.length" class="bulk-bar">
      <span class="bulk-count">{{ $t('engines.selected', [String(selection.length)]) }}</span>
      <el-button size="small" type="success" plain :disabled="busy || startBlocked || bulkCount('start') === 0" @click="onBulk('start')">{{ $t('engines.actions.start') }}</el-button>
      <el-button size="small" plain :disabled="busy || bulkCount('stop') === 0" @click="onBulk('stop')">{{ $t('engines.actions.stop') }}</el-button>
      <el-button size="small" plain :disabled="busy || startBlocked || bulkCount('restart') === 0" @click="onBulk('restart')">{{ $t('engines.actions.restart') }}</el-button>
      <el-button size="small" plain :disabled="busy || bulkCount('drain') === 0" @click="onBulk('drain')">{{ $t('engines.actions.drain') }}</el-button>
      <el-button size="small" plain :disabled="busy || bulkCount('cancel_drain') === 0" @click="onBulk('cancel_drain')">{{ $t('engines.actions.cancelDrain') }}</el-button>
      <el-button size="small" plain :disabled="busy || bulkCount('merge') === 0" @click="onBulk('merge')">{{ $t('engines.actions.merge') }}</el-button>
      <el-button size="small" text :disabled="busy" @click="clearSelection">{{ $t('engines.clearSelection') }}</el-button>
    </div>

    <el-table
      ref="table"
      :data="items"
      v-loading="loading"
      row-key="id"
      stripe
      @selection-change="onSelectionChange"
    >
      <el-table-column v-if="isAdmin" type="selection" width="44" :reserve-selection="true" />
      <el-table-column :label="$t('engines.col.engine')" min-width="150">
        <template #default="{ row }">
          <div class="engine-name">{{ row.filename || row.port + ".yml" }}</div>
          <div class="muted">{{ $t('engines.port') }} {{ row.port }} · {{ $t('engines.api') }} {{ row.api_port == null ? '—' : row.api_port }}</div>
          <el-tooltip v-if="row.last_error" :content="row.last_error" placement="top">
            <div class="row-error">{{ truncate(row.last_error, 60) }}</div>
          </el-tooltip>
        </template>
      </el-table-column>
      <el-table-column :label="$t('engines.col.state')" width="124">
        <template #default="{ row }">
          <el-tag :type="stateType(row.state)" size="small" effect="plain">{{ stateLabel(row.state) }}</el-tag>
          <el-tooltip v-if="showDesired(row)" :content="$t('engines.desiredTooltip', [stateLabel(row.desired)])" placement="top">
            <i class="fas fa-info-circle muted-icon"></i>
          </el-tooltip>
          <div v-if="row.auto_evicted" class="muted small">{{ $t('engines.autoEvicted') }}</div>
          <div v-if="row.desired && row.desired !== row.state" class="muted small">{{ $t('engines.desired', [stateLabel(row.desired)]) }}</div>
        </template>
      </el-table-column>
      <el-table-column :label="$t('engines.col.streams')" width="84">
        <template #default="{ row }">{{ row.streams == null ? '—' : row.streams }}</template>
      </el-table-column>
      <el-table-column :label="$t('engines.col.readers')" width="84">
        <template #default="{ row }">{{ row.readers == null ? '—' : row.readers }}</template>
      </el-table-column>
      <el-table-column :label="$t('engines.col.pid')" width="68">
        <template #default="{ row }">{{ row.pid || '—' }}</template>
      </el-table-column>
      <el-table-column :label="$t('engines.col.resident')" width="122">
        <template #default="{ row }">
          <span>{{ row.rss_bytes == null ? '—' : formatBytes(row.rss_bytes) }}</span>
          <span v-if="row.cpu_pct != null" class="muted"> · {{ fmtNum(row.cpu_pct) }}%</span>
        </template>
      </el-table-column>
      <el-table-column :label="$t('engines.col.started')" width="138">
        <template #default="{ row }">
          <span>{{ formatDate(row.started_at) }}</span>
          <div v-if="row.started_at" class="muted small">{{ ago(row.started_at) }}</div>
        </template>
      </el-table-column>
      <el-table-column :label="$t('engines.col.actions')" :width="isAdmin ? 264 : 80">
        <template #default="{ row }">
          <div v-if="isAdmin" class="row-actions">
            <el-button
              v-if="canPerform(row, 'start')"
              size="small"
              type="success"
              plain
              :loading="busy && pendingRowId === row.id && pendingAction === 'start'"
              :disabled="busy || startBlocked"
              @click="onAction(row, 'start')"
            >{{ row.state === 'failed' ? $t('engines.actions.retry') : $t('engines.actions.start') }}</el-button>
            <el-button
              v-if="canPerform(row, 'stop')"
              size="small"
              type="danger"
              plain
              :loading="busy && pendingRowId === row.id && pendingAction === 'stop'"
              :disabled="busy"
              @click="onAction(row, 'stop')"
            >{{ row.state === 'draining' ? $t('engines.actions.stopNow') : $t('engines.actions.stop') }}</el-button>
            <el-button
              v-if="canPerform(row, 'restart')"
              size="small"
              plain
              :loading="busy && pendingRowId === row.id && pendingAction === 'restart'"
              :disabled="busy || startBlocked"
              @click="onAction(row, 'restart')"
            >{{ $t('engines.actions.restart') }}</el-button>
            <el-dropdown
              v-if="hasMoreActions(row)"
              trigger="click"
              @command="(command) => onRowCommand(row, command)"
            >
              <el-button
                size="small"
                plain
                :loading="busy && pendingRowId === row.id && isSecondaryAction(pendingAction)"
                :disabled="busy"
              >
                {{ $t('engines.more') }} <i class="fas fa-caret-down"></i>
              </el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item v-if="canPerform(row, 'drain')" command="drain" :disabled="busy">
                    {{ $t('engines.actions.drain') }}
                  </el-dropdown-item>
                  <el-dropdown-item v-if="canPerform(row, 'cancel_drain')" command="cancel_drain" :disabled="busy">
                    {{ $t('engines.actions.cancelDrain') }}
                  </el-dropdown-item>
                  <el-dropdown-item v-if="canPerform(row, 'merge')" command="merge" :disabled="busy">
                    {{ $t('engines.actions.merge') }}
                  </el-dropdown-item>
                  <el-dropdown-item v-if="canPerform(row, 'remove')" command="remove" :disabled="busy" divided>
                    {{ $t('engines.actions.remove') }}
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
          <span v-else class="muted">{{ $t('engines.readOnly') }}</span>
        </template>
      </el-table-column>
      <template #empty>
        <div v-if="!loadError" class="empty-state">
          <i class="fas fa-microchip"></i>
          <div class="empty-title">{{ $t('engines.emptyTitle') }}</div>
          <div class="muted">{{ $t('engines.emptyBody') }}</div>
          <el-button v-if="isAdmin" size="small" type="primary" class="mt" @click="$router.push('/scanner')">{{ $t('engines.goScan') }}</el-button>
        </div>
      </template>
    </el-table>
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
  name: "Engines",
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
  beforeUnmount() {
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
      const key = "engines.states." + (state || "unknown");
      if (this.$te(key)) return this.$t(key);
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
        case "merge":
          return Number(row.readers || 0) === 0
            && Number(row.streams || 0) > 0
            && (state === "running" || state === "stopped");
        case "remove":
          return state === "stopped" && (row.streams == null || Number(row.streams) === 0);
        default:
          return false;
      }
    },
    onSelectionChange(rows) {
      this.selection = rows || [];
    },
    clearSelection() {
      this.selection = [];
      this.$nextTick(() => {
        if (this.$refs.table && this.$refs.table.clearSelection) {
          this.$refs.table.clearSelection();
        }
      });
    },
    hasMoreActions(row) {
      return ["drain", "cancel_drain", "merge", "remove"].some((action) =>
        this.canPerform(row, action)
      );
    },
    isSecondaryAction(action) {
      return ["drain", "cancel_drain", "merge", "remove"].indexOf(action) !== -1;
    },
    onRowCommand(row, command) {
      this.onAction(row, command);
    },
    bulkCount(action) {
      return this.selection
        .filter((row) => this.items.some((it) => it.id === row.id))
        .filter((row) => this.canPerform(row, action)).length;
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
        const res = await this.$axios.get("engine-instances");
        const body = res.data || {};
        const d =
          body.data && typeof body.data === "object" ? body.data : body;
        const selectedIds = {};
        (this.selection || []).forEach((row) => {
          if (row && row.id != null) selectedIds[row.id] = true;
        });
        this.items = Array.isArray(d.items) ? d.items : [];
        this.capacity = d.capacity || {};
        this.agentOnline = d.agent_online === undefined ? null : !!d.agent_online;
        this.revision = d.revision;
        this.loadError = "";
        this.lastUpdated = Date.now();
        this.loadedOnce = true;
        if (Object.keys(selectedIds).length) {
          // Drop reserved rows that no longer exist after polling.
          const stale = Object.keys(selectedIds).some(
            (id) => !this.items.some((row) => String(row.id) === String(id))
          );
          if (stale) {
            this.$nextTick(() => this.clearSelection());
          }
        }
      } catch (error) {
        this.loadError =
          errorMessage(error, this.$t('engines.loadError')) +
          " " + this.$t('engines.retryHint');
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
          confirmButtonText: confirmText || this.$t('common.confirm'),
          cancelButtonText: this.$t('common.cancel'),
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
        this.$Message.error(this.$t('engines.startBlockedToast'));
        return;
      }
      if (action === "cancel_drain") {
        await this.sendAction(action, [row.id], { fromState: row.state, row });
        return;
      }
      if (action === "merge") {
        const ok = await this.confirmBox(
          this.$t('engines.mergeTitle', [String(row.filename || row.port)]),
          this.$t('engines.mergeBody'),
          this.$t('engines.actions.merge'),
          "warning"
        );
        if (!ok) return;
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
        this.$t('engines.removeTitle', [String(row.filename || row.port)]),
        this.$t('engines.removeBody'),
        this.$t('engines.actions.remove'),
        "warning"
      );
      if (!ok) return;
      this.busy = true;
      this.pendingRowId = row.id;
      this.pendingAction = "remove";
      try {
        await this.$axios.delete("engine-instances/" + encodeURIComponent(row.id));
        this.$Message.success(this.$t('engines.removed'));
      } catch (error) {
        this.$Message.error(errorMessage(error, this.$t('engines.removeError')));
      } finally {
        this.busy = false;
        this.pendingRowId = null;
        this.pendingAction = "";
        await this.load(false);
        this.refreshStats();
      }
    },
    async onBulk(action) {
      const rows = this.selection
        .filter((row) => this.items.some((it) => it.id === row.id))
        .filter((row) => this.canPerform(row, action));
      if (!rows.length) {
        this.$Message.info(this.$t('engines.noEligible'));
        return;
      }
      if (action === "start" && this.startBlocked) {
        this.$Message.error(this.$t('engines.startBlockedToast'));
        return;
      }
      if (action === "merge") {
        const name = rows.length === 1
          ? rows[0].filename || this.$t('engines.engineName', [String(rows[0].port)])
          : this.$t('engines.engineCount', [String(rows.length)]);
        const ok = await this.confirmBox(
          this.$t('engines.mergeTitle', [name]),
          this.$t('engines.mergeBody'),
          this.$t('engines.actions.merge'),
          "warning"
        );
        if (!ok) return;
        await this.sendAction(action, rows.map((row) => row.id), { rows });
        return;
      }
      const spec = this.confirmSpec(action, rows);
      const ok = await this.confirmBox(spec.title, spec.body, spec.confirmText, spec.type);
      if (!ok) return;
      await this.sendAction(action, rows.map((row) => row.id), { rows });
    },
    confirmSpec(action, rows) {
      const t = (key, args) => this.$t(key, args);
      const n = rows.length;
      const one = n === 1 ? rows[0] : null;
      const name = one
        ? one.filename || t('engines.engineName', [String(one.port)])
        : t('engines.engineCount', [String(n)]);
      const readers = rows.reduce(
        (sum, row) => sum + (Number(row.readers) || 0),
        0
      );
      const stateCount = {};
      rows.forEach((r) => {
        stateCount[r.state || "unknown"] = (stateCount[r.state || "unknown"] || 0) + 1;
      });
      const stateSummary = Object.keys(stateCount)
        .map((s) => stateCount[s] + " " + this.stateLabel(s))
        .join(", ");
      switch (action) {
        case "stop": {
          const stopNow = rows.some((r) => r.state === "draining");
          const readerText = readers > 0
            ? t(readers === 1 ? 'engines.confirm.readerOne' : 'engines.confirm.readerMany', [String(readers)])
            : t('engines.confirm.noReaders');
          return {
            title: stopNow ? t('engines.confirm.stopNowTitle', [name]) : t('engines.confirm.stopTitle', [name]),
            body:
              (one ? "" : stateSummary + ". ") +
              readerText +
              " " + t('engines.confirm.stopTail'),
            confirmText: stopNow ? t('engines.actions.stopNow') : t('engines.actions.stop'),
            type: "warning",
          };
        }
        case "restart":
          return {
            title: t('engines.confirm.restartTitle', [name]),
            body:
              (one ? "" : stateSummary + ". ") +
              t('engines.confirm.restartBody'),
            confirmText: t('engines.actions.restart'),
            type: "warning",
          };
        case "drain":
          return {
            title: t('engines.confirm.drainTitle', [name]),
            body: t('engines.confirm.drainBody', [name]),
            confirmText: t('engines.actions.drain'),
            type: "warning",
          };
        case "cancel_drain":
          return {
            title: t('engines.confirm.cancelDrainTitle', [name]),
            body: t('engines.confirm.cancelDrainBody'),
            confirmText: t('engines.actions.cancelDrain'),
            type: "warning",
          };
        case "start":
          return {
            title: t('engines.confirm.startTitle', [name]),
            body:
              (one ? "" : stateSummary + ". ") +
              t('engines.confirm.startBody'),
            confirmText: t('engines.actions.start'),
            type: "info",
          };
        default:
          return {
            title: t('engines.confirm.genericTitle', [String(action), name]),
            body: "",
            confirmText: t('common.confirm'),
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
        const res = await this.$axios.post("engine-instances/actions", payload);
        const body = res.data || {};
        const d =
          body.data && typeof body.data === "object" ? body.data : body;
        const results = Array.isArray(d.results) ? d.results : [];
        const failed = results.filter((r) => r && r.ok === false);
        const okCount = results.filter((r) => r && r.ok !== false).length;
        if (failed.length) {
          const msg =
            (okCount ? this.$t('engines.result.accepted', [String(okCount)]) : "") +
            this.$t('engines.result.skipped', [String(failed.length)]) +
            failed
              .map((r) => {
                const err = r.error || {};
                let text;
                if (typeof err === "string") {
                  text = err;
                } else {
                  const code = err.code || "";
                  const key = "apiErrors." + code;
                  if (code && this.$te(key)) text = this.$t(key);
                  else text = code || err.msg || this.$t('engines.result.notApplied');
                }
                return (r.id != null ? "#" + r.id + " " : "") + text;
              })
              .join("; ");
          this.$Message.warning(msg);
        } else {
          const titles = {
            start: this.$t('engines.toast.startRequested'),
            stop: this.$t('engines.toast.stopRequested'),
            restart: this.$t('engines.toast.restartRequested'),
            drain: this.$t('engines.toast.drainRequested'),
            cancel_drain: this.$t('engines.toast.drainCancelled'),
            merge: this.$t('engines.toast.mergeRequested'),
          };
          this.$Message.success(
            (titles[action] || this.$t('engines.toast.actionRequested')) +
              (targets.length > 1 ? this.$t('engines.toast.forEngines', [String(targets.length)]) : "") +
              "."
          );
        }
      } catch (error) {
        this.$Message.error(errorMessage(error, this.$t('engines.actionError')));
      } finally {
        this.busy = false;
        this.pendingRowId = null;
        this.pendingAction = "";
        if (opts.rows) this.clearSelection();
        await this.load(false);
        this.refreshStats();
      }
    },
  },
};
</script>

<style scoped>
.engines-page {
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
.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.row-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.row-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
.ml {
  margin-left: 6px;
  vertical-align: middle;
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
.mt {
  margin-top: 10px;
}
.capacity-strip {
  background: var(--sf-surface);
  border: 1px solid var(--sf-border);
  border-radius: 8px;
  padding: 8px 12px;
  margin-bottom: 10px;
  font-size: 13px;
}
.sep {
  margin: 0 8px;
  color: var(--sf-ash);
}
.text-warn {
  color: var(--sf-warning);
  font-weight: 500;
}
.engine-name {
  font-weight: 500;
  color: var(--sf-ink);
}
.row-error {
  color: var(--sf-danger);
  font-size: 11px;
  margin-top: 2px;
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.muted-icon {
  margin-left: 4px;
  color: var(--sf-text-secondary);
  cursor: help;
}
.bulk-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
  padding: 8px 12px;
  background: var(--sf-surface-2);
  border: 1px solid var(--sf-border);
  border-radius: 8px;
}
.bulk-bar :deep(.el-button + .el-button) {
  margin-left: 0;
}
.bulk-count {
  font-size: 13px;
  margin-right: 4px;
}
.empty-state {
  text-align: center;
  padding: 40px 20px;
  color: var(--sf-fog);
  line-height: 1.6;
}
.empty-state i {
  font-size: 34px;
  color: var(--sf-border-strong);
}
.empty-title {
  font-size: 14px;
  font-weight: 500;
  margin: 10px 0 6px;
}
</style>
