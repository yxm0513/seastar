<template>
  <div class="setting-page">
    <div class="page-head">
      <div>
        <h3 class="page-title">{{ $t('settings.title') }}</h3>
        <div class="muted">
          {{ $t('settings.subtitle') }}
          <span v-if="revision !== null"> · {{ $t('settings.revision', [String(revision)]) }}</span>
        </div>
      </div>
      <div v-if="isAdmin" class="head-actions">
        <el-button
          size="small"
          :loading="loading"
          :disabled="saving || dirty"
          :title="dirty ? $t('settings.unsavedTitle') : ''"
          @click="load"
        >{{ $t('common.refresh') }}</el-button>
      </div>
    </div>

    <el-alert
      v-if="!isAdmin"
      type="error"
      :title="$t('settings.adminRequired')"
      :closable="false"
      show-icon
      class="mb"
    />

    <div v-if="loadError" class="load-error">
      <el-alert type="error" :title="loadError" :closable="false" show-icon />
      <el-button size="small" class="retry-btn" @click="load">{{ $t('common.retry') }}</el-button>
    </div>

    <el-alert
      v-if="conflict"
      type="warning"
      :title="$t('settings.conflict')"
      :closable="false"
      show-icon
      class="mb"
    >
    </el-alert>
    <div v-if="conflict" class="conflict-actions">
      <el-button size="small" type="primary" plain @click="reloadAfterConflict">{{ $t('settings.reload') }}</el-button>
    </div>

    <el-alert
      v-if="saveError"
      type="error"
      :title="saveError"
      :closable="false"
      show-icon
      class="mb"
    />
    <el-alert
      v-if="dirty && !conflict"
      type="info"
      :title="$t('settings.unsavedBar', [String(changedKeys.length)])"
      :closable="false"
      class="mb"
    />
    <el-alert
      v-if="savedNote"
      type="success"
      :title="savedNote"
      :closable="false"
      show-icon
      class="mb"
    />

    <div v-if="advancedCount" class="advanced-toggle">
      <el-button text size="small" @click="showAdvanced = !showAdvanced">
        <i :class="showAdvanced ? 'fas fa-chevron-up' : 'fas fa-chevron-down'"></i>
        {{ showAdvanced ? $t('settings.hideAdvanced') : $t('settings.showAdvanced', [String(advancedCount)]) }}
      </el-button>
      <span v-if="advancedErrorKeys.length && !showAdvanced" class="muted">· {{ $t('settings.advancedRevealed') }}</span>
    </div>

    <div v-loading="loading" class="groups-wrap">
      <el-card
        v-for="group in groups"
        :key="group.key"
        class="group-card"
        shadow="never"
      >
        <template #header><div class="group-head">
          <div class="group-title">{{ group.title }}</div>
          <div class="muted">{{ group.description }}</div>
        </div></template>
        <el-form label-position="top" size="small" @submit.prevent>
          <el-form-item
            v-for="field in group.fields"
            :key="field.key"
            :error="displayErrors[field.key]"
            class="field-item"
          >
            <div class="field-label">{{ field.label }}</div>
            <div class="field-control">
              <el-switch
                v-if="field.type === 'bool'"
                v-model="values[field.key]"
                @change="onFieldInput(field)"
              />
              <el-select
                v-else-if="field.type === 'enum'"
                v-model="values[field.key]"
                size="small"
                class="control-enum"
                @change="onFieldInput(field)"
              >
                <el-option
                  v-for="opt in field.options"
                  :key="opt.value"
                  :label="opt.label"
                  :value="opt.value"
                />
              </el-select>
              <el-input-number
                v-else-if="field.type === 'number'"
                v-model="values[field.key]"
                size="small"
                controls-position="right"
                class="control-number"
                :min="field.min === null ? -Infinity : field.min"
                :max="field.max === null ? Infinity : field.max"
                :step="field.step"
                :precision="field.precision"
                @change="onFieldInput(field)"
              />
              <HostIpSelect
                v-else-if="field.key === 'network.public_ip'"
                v-model="values[field.key]"
                :placeholder="field.placeholder || ''"
                @change="onFieldInput(field)"
              />
              <el-input
                v-else
                v-model="values[field.key]"
                size="small"
                clearable
                class="control-text"
                :placeholder="field.placeholder || ''"
                @input="onFieldInput(field)"
              />
              <span v-if="field.unit" class="unit">{{ field.unit }}</span>
            </div>
            <div class="field-help">
              <span v-if="field.defaultText !== ''">{{ $t('settings.default') }}: {{ field.defaultText }}</span>
              <span v-if="field.applyText"> · {{ field.applyText }}</span>
              <span v-if="field.help"> · {{ field.help }}</span>
              <span v-if="field.key === 'governance.mode'" class="help-strong"> · {{ $t('settings.governanceModeHint') }}</span>
            </div>
          </el-form-item>
        </el-form>
      </el-card>

      <div
        v-if="!loading && !groups.length && !loadError"
        class="empty-state"
      >
        {{ $t('settings.empty') }}
      </div>
    </div>

    <div v-if="groups.length" class="save-bar">
      <span class="muted">
        {{ dirty ? $t('settings.unsavedCount', [String(changedKeys.length)]) : $t('settings.noChanges') }}
        <span v-if="clientErrorCount"> · {{ $t('settings.fieldErrors', [String(clientErrorCount)]) }}</span>
      </span>
      <div>
        <el-button size="small" :disabled="!dirty || saving || !isAdmin" @click="discard">{{ $t('common.discard') }}</el-button>
        <el-button size="small" type="primary" :loading="saving" :disabled="!canSave || !isAdmin" @click="save">{{ $t('settings.save') }}</el-button>
      </div>
    </div>
  </div>
</template>

<script>
import { ElMessage as Message } from "element-plus";
import { apiError, errorMessage } from "../../utils/api";
import HostIpSelect from "../HostIpSelect.vue";

const GROUPS = [
  {
    key: "network",
    title: "Network & RTSP",
    description: "Advertised address and port ranges used by new engine instances.",
  },
  {
    key: "ffserver",
    title: "Engine capacity",
    description: "Limits for engine processes, streams, readers and publishers. Counts are hard limits; alert thresholds only set levels.",
  },
  {
    key: "storage",
    title: "Storage",
    description: "Video library root and disk headroom.",
  },
  {
    key: "scan",
    title: "Scan",
    description: "Automatic scan scheduling, startup behavior and safety rails (sentinel marker, missing-file grace).",
  },
  {
    key: "upload",
    title: "Uploads",
    description: "Browser upload limits and cleanup for resumable chunked uploads.",
  },
  {
    key: "alerts",
    title: "Alerts",
    description: "Percentage thresholds for warnings/criticals. Warning must be below critical. 100% capacity is always a hard limit.",
  },
  {
    key: "governance",
    title: "Resource governance",
    description: "How the governor samples, paces and enforces resource limits. Observe is a safe kill switch: it reports only and never blocks due to thresholds.",
  },
  {
    key: "security",
    title: "Security",
    description: "Account and access controls for this instance.",
  },
];

const GROUP_ORDER = GROUPS.map((g) => g.key);

const LABELS = {
  "network.public_ip": "Public IP / hostname",
  "network.rtsp_port_start": "First RTSP port",
  "network.status_port_start": "First status port",
  "network.egress_budget_mbps": "Egress bandwidth budget",
  "ffserver.max_instances": "Max engine instances",
  "ffserver.max_streams_per_instance": "Max streams per instance",
  "ffserver.max_readers_per_stream": "Max readers per stream",
  "ffserver.max_active_streams": "Max active streams (publishers)",
  "ffserver.drain_timeout_seconds": "Drain grace period",
  "storage.video_root": "Video library root",
  "storage.min_free_gb": "Minimum free disk space",
  "storage.trash_retention_days": "Trash retention",
  "scan.auto_enabled": "Automatic scans",
  "scan.interval_seconds": "Scan interval",
  "scan.on_startup": "Scan on startup",
  "scan.require_root_marker": "Require root sentinel marker",
  "scan.missing_grace_seconds": "Missing-file grace period",
  "upload.enabled": "Enable uploads",
  "upload.max_file_size_gb": "Max upload file size",
  "upload.session_retention_hours": "Incomplete upload retention",
  "governance.mode": "Resource response mode",
  "governance.sample_interval_s": "Sample interval",
  "governance.sustain_s": "Sustain time before raising a level",
  "governance.recover_s": "Recovery time before lowering a level",
  "governance.cooldown_s": "Action cooldown",
  "governance.hysteresis_pct": "Hysteresis (exit band)",
  "governance.scan_pause_at": "Refuse / pause scans at",
  "governance.scan_probe_budget_per_min": "Scan probe budget",
  "governance.scan_yield_ms": "Scan yield between files",
  "governance.evict_at": "Evict idle instances at",
  "governance.evict_high_priority": "Reserved: allow evicting high-priority instances",
  "governance.auto_shrink_empty": "Auto-reclaim idle engine instances",
  "security.registration_enabled": "Allow self-registration",
};

const NOTES = {
  "network.public_ip": "Advertised host in rtsp:// URLs. Changing it rewrites existing URLs immediately; no scheme, port or path.",
  "network.rtsp_port_start": "First RTSP port for new engine instances. Existing instances keep their ports.",
  "network.status_port_start": "Loopback status API port start for new instances (0 disables status scraping).",
  "network.egress_budget_mbps": "100% denominator for bandwidth alerts and the egress shaping target.",
  "ffserver.max_instances": "Hard cap on engine processes. Limit changes affect admission; existing instances keep their ports until restarted.",
  "ffserver.max_streams_per_instance": "Max streams per engine config. Applies to new assignments/configs; existing configs keep their paths.",
  "ffserver.max_readers_per_stream": "MediaMTX maxReaders per stream path.",
  "ffserver.max_active_streams": "Maximum simultaneously active publishers; extra streams wait as pending until a slot frees.",
  "ffserver.drain_timeout_seconds": "Grace period for Drain actions before an engine is stopped.",
  "storage.video_root": "Absolute path scanned for videos and used for the disk budget. Applies to subsequent scans; records under other roots are not pruned.",
  "storage.min_free_gb": "Hard free-space reserve on the video filesystem.",
  "storage.trash_retention_days": "Days deleted files are kept under <video_root>/deleted.",
  "scan.auto_enabled": "Agent runs incremental scans on the interval below when idle. Off = manual scans only.",
  "scan.interval_seconds": "Delay between automatic scans (30 s – 24 h). Manual scans do not reset the schedule.",
  "scan.on_startup": "Run an automatic scan shortly after the agent starts.",
  "scan.require_root_marker": "Require <video_root>/.seastart-root before auto scans can prune. Manual scans create it on first use; without it auto scans fail safely without pruning.",
  "scan.missing_grace_seconds": "Keep a missing file's record/URL for this long before removing it (0 = remove immediately). Protects against transient NFS/mount hiccups.",
  "upload.enabled": "Allow admins to upload videos in the browser. Uploads are chunked, resumable and ingested by the agent.",
  "upload.max_file_size_gb": "Maximum size per upload session.",
  "upload.session_retention_hours": "How long incomplete upload sessions are kept before cleanup.",
  "governance.mode": "Kill switch: Observe reports only.",
  "governance.sample_interval_s": "How often metrics are sampled.",
  "governance.sustain_s": "How long a higher level must persist before it is raised; 0 = next sample.",
  "governance.recover_s": "How long values must stay below the exit band before the level drops.",
  "governance.cooldown_s": "Minimum gap between automated actions.",
  "governance.hysteresis_pct": "Exit band width in percentage points; exit at threshold minus hysteresis.",
  "governance.scan_pause_at": "Lowest level at which scans are refused and a running scan pauses at a file boundary.",
  "governance.scan_probe_budget_per_min": "Rate limit for ffprobe/thumbnail/md5 subprocesses; reduced under load.",
  "governance.scan_yield_ms": "Sleep between processed files; increased under load.",
  "governance.evict_at": "Lowest level at which auto mode may stop an idle instance.",
  "governance.evict_high_priority": "Reserved in v1; no priority UI.",
  "governance.auto_shrink_empty": "Idle instances are reclaimed after the grace period (at least one instance is kept).",
  "security.registration_enabled": "Allow visitors to create standard accounts from the login page. New accounts are never admins.",
};

const ENUM_FALLBACKS = {
  "governance.mode": ["observe", "manual", "auto"],
  "governance.scan_pause_at": ["never", "warn", "crit"],
  "governance.evict_at": ["never", "crit"],
};

const APPLY_TEXT = {
  live: "Applies immediately",
  new_instances: "Applies to new instances",
  new_streams: "Applies to new streams",
  restart: "Requires restart of affected instances",
  next_scan: "Applies to the next scan",
};

function normalizeApply(value) {
  const s = String(value || "").toLowerCase();
  if (APPLY_TEXT[s]) return APPLY_TEXT[s];
  if (s === "new_streams" || s === "new_stream") return "Applies to new streams";
  if (s === "new_instances" || s === "new_instances_only" || s === "new_instance") return "Applies to new instances";
  if (s === "next_scan" || s === "new_scans") return "Applies to the next scan";
  if (s === "restart" || s === "restart_required") return "Requires restart of affected instances";
  if (s === "live" || s === "immediate") return "Applies immediately";
  return value ? String(value) : "";
}

function applyCode(value) {
  const s = String(value || "").toLowerCase();
  if (s === "live" || s === "immediate") return "live";
  if (s === "new_streams" || s === "new_stream") return "new_streams";
  if (s === "new_instances" || s === "new_instances_only" || s === "new_instance") return "new_instances";
  if (s === "next_scan" || s === "new_scans" || s === "new_scan") return "new_scans";
  if (s === "restart" || s === "restart_required") return "restart";
  return "";
}

function prettyKey(key) {
  const tail = String(key).split(".").pop() || String(key);
  return tail
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function labelFor(key) {
  if (LABELS[key]) return LABELS[key];
  const m = /^alerts\.(\w+)_(warn|crit)_pct$/.exec(key);
  if (m) {
    const names = {
      cpu: "CPU",
      mem: "Memory",
      disk: "Disk",
      bw: "Bandwidth",
      clients: "Client connections",
      capacity: "Capacity",
    };
    return (names[m[1]] || m[1]) + " " + (m[2] === "warn" ? "warning" : "critical") + " threshold";
  }
  return prettyKey(key);
}

function unitFor(key, schemaUnit) {
  if (schemaUnit) return schemaUnit;
  if (/_pct$/.test(key)) return "pct";
  if (/_mbps$/.test(key)) return "mbps";
  if (/_kbit_per_instance$/.test(key)) return "kbit/s";
  if (/_seconds$/.test(key) || /_s$/.test(key)) return "seconds";
  if (/_ms$/.test(key)) return "milliseconds";
  if (/_hours$/.test(key)) return "hours";
  if (/_gb$/.test(key)) return "gigabytes";
  if (/_days$/.test(key)) return "days";
  if (/_instances$/.test(key)) return "processes";
  if (/_streams_per_instance$/.test(key)) return "streams";
  if (/_readers_per_stream$/.test(key)) return "readers";
  if (/_active_streams$/.test(key)) return "publishers";
  if (/_per_min$/.test(key)) return "probesPerMin";
  if (/_port_start$/.test(key)) return "ports";
  return "";
}

function inferType(key, value) {
  if (key === "governance.mode" || key === "governance.scan_pause_at" || key === "governance.evict_at") return "enum";
  if (typeof value === "boolean" || key === "governance.evict_high_priority") return "bool";
  if (typeof value === "number") return "number";
  return "string";
}

function normalizeOptions(raw, key) {
  let list = raw;
  if (list && !Array.isArray(list) && typeof list === "object") {
    // {value: label} maps are accepted as well.
    list = Object.keys(list).map((k) => ({ value: k, label: String(list[k]) }));
  }
  if ((!list || !list.length) && ENUM_FALLBACKS[key]) list = ENUM_FALLBACKS[key];
  return (list || []).map((opt) => {
    if (opt !== null && typeof opt === "object") {
      return {
        value: opt.value !== undefined ? opt.value : opt,
        label: String(opt.label !== undefined ? opt.label : opt.value),
      };
    }
    return { value: opt, label: String(opt) };
  });
}

function groupFor(schemaGroup, key) {
  const prefix = String(key).split(".")[0];
  const g = String(schemaGroup || prefix || "").toLowerCase();
  if (g.indexOf("net") !== -1) return "network";
  if (g.indexOf("ff") !== -1 || g.indexOf("engine") !== -1) return "ffserver";
  if (g.indexOf("stor") !== -1 || g.indexOf("disk") !== -1) return "storage";
  if (g.indexOf("alert") !== -1) return "alerts";
  if (g.indexOf("govern") !== -1 || g.indexOf("resource") !== -1) return "governance";
  return prefix || "other";
}

export default {
  name: "Setting",
  components: { HostIpSelect },
  data() {
    return {
      loading: false,
      saving: false,
      values: {},
      defaults: {},
      schema: [],
      revision: null,
      snapshot: "{}",
      serverErrors: {},
      saveError: "",
      savedNote: "",
      conflict: false,
      loadError: "",
      hasLoaded: false,
      showAdvanced: false,
    };
  },
  computed: {
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
    fields() {
      return (this.schema || []).map((entry) => this.buildField(entry));
    },
    flatFields() {
      return this.fields;
    },
    advancedKeys() {
      const map = {};
      this.fields.forEach((f) => {
        if (f.advanced) map[f.key] = true;
      });
      return map;
    },
    advancedCount() {
      return this.fields.filter((f) => f.advanced).length;
    },
    advancedErrorKeys() {
      const errors = this.displayErrors || {};
      return Object.keys(errors).filter((k) => this.advancedKeys[k]);
    },
    effectiveShowAdvanced() {
      return this.showAdvanced || this.advancedErrorKeys.length > 0;
    },
    groups() {
      const buckets = {};
      const showAdvanced = this.effectiveShowAdvanced;
      this.fields.forEach((field) => {
        if (field.advanced && !showAdvanced) return;
        const key = field.groupKey;
        if (!buckets[key]) buckets[key] = [];
        buckets[key].push(field);
      });
      const out = [];
      GROUP_ORDER.forEach((g) => {
        if (buckets[g] && buckets[g].length) {
          const meta = GROUPS.find((x) => x.key === g) || { key: g, title: g, description: "" };
          const titleKey = "settings.groups." + g;
          const descKey = "settings.groupDesc." + g;
          out.push({
            key: g,
            title: this.$te(titleKey) ? this.$t(titleKey) : meta.title,
            description: this.$te(descKey) ? this.$t(descKey) : meta.description,
            fields: buckets[g],
          });
        }
      });
      Object.keys(buckets).forEach((g) => {
        if (GROUP_ORDER.indexOf(g) !== -1) return;
        out.push({
          key: g,
          title: g === "other" ? this.$t("settings.other") : prettyKey(g),
          description: "",
          fields: buckets[g],
        });
      });
      return out;
    },
    changedKeys() {
      let snap = {};
      try {
        snap = JSON.parse(this.snapshot || "{}");
      } catch (e) {
        snap = {};
      }
      const keys = {};
      Object.keys(this.values || {}).forEach((k) => {
        keys[k] = true;
      });
      Object.keys(snap || {}).forEach((k) => {
        keys[k] = true;
      });
      return Object.keys(keys).filter(
        (k) => JSON.stringify(this.values[k]) !== JSON.stringify(snap[k])
      );
    },
    dirty() {
      return this.changedKeys.length > 0;
    },
    clientFieldErrors() {
      return this.validateValues();
    },
    serverFieldErrors() {
      const out = {};
      Object.keys(this.serverErrors || {}).forEach((k) => {
        const key = String(k).replace(/^values\./, "");
        out[key] = this.serverErrors[k];
      });
      return out;
    },
    displayErrors() {
      return Object.assign({}, this.clientFieldErrors, this.serverFieldErrors);
    },
    clientErrorCount() {
      return Object.keys(this.clientFieldErrors).length;
    },
    canSave() {
      return (
        this.isAdmin &&
        this.dirty &&
        !this.saving &&
        !this.conflict &&
        this.clientErrorCount === 0
      );
    },
  },
  beforeRouteLeave(to, from, next) {
    if (!this.dirty) return next();
    this.$confirm(
      this.$t('settings.leaveBody'),
      this.$t('settings.unsavedTitle'),
      {
        confirmButtonText: this.$t('settings.leaveConfirm'),
        cancelButtonText: this.$t('settings.stay'),
        type: "warning",
        closeOnClickModal: false,
      }
    )
      .then(() => next())
      .catch(() => next(false));
  },
  created() {
    this.load();
  },
  methods: {
    buildField(entry) {
      const key = entry.key;
      const rawType = String(entry.type || "").toLowerCase();
      const sample =
        this.values[key] !== undefined
          ? this.values[key]
          : entry.default !== undefined
          ? entry.default
          : this.defaults[key];
      let type = "string";
      if (
        rawType === "bool" ||
        rawType === "boolean" ||
        typeof sample === "boolean" ||
        key === "governance.evict_high_priority"
      ) {
        type = "bool";
      } else if (
        ["enum", "select", "choice", "string_enum", "options"].indexOf(rawType) !== -1 ||
        entry.options ||
        entry.enum ||
        ENUM_FALLBACKS[key]
      ) {
        type = "enum";
      } else if (
        ["int", "integer", "number", "float", "double", "percent"].indexOf(rawType) !== -1 ||
        typeof sample === "number"
      ) {
        type = "number";
      }
      const integer =
        rawType === "int" ||
        rawType === "integer" ||
        (type === "number" && typeof sample === "number" && Math.floor(sample) === sample && rawType !== "number" && rawType !== "float" && rawType !== "double");
      const unitCode = unitFor(key, entry.unit);
      const unit = unitCode
        ? this.$te("settings.units." + unitCode)
          ? this.$t("settings.units." + unitCode)
          : unitCode
        : "";
      const defaultValue =
        entry.default !== undefined ? entry.default : this.defaults[key];
      let options = [];
      if (type === "enum") options = normalizeOptions(entry.options || entry.enum, key);
      const mapKey = String(key).replace(/\./g, "_");
      const helpKey = "settings.help." + mapKey;
      let help = this.$te(helpKey)
        ? this.$t(helpKey)
        : NOTES[key] || entry.help || entry.description || "";
      if (/^alerts\./.test(key) && !help) {
        const akey =
          key === "alerts.capacity_warn_pct" || key === "alerts.capacity_crit_pct"
            ? "settings.help.alertsCapacity"
            : "settings.help.alertsOther";
        help = this.$te(akey)
          ? this.$t(akey)
          : key === "alerts.capacity_warn_pct" || key === "alerts.capacity_crit_pct"
          ? "Stream-slot capacity level; full at 100% is always hard and not editable."
          : "Warning/critical threshold; must be below the critical value and at most 99%.";
      }
      let rawApply = entry.apply || entry.applies_to || entry.scope || "";
      if (!rawApply) {
        if (key === "network.public_ip") rawApply = "live";
        else if (/^network\./.test(key)) rawApply = "new_instances";
        else if (/^storage\./.test(key) || /^scan\./.test(key)) rawApply = "new_scans";
        else rawApply = "live";
      }
      const applyKind = applyCode(rawApply);
      const applyText =
        applyKind && this.$te("settings.apply." + applyKind)
          ? this.$t("settings.apply." + applyKind)
          : normalizeApply(rawApply);
      const labelKey = "settings.fields." + mapKey;
      const label = this.$te(labelKey)
        ? this.$t(labelKey)
        : entry.label || labelFor(key);
      return {
        key,
        label,
        advanced: !!entry.advanced,
        type,
        integer,
        min: entry.min !== undefined && entry.min !== null ? Number(entry.min) : null,
        max: entry.max !== undefined && entry.max !== null ? Number(entry.max) : null,
        step: integer ? 1 : 0.1,
        precision: undefined,
        options,
        unit,
        placeholder: entry.placeholder || "",
        help,
        applyText,
        defaultText: this.formatDefault(defaultValue, type, unit, options),
        groupKey: groupFor(entry.group, key),
      };
    },
    formatDefault(value, type, unit, options) {
      if (value === undefined || value === null || value === "") return "";
      if (type === "bool") {
        return value ? this.$t("settings.enabled") : this.$t("settings.disabled");
      }
      if (type === "enum") {
        const found = (options || []).find((o) => o.value === value);
        return found ? found.label : String(value);
      }
      const text = String(value);
      return unit ? text + " " + unit : text;
    },
    validateValues() {
      const errors = {};
      const values = this.values || {};
      const fields = this.flatFields || [];
      fields.forEach((field) => {
        const key = field.key;
        const v = values[key];
        if (v === undefined || v === null) {
          errors[key] = this.$t("settings.validation.required");
          return;
        }
        if (field.type === "bool") return;
        if (field.type === "number") {
          const n = Number(v);
          if (v === "" || !isFinite(n)) {
            errors[key] = this.$t("settings.validation.number");
            return;
          }
          if (field.integer && Math.floor(n) !== n) {
            errors[key] = this.$t("settings.validation.integer");
            return;
          }
          if (field.min !== null && n < field.min) {
            errors[key] = this.$t("settings.validation.min", [String(field.min)]);
            return;
          }
          if (field.max !== null && n > field.max) {
            errors[key] = this.$t("settings.validation.max", [String(field.max)]);
            return;
          }
        } else if (field.type === "enum") {
          if (field.options && field.options.length && !field.options.some((o) => o.value === v)) {
            errors[key] = this.$t("settings.validation.option");
            return;
          }
        } else {
          const s = String(v).trim();
          if (!s) {
            errors[key] = this.$t("settings.validation.required");
            return;
          }
          if (key === "network.public_ip" && /[:/\s]/.test(s)) {
            errors[key] = this.$t("settings.validation.host");
            return;
          }
          if (key === "storage.video_root" && s.charAt(0) !== "/") {
            errors[key] = this.$t("settings.validation.absolutePath");
            return;
          }
        }
        if (field.type === "number" && key === "network.rtsp_port_start") {
          const n = Number(v);
          if (n < 1024 || n > 65000) errors[key] = this.$t("settings.validation.portRange");
        }
        if (field.type === "number" && key === "network.status_port_start") {
          const n = Number(v);
          if (n !== 0 && (n < 1024 || n > 65000)) errors[key] = this.$t("settings.validation.statusPortRange");
        }
      });
      // Cross-field checks: warning < critical for every *_warn_pct / *_crit_pct pair.
      Object.keys(values).forEach((key) => {
        if (!/_warn_pct$/.test(key)) return;
        const critKey = key.replace(/_warn_pct$/, "_crit_pct");
        if (!(critKey in values)) return;
        const w = Number(values[key]);
        const c = Number(values[critKey]);
        if (isFinite(w) && isFinite(c) && w >= c) {
          errors[key] = this.$t("settings.validation.warnCrit", [String(c)]);
          errors[critKey] = this.$t("settings.validation.critWarn", [String(w)]);
        }
      });
      Object.keys(values).forEach((key) => {
        if (!/_crit_pct$/.test(key)) return;
        const n = Number(values[key]);
        if (isFinite(n) && n > 99 && key.indexOf("capacity") === -1) {
          errors[key] = this.$t("settings.validation.critMax");
        }
        if (isFinite(n) && n >= 100 && key.indexOf("capacity") !== -1) {
          errors[key] = this.$t("settings.validation.capacityCrit");
        }
      });
      return errors;
    },
    onFieldInput(field) {
      if (this.serverErrors && Object.keys(this.serverErrors).length) {
        this.serverErrors = {};
      }
      if (this.saveError) this.saveError = "";
      if (this.savedNote) this.savedNote = "";
      // Trigger reactivity for validation of linked fields (e.g. warn/crit pairs).
      this.$forceUpdate();
      return field;
    },
    normalizeResponse(body) {
      const d = body && body.data && typeof body.data === "object" ? body.data : body || {};
      return {
        values: Object.assign({}, d.values || {}),
        defaults: Object.assign({}, d.defaults || {}),
        schema: Array.isArray(d.schema) ? d.schema : [],
        revision: d.revision !== undefined ? d.revision : null,
      };
    },
    buildSchema(rawSchema, values, defaults) {
      const seen = {};
      const out = [];
      (rawSchema || []).forEach((entry) => {
        if (!entry) return;
        const key = entry.key || entry.name;
        if (!key || seen[key]) return;
        seen[key] = true;
        out.push(Object.assign({}, entry, { key }));
      });
      // Be tolerant if the API adds a value/default without a schema entry.
      Object.keys(Object.assign({}, defaults, values)).forEach((key) => {
        if (seen[key]) return;
        seen[key] = true;
        const sampleNorm = values[key] !== undefined ? values[key] : defaults[key];
        out.push({
          key,
          type: inferType(key, sampleNorm),
          default: defaults[key],
          min: undefined,
          max: undefined,
          options: ENUM_FALLBACKS[key] || undefined,
          group: key.split(".")[0],
          apply: undefined,
          synthetic: true,
        });
      });
      return out;
    },
    async load() {
      if (this.loading) return;
      this.loading = true;
      this.loadError = "";
      try {
        const res = await this.$axios.get("settings");
        const parsed = this.normalizeResponse(res.data || {});
        this.values = parsed.values;
        this.defaults = parsed.defaults;
        this.schema = this.buildSchema(parsed.schema, parsed.values, parsed.defaults);
        this.revision = parsed.revision;
        this.snapshot = JSON.stringify(this.values);
        this.serverErrors = {};
        this.saveError = "";
        this.savedNote = "";
        this.conflict = false;
        this.hasLoaded = true;
      } catch (error) {
        this.loadError = errorMessage(error, this.$t('settings.loadError'));
      } finally {
        this.loading = false;
      }
    },
    async reloadAfterConflict() {
      await this.load();
      if (!this.loadError) {
        this.$Message.info(this.$t('settings.reloaded'));
      }
    },
    async discard() {
      if (!this.dirty) return;
      try {
        await this.$confirm(
          this.$t('settings.discardBody'),
          this.$t('settings.discardTitle'),
          {
            confirmButtonText: this.$t('common.discard'),
            cancelButtonText: this.$t('settings.stay'),
            type: "warning",
            closeOnClickModal: false,
          }
        );
      } catch (e) {
        return;
      }
      try {
        this.values = JSON.parse(this.snapshot || "{}");
      } catch (e) {
        this.values = {};
      }
      this.serverErrors = {};
      this.saveError = "";
      this.savedNote = "";
      this.conflict = false;
    },
    async save() {
      if (this.saving) return;
      if (this.clientErrorCount > 0) {
        this.$Message.warning(this.$t('settings.fixErrors'));
        return;
      }
      const changes = {};
      this.changedKeys.forEach((key) => {
        changes[key] = this.values[key];
      });
      if (!Object.keys(changes).length) return;
      this.saving = true;
      this.saveError = "";
      this.savedNote = "";
      this.serverErrors = {};
      this.conflict = false;
      try {
        const payload = { values: changes };
        if (this.revision !== null && this.revision !== undefined) payload.revision = this.revision;
        const res = await this.$axios.put("settings", payload);
        const parsed = this.normalizeResponse(res.data || {});
        this.values = parsed.values;
        this.defaults = parsed.defaults;
        this.schema = this.buildSchema(
          parsed.schema && parsed.schema.length ? parsed.schema : this.schema,
          parsed.values,
          parsed.defaults
        );
        if (parsed.revision !== null && parsed.revision !== undefined) {
          this.revision = parsed.revision;
        } else if (typeof this.revision === "number") {
          this.revision += 1;
        }
        this.snapshot = JSON.stringify(this.values);
        this.savedNote = this.$t('settings.savedNote');
        this.$Message.success(this.$t('settings.savedToast'));
      } catch (error) {
        const e = apiError(error);
        const isConflict =
          e.status === 409 || e.code === "revision_conflict" || e.code === "conflict";
        if (isConflict) {
          this.conflict = true;
          Message.warning(this.$t('settings.conflictToast'));
        } else if (e.errors && e.errors.length) {
          const mapped = {};
          e.errors.forEach((item) => {
            const key = String(item.field || "").replace(/^values\./, "");
            if (key && !mapped[key]) {
              const code = String(item.code || "");
              const ck = "settings.serverErrors." + code;
              mapped[key] = code && this.$te(ck)
                ? this.$t(ck)
                : (item.msg || this.$t("settings.invalidValue"));
            }
          });
          this.serverErrors = mapped;
          this.saveError =
            e.message || this.$t('settings.rejected');
        } else {
          this.saveError = errorMessage(error, this.$t('settings.saveError'));
        }
      } finally {
        this.saving = false;
      }
    },
  },
};
</script>

<style scoped>
.setting-page {
  width: 100%;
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
  color: var(--sf-text-secondary);
  font-size: 12px;
}
.mb {
  margin-bottom: 10px;
}
.groups-wrap {
  min-height: 80px;
}
.group-card {
  margin-bottom: 14px;
  border-radius: var(--sf-radius-lg);
}
.group-head {
  line-height: 1.5;
}
.group-title {
  font-weight: 500;
  font-size: 14px;
  color: var(--sf-ink);
  margin-bottom: 2px;
}
.field-item {
  margin-bottom: 16px;
}
.field-item :deep(.el-form-item__content) {
  display: block;
  line-height: 1.5;
}
.field-label {
  font-size: 13px;
  font-weight: 500;
  margin-bottom: 6px;
  color: var(--sf-ink);
}
.field-control {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.control-number {
  width: 170px;
}
.control-enum {
  width: 260px;
}
.control-text {
  width: 380px;
  max-width: 100%;
}
.unit {
  color: var(--sf-ink);
  font-size: 12px;
}
.field-help {
  color: var(--sf-text-secondary);
  font-size: 12px;
  line-height: 1.5;
  margin-top: 5px;
  max-width: 760px;
}
.help-strong {
  color: var(--sf-ink);
}
.load-error {
  margin-bottom: 10px;
}
.retry-btn {
  margin-top: 6px;
}
.conflict-actions {
  margin: -4px 0 10px 0;
}
.advanced-toggle {
  margin: 0 0 8px 2px;
  display: flex;
  align-items: center;
  gap: 6px;
}
.advanced-toggle .el-button i {
  margin-right: 6px;
  font-size: 11px;
}
.save-bar {
  position: sticky;
  bottom: 0;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  margin-top: 6px;
  background: var(--sf-surface-2);
  border: 1px solid var(--sf-border);
  border-radius: 10px;
  box-shadow: 0 -8px 24px rgba(0, 0, 0, 0.06);
  z-index: 5;
}
.save-bar :deep(.el-button + .el-button) {
  margin-left: 0;
}
.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.empty-state {
  text-align: center;
  padding: 40px 20px;
  color: var(--sf-text-secondary);
}
@media (max-width: 700px) {
  .page-head {
    flex-direction: column;
  }
  .head-actions {
    width: 100%;
  }
  .field-control {
    flex-wrap: wrap;
  }
  .control-number,
  .control-enum,
  .control-text {
    flex: 1 1 150px;
    width: auto;
    min-width: 0;
    max-width: 100%;
  }
  .unit {
    flex: 0 0 auto;
  }
  .save-bar {
    flex-direction: column;
    align-items: stretch;
    gap: 8px;
  }
  .save-bar > div {
    display: flex;
    gap: 8px;
  }
  .save-bar .el-button {
    flex: 1;
  }
}
</style>
