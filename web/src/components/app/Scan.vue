<template>
  <div class="scan-page">
    <div class="page-head">
      <div>
        <h3 class="page-title">{{ $t('scan.title') }}</h3>
        <div class="muted">{{ $t('scan.subtitle') }}</div>
      </div>
      <div class="head-actions">
        <el-tooltip :content="actionHint" placement="top" :disabled="!actionHint">
          <span>
            <el-button
              size="small"
              :type="hasActive ? 'warning' : 'primary'"
              :loading="busy"
              :disabled="actionDisabled"
              @click="onPrimary"
            ><i :class="hasActive ? 'fas fa-power-off' : 'fas fa-play-circle'"></i> {{ primaryLabel }}</el-button>
          </span>
        </el-tooltip>
        <el-button size="small" :loading="loading" @click="load(true)">
          {{ $t('common.refresh') }}
        </el-button>
      </div>
    </div>

    <el-alert v-if="!isAdmin" type="info" :title="$t('scan.readOnly')" :closable="false" show-icon class="mb"></el-alert>
    <el-alert v-if="loadError" type="error" :title="loadError" :closable="false" show-icon class="mb"></el-alert>
    <el-alert v-if="scanBlocked && !hasActive" type="warning" :title="$t('scan.blocked')" :closable="false" show-icon class="mb"></el-alert>

    <el-card v-if="schedule || scheduleError" class="auto-card" shadow="never">
      <div class="auto-head">
        <div class="auto-main">
          <span class="auto-title"><i class="fas fa-clock"></i> {{ $t('scan.auto.title') }}</span>
          <template v-if="schedule">
            <el-tag :type="schedule.auto_enabled ? 'success' : 'info'" size="small" effect="plain">
              {{ schedule.auto_enabled ? $t('scan.auto.on') : $t('scan.auto.off') }}
            </el-tag>
            <span v-if="schedule.auto_enabled" class="muted">{{ $t('scan.auto.every', [intervalText]) }}</span>
          </template>
        </div>
        <router-link v-if="isAdmin && schedule && !schedule.auto_enabled" to="/setting" class="auto-link">{{ $t('scan.auto.enableLink') }}</router-link>
      </div>
      <template v-if="schedule">
        <div class="auto-meta">
          <span>{{ $t('scan.auto.next') }}: <b>{{ nextRunText }}</b></span>
          <span class="meta-sep">·</span>
          <span>{{ $t('scan.auto.last') }}: <b>{{ lastRunText }}</b></span>
          <template v-if="schedule.on_startup">
            <span class="meta-sep">·</span>
            <span>{{ $t('scan.auto.onStartup') }}</span>
          </template>
          <span v-if="schedule.require_root_marker" class="auto-sentinel">
            <i class="fas fa-lock"></i> {{ $t('scan.auto.sentinel') }}
          </span>
        </div>
        <div v-if="!schedule.auto_enabled" class="muted auto-hint">
          {{ isAdmin ? $t('scan.auto.disabledHintAdmin') : $t('scan.auto.disabledHint') }}
          <router-link v-if="isAdmin" to="/setting" class="auto-link">{{ $t('scan.auto.settingsLink') }}</router-link>
        </div>
        <div v-else-if="schedule.require_root_marker" class="muted auto-hint">{{ $t('scan.auto.sentinelHint') }}</div>
      </template>
      <div v-else class="muted auto-hint">
        {{ $t('scan.auto.unavailable') }}<span v-if="scheduleError"> ({{ scheduleError }})</span>
      </div>
    </el-card>

    <el-alert
      v-if="latestFailure"
      type="error"
      :title="failureTitle"
      :description="failureDescription"
      :closable="false"
      show-icon
      class="mb"
    ></el-alert>

    <div v-if="hasActive" class="active-panel">
      <div class="active-head">
        <span class="active-title">{{ activeTitle }}</span>
        <el-tag :type="stateTagType(active)" size="small">{{ stateLabel(active) }}</el-tag>
      </div>
      <el-progress :percentage="pctOf(active)" :stroke-width="8" :show-text="false" :status="progressStatus(active)"></el-progress>
      <div v-if="active.paused_reason" class="muted small" style="margin-top: 6px">{{ $t('scan.pausedReason', [active.paused_reason]) }}</div>
      <div v-else class="muted small" style="margin-top: 6px">{{ $t('scan.activeHint') }}</div>
    </div>

    <el-table :data="scans" ref="scanTable" v-loading="loading" :row-key="getRowKeys" :expand-row-keys="expands" @expand-change="handleExpandChange" stripe>
      <el-table-column type="expand">
        <template #default="scope">
          <div class="log-wrap">
            <h5>{{ $t('scan.log.title') }}</h5>
            <div v-if="logLoading[scope.row.id]" class="muted">{{ $t('common.loading') }}</div>
            <div v-else-if="logErrors[scope.row.id]" class="row-error">
              {{ $t('scan.log.error') }}
              <el-button text size="small" @click="reloadLog(scope.row)">{{ $t('common.retry') }}</el-button>
            </div>
            <pre class="scan-log">{{ logText(scope.row) }}</pre>
          </div>
        </template>
      </el-table-column>
      <el-table-column prop="id" :label="$t('scan.table.id')" width="56"></el-table-column>
      <el-table-column :label="$t('scan.table.progress')" min-width="196">
        <template #default="{ row }">
          <el-progress :percentage="pctOf(row)" :text-inside="true" :stroke-width="18" :status="progressStatus(row)"></el-progress>
          <div class="muted small phase-text">{{ phaseText(row) }}</div>
        </template>
      </el-table-column>
      <el-table-column :label="$t('scan.table.files')" width="76">
        <template #default="{ row }">{{ filesText(row) }}</template>
      </el-table-column>
      <el-table-column :label="$t('scan.table.trigger')" width="82">
        <template #default="{ row }">
          <el-tag v-if="row.trigger" :type="row.trigger === 'auto' ? 'info' : ''" size="small" effect="plain">{{ triggerLabel(row.trigger) }}</el-tag>
          <span v-else class="muted">—</span>
        </template>
      </el-table-column>
      <el-table-column :label="$t('scan.table.changes')" width="150">
        <template #default="{ row }">
          <div v-if="hasCounts(row)" class="counts">
            <span class="count-chip c-added" :title="$t('scan.counts.added')">+{{ countOf(row, 'added_count') }}</span>
            <span class="count-chip c-updated" :title="$t('scan.counts.updated')">~{{ countOf(row, 'updated_count') }}</span>
            <span class="count-chip c-missing" :title="$t('scan.counts.missing')">?{{ countOf(row, 'missing_count') }}</span>
            <span class="count-chip c-removed" :title="$t('scan.counts.removed')">-{{ countOf(row, 'removed_count') }}</span>
            <span class="count-chip c-unchanged" :title="$t('scan.counts.unchanged')">={{ countOf(row, 'unchanged_count') }}</span>
          </div>
          <span v-else class="muted">—</span>
        </template>
      </el-table-column>
      <el-table-column :label="$t('scan.table.status')" width="108">
        <template #default="{ row }">
          <el-tag :type="stateTagType(row)" size="small" effect="plain">{{ stateLabel(row) }}</el-tag>
          <div v-if="row.error" class="row-error" :title="row.error">{{ truncate(row.error, 48) }}</div>
          <div v-if="row.cancel_requested && stateOf(row) !== 'stopping' && stateOf(row) !== 'stopped'" class="muted small">{{ $t('scan.cancelRequested') }}</div>
        </template>
      </el-table-column>
      <el-table-column :label="$t('scan.table.started')" width="142">
        <template #default="{ row }">
          <div>{{ formatDate(row.started_at) }}</div>
          <div class="muted small">
            <span v-if="row.started_at">{{ ago(row.started_at) }}</span>
            <span v-if="durationText(row)"> · {{ durationText(row) }}</span>
          </div>
        </template>
      </el-table-column>
      <template #empty>
        <div v-if="!loadError" class="empty-state">
          <i class="fas fa-folder-open"></i>
          <div class="empty-title">{{ $t('scan.emptyTitle') }}</div>
          <div class="muted">{{ $t('scan.emptyHint') }}</div>
        </div>
      </template>
    </el-table>
  </div>
</template>

<script>
import { clampPct, errorMessage, formatAgo, formatDate, toMs } from "../../utils/api";

const ACTIVE_STATES = ["queued", "running", "paused", "stopping"];
const STATE_TAG = { queued: "info", running: "warning", paused: "warning", stopping: "warning", success: "success", failed: "danger", stopped: "info" };
const KNOWN_PHASES = ["scanning", "scanning_files", "probing", "building", "building_configs", "assigning", "verifying", "finalizing", "done"];

export default {
  name: "Scan",
  data() {
    return {
      scans: [],
      active: null,
      schedule: null,
      scheduleError: "",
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
      return !!(this.stats.admission && this.stats.admission.block_scans);
    },
    hasActive() {
      return !!this.active;
    },
    activeState() {
      return this.active ? this.stateOf(this.active) : "";
    },
    actionHint() {
      if (!this.isAdmin) return this.$t('scan.readOnly');
      if (this.hasActive && this.activeState === "stopping") return this.$t('scan.alreadyStopping');
      return "";
    },
    actionDisabled() {
      return !this.isAdmin || this.busy || (this.hasActive && this.activeState === "stopping");
    },
    primaryLabel() {
      if (this.busy) return this.hasActive ? this.$t('scan.stopping') : this.$t('scan.starting');
      if (this.hasActive) return this.activeState === "stopping" ? this.$t('scan.stopping') : this.$t('scan.stopScan');
      return this.$t('scan.startScan');
    },
    activeTitle() {
      const s = this.active;
      if (!s) return "";
      const state = this.stateOf(s);
      const pct = Math.round(this.pctOf(s));
      let title = this.$t('scan.activeLine', [String(s.id), this.stateLabel(s), String(pct)]);
      if (state === "running" || state === "paused") title += " · " + this.phaseText(s);
      return title;
    },
    intervalText() {
      return this.intervalLabel(this.schedule && this.schedule.interval_seconds);
    },
    nextRunText() {
      const s = this.schedule;
      if (!s || !s.auto_enabled || !s.next_auto_at) return "—";
      const target = toMs(s.next_auto_at);
      if (target === null) return "—";
      const diff = Math.max(0, Math.round((target - Date.now()) / 1000));
      const rel = diff < 60 ? this.$t('scan.auto.inSeconds', [String(diff)]) : diff < 3600 ? this.$t('scan.auto.inMinutes', [String(Math.round(diff / 60))]) : this.$t('scan.auto.inHours', [String(Math.round(diff / 3600))]);
      return formatDate(s.next_auto_at) + " (" + rel + ")";
    },
    lastRunText() {
      const s = this.schedule;
      if (!s || !s.last_auto_scan_at) return this.$t('scan.auto.never');
      return formatDate(s.last_auto_scan_at) + " (" + formatAgo(s.last_auto_scan_at) + ")";
    },
    latestFailure() {
      const first = this.scans && this.scans[0];
      if (!first || this.stateOf(first) !== "failed" || !first.error) return null;
      return first;
    },
    failureIsSentinel() {
      return /marker|sentinel|root/i.test(String((this.latestFailure && this.latestFailure.error) || ""));
    },
    failureTitle() {
      return this.latestFailure ? this.$t('scan.failure.title', [String(this.latestFailure.id)]) : "";
    },
    failureDescription() {
      const first = this.latestFailure;
      if (!first) return "";
      let text = String(first.error || "");
      text += " " + this.$t(this.failureIsSentinel ? 'scan.failure.sentinelHint' : 'scan.failure.hint');
      return text;
    },
  },
  created() {
    this.load(true);
    if (this.$store.state.token && !this.$store.state.system.stats) this.$store.dispatch("fetchStats").catch(() => {});
    this.schedulePoll();
  },
  mounted() {
    this.mountedFlag = true;
    document.addEventListener("visibilitychange", this.onVisibility);
  },
  beforeUnmount() {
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
    intervalLabel(seconds) {
      const s = Number(seconds);
      if (!isFinite(s) || s <= 0) return "—";
      if (s < 60) return this.$t('scan.auto.seconds', [String(Math.round(s))]);
      if (s < 3600) return this.$t('scan.auto.minutes', [String(Math.round(s / 60))]);
      if (s < 86400) return this.$t('scan.auto.hours', [String(Math.round(s / 3600))]);
      return this.$t('scan.auto.days', [String(Math.round(s / 86400))]);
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
      const state = this.stateOf(scan);
      const key = "scan.states." + state;
      return this.$te(key) ? this.$t(key) : (state || "unknown");
    },
    triggerLabel(trigger) {
      const key = "scan.trigger." + trigger;
      return this.$te(key) ? this.$t(key) : String(trigger || "—");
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
    phaseLabelRaw(raw) {
      if (!raw) return "";
      const key = "scan.phases." + raw;
      if (this.$te(key)) return this.$t(key);
      return String(raw).replace(/_/g, " ");
    },
    phaseText(scan) {
      if (!scan) return "";
      const state = this.stateOf(scan);
      if (state === "queued") return this.$t('scan.phases.queued');
      if (state === "stopping") return this.$t('scan.states.stopping');
      let base;
      if (scan.phase && KNOWN_PHASES.indexOf(scan.phase) !== -1) {
        base = this.phaseLabelRaw(scan.phase);
      } else {
        const pct = this.pctOf(scan);
        if (pct >= 100) base = this.$t('scan.phases.done');
        else if (pct >= 80) base = this.$t('scan.phases.verifying');
        else if (pct >= 60) base = this.$t('scan.phases.buildingConfigs');
        else base = this.$t('scan.phases.scanningFiles');
      }
      if (state === "paused") return base + " · " + this.$t('scan.states.paused');
      if (state === "stopped") return base + " · " + this.$t('scan.states.stopped');
      if (state === "failed") return base + " · " + this.$t('scan.states.failed');
      return base;
    },
    filesText(scan) {
      if (!scan) return "—";
      const done = scan.processed_files;
      const total = scan.total_files;
      if (done === null || done === undefined) return total === null || total === undefined ? "—" : "—/" + total;
      return total === null || total === undefined ? String(done) : done + "/" + total;
    },
    hasCounts(row) {
      return !!row && ["added_count", "updated_count", "missing_count", "removed_count", "unchanged_count"].some((k) => row[k] !== undefined && row[k] !== null);
    },
    countOf(row, key) {
      const n = Number(row && row[key]);
      return isFinite(n) && n > 0 ? n : 0;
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
    stopPolling() {
      if (this.timer) {
        clearTimeout(this.timer);
        this.timer = null;
      }
    },
    schedulePoll() {
      this.stopPolling();
      const delay = this.hasActive || this.busy ? 2000 : 5000;
      this.timer = setTimeout(async () => {
        if (this.mountedFlag && !document.hidden) await this.load(false);
        if (this.mountedFlag) this.schedulePoll();
      }, delay);
    },
    onVisibility() {
      if (!document.hidden && this.mountedFlag) this.load(false);
    },
    deriveActive() {
      return (this.scans || []).find((s) => this.isActiveState(this.stateOf(s))) || null;
    },
    async load(manual) {
      if (this.inFlight) return;
      this.inFlight = true;
      if (manual || !this.loadedOnce) this.loading = true;
      try {
        const scansRes = await this.$axios.get("scans");
        const scansBody = scansRes.data || {};
        const scansData = scansBody.data !== undefined ? scansBody.data : scansBody;
        let list = [];
        if (Array.isArray(scansData)) list = scansData;
        else if (scansData && Array.isArray(scansData.items)) list = scansData.items;
        else if (scansData && Array.isArray(scansData.scans)) list = scansData.scans;

        let activeApi;
        try {
          const activeRes = await this.$axios.get("scans/active");
          const ab = activeRes.data || {};
          const ad = ab.data !== undefined ? ab.data : ab;
          if (ad && typeof ad === "object" && ad.active !== undefined) activeApi = ad.active || null;
          else if (ad && typeof ad === "object" && !Array.isArray(ad)) activeApi = ad.id !== undefined || ad.state !== undefined ? ad : null;
          else activeApi = null;
        } catch (e) {
          activeApi = undefined;
        }

        let sched = null;
        let schedErr = "";
        try {
          const sres = await this.$axios.get("scans/schedule");
          const sb = sres.data || {};
          const sd = sb.data !== undefined ? sb.data : sb;
          if (sd && typeof sd === "object") sched = sd;
        } catch (e) {
          schedErr = errorMessage(e, this.$t('scan.auto.unavailable'));
        }

        this.scans = list;
        this.schedule = sched;
        this.scheduleError = sched ? "" : schedErr;
        const derived = this.deriveActive();
        this.active = activeApi === undefined ? derived : activeApi || derived || null;
        if (this.active && this.active.id !== undefined) {
          const row = this.scans.find((s) => s.id === this.active.id);
          if (row && ["running", "paused", "queued", "stopping"].indexOf(row.state) !== -1) {
            const rowPct = Number(row.percentage);
            const activePct = Number(this.active.percentage);
            if (isFinite(rowPct) && (!isFinite(activePct) || rowPct > activePct)) {
              this.active = Object.assign({}, this.active, { percentage: rowPct, phase: row.phase || this.active.phase });
            }
          }
        }
        this.loadError = "";
        this.loadedOnce = true;
      } catch (error) {
        this.loadError = errorMessage(error, this.$t('scan.loadError')) + (this.scans.length ? "" : " " + this.$t('scan.retryHint'));
      } finally {
        this.loading = false;
        this.inFlight = false;
      }
    },
    async onPrimary() {
      if (this.actionDisabled) return;
      if (this.hasActive) await this.stopScan();
      else await this.startScan();
    },
    async startScan() {
      if (this.busy) return;
      this.busy = true;
      try {
        await this.$axios.post("scans/start", {});
        this.$Message.success(this.$t('scan.toast.startRequested'));
      } catch (error) {
        const e = error && error.response ? error.response.data || {} : {};
        if (e.code === "scan_already_running") this.$Message.info(this.$t('scan.toast.alreadyRunning'));
        else this.$Message.error(errorMessage(error, this.$t('scan.toast.startFailed')));
      } finally {
        this.busy = false;
        await this.load(false);
        this.schedulePoll();
      }
    },
    async stopScan() {
      const scan = this.active || {};
      const pct = Math.round(this.pctOf(scan));
      const phase = this.phaseText(scan);
      let confirmed = false;
      try {
        await this.$confirm(
          this.$t('scan.confirmStop.body', [String(scan.id != null ? scan.id : "?"), String(pct), phase]),
          this.$t('scan.confirmStop.title'),
          { confirmButtonText: this.$t('scan.stopScan'), cancelButtonText: this.$t('common.cancel'), type: "warning", closeOnClickModal: false }
        );
        confirmed = true;
      } catch (e) {
        confirmed = false;
      }
      if (!confirmed) return;
      this.busy = true;
      try {
        await this.$axios.post("scans/stop", {});
        this.$Message.info(this.$t('scan.toast.stopRequested'));
      } catch (error) {
        const e = error && error.response ? error.response.data || {} : {};
        if (e.code === "no_active_scan") this.$Message.info(this.$t('scan.toast.noActive'));
        else this.$Message.error(errorMessage(error, this.$t('scan.toast.stopFailed')));
      } finally {
        this.busy = false;
        await this.load(false);
        this.schedulePoll();
      }
    },
    handleExpandChange(row, expandedRows) {
      const rows = Array.isArray(expandedRows) ? expandedRows : [];
      const open = rows.some((r) => r.id === row.id);
      this.expands = open ? [row.id] : [];
      if (open) this.fetchLog(row);
    },
    fetchLog(row) {
      if (!row || row.id === undefined) return;
      if (this.logs[row.id] !== undefined || this.logLoading[row.id]) return;
      this.logLoading[row.id] = true;
      this.logErrors[row.id] = false;
      this.$axios
        .get("scans/" + row.id)
        .then((res) => {
          const body = res.data || {};
          const d = body.data !== undefined ? body.data : body;
          this.logs[row.id] = (d && d.log) || row.log || "";
        })
        .catch(() => {
          this.logs[row.id] = row.log || "";
          this.logErrors[row.id] = true;
        })
        .then(() => {
          this.logLoading[row.id] = false;
        });
    },
    reloadLog(row) {
      this.logLoading[row.id] = false;
      this.logErrors[row.id] = false;
      delete this.logs[row.id];
      this.fetchLog(row);
    },
    logText(row) {
      const cached = this.logs[row.id];
      const text = cached !== undefined && cached !== null ? cached : row.log;
      return text && String(text).trim() ? text : this.$t('scan.log.empty');
    },
  },
};
</script>

<style scoped>
.scan-page { width: 100%; padding-bottom: 24px; }
.page-head { display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 12px; margin-bottom: 12px; }
.page-title { margin: 0 0 4px 0; }
.head-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.muted { color: var(--sf-text-secondary); font-size: 12px; }
.small { font-size: 11px; }
.mb { margin-bottom: 10px; }
.auto-card { margin-bottom: 12px; border-radius: 10px; background: var(--sf-surface); }
.auto-card >>> .el-card__body { padding: 10px 14px; }
.auto-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.auto-main { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.auto-title { font-weight: 500; font-size: 13px; color: var(--sf-ink); }
.auto-link { color: var(--sf-lime); font-size: 12px; text-decoration: none; }
.auto-link:hover { text-decoration: underline; }
.auto-meta { margin-top: 8px; font-size: 12px; color: var(--sf-ink); display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; }
.meta-sep { color: var(--sf-ash); }
.auto-sentinel { margin-left: 4px; color: var(--sf-text-secondary); white-space: nowrap; }
.auto-hint { margin-top: 6px; line-height: 1.6; }
.active-panel { border: 1px solid rgba(217, 119, 6, 0.24); border-radius: 10px; padding: 10px 14px; margin-bottom: 12px; background: var(--sf-warning-soft); }
.active-head { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 8px; }
.active-title { font-weight: 500; font-size: 13px; color: var(--sf-ink); }
.phase-text { margin-top: 2px; }
.counts { display: flex; flex-wrap: wrap; gap: 4px; }
.count-chip { display: inline-block; font-size: 11px; line-height: 16px; padding: 0 4px; border-radius: 3px; font-weight: 500; cursor: help; white-space: nowrap; }
.c-added { background: var(--sf-success-soft); color: var(--sf-success); }
.c-updated { background: var(--sf-info-soft); color: var(--sf-accent-hover); }
.c-missing { background: var(--sf-warning-soft); color: var(--sf-warning); }
.c-removed { background: var(--sf-danger-soft); color: var(--sf-danger); }
.c-unchanged { background: #f3f4f6; color: var(--sf-text-secondary); }
.log-wrap { padding: 4px 12px 8px; }
.log-wrap h5 { margin: 4px 0 6px; }
.scan-log { white-space: pre-wrap; word-break: break-word; max-height: 340px; overflow: auto; background: #f3f4f6; border: 1px solid var(--sf-border); color: var(--sf-ink); padding: 10px 12px; border-radius: 8px; font-size: 12px; line-height: 1.5; margin: 0; }
.row-error { color: var(--sf-danger); font-size: 11px; margin-top: 2px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 220px; }
.empty-state { text-align: center; padding: 36px 20px; color: var(--sf-text-secondary); }
.empty-state i { font-size: 32px; color: var(--sf-border-strong); }
.empty-title { font-size: 14px; font-weight: 500; margin: 10px 0 6px; color: var(--sf-ink); }
@media (max-width: 600px) {
  .page-head { align-items: stretch; }
  .head-actions { width: 100%; }
  .auto-meta { flex-direction: column; align-items: flex-start; }
  .meta-sep { display: none; }
}
</style>
