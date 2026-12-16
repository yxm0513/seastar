<template>
  <div class="system-banner-wrap" v-if="alerts.length">
    <el-alert
      v-for="a in alerts"
      :key="a.key"
      :type="a.type"
      :title="a.title"
      :description="a.description"
      :closable="false"
      show-icon
      class="system-banner-alert"
    />
  </div>
</template>

<script>
// One global banner + one stats poller for the whole app. It reads the shared
// system snapshot from the Vuex store (see store.fetchStats) and renders:
// alerts[], capacity full/pending, stale metrics, agent offline, fetch errors
// and the observe-mode hint. Components use the same store state.
export default {
  name: "SystemBanner",
  data() {
    return {
      timer: null,
      now: Date.now(),
    };
  },
  computed: {
    token() {
      return this.$store.state.token;
    },
    system() {
      return this.$store.state.system;
    },
    stats() {
      return this.system.stats || {};
    },
    alerts() {
      const out = [];
      const seen = {};
      const add = (key, type, title, description) => {
        if (seen[key]) return;
        seen[key] = true;
        out.push({ key, type, title, description: description || "" });
      };
      const stats = this.stats;
      const system = this.system;

      if (system.error && !system.stats) {
        add(
          "fetch",
          "error",
          "System metrics are unavailable",
          "Could not load /stats: " + system.error + ". Retrying automatically."
        );
      } else if (system.error && system.stats) {
        add(
          "fetch",
          "warning",
          "Metrics may be stale",
          "Latest refresh failed (" + system.error + "). Retrying automatically."
        );
      }

      if (system.stats) {
        const interval =
          Number(stats.governance && stats.governance.sample_interval_s) || 5;
        const age =
          system.fetchedAt && !system.error
            ? Math.max(0, Math.round((this.now - system.fetchedAt) / 1000))
            : null;
        if (
          stats.stale === true ||
          (age !== null && age > Math.max(15, interval * 3))
        ) {
          const freshLocal = age !== null && age < 5;
          add(
            "stale",
            "warning",
            "Metrics are stale",
            stats.stale === true && freshLocal
              ? "The agent has not produced a fresh metrics sample yet; engine state may not reflect reality."
              : "The last sample is " +
                (age !== null ? age + "s old" : "out of date") +
                ". Engine state may not reflect reality."
          );
        }
        if (stats.agent_online === false) {
          add(
            "agent",
            "error",
            "Engine agent is offline",
            "The agent has not reported recently. Engine states are stale and start/stop actions may not take effect until it returns."
          );
        }

        const codeLabels = {
          cpu: "CPU usage",
          mem: "Memory usage",
          memory: "Memory usage",
          disk: "Video storage usage",
          disk_meta: "Metadata storage usage",
          capacity: "Engine capacity",
          bw: "Egress bandwidth",
          clients: "Client connections",
        };
        const rawAlerts = Array.isArray(stats.alerts) ? stats.alerts : [];
        const rawCodes = {};
        rawAlerts.forEach((a) => {
          if (!a || (a.severity !== "warning" && a.severity !== "critical")) {
            return;
          }
          const code = a.code || "resource";
          rawCodes[code] = a.severity;
          const label = codeLabels[code] || "Resource " + code;
          const type = a.severity === "critical" ? "error" : "warning";
          let desc = "";
          if (typeof a.value_pct === "number" && isFinite(a.value_pct)) {
            desc =
              "Current " +
              Number(a.value_pct).toFixed(1) +
              "%" +
              (typeof a.threshold_pct === "number"
                ? " (threshold " + a.threshold_pct + "%)"
                : "") +
              ".";
          }
          add(
            "alert-" + code,
            type,
            label + (a.severity === "critical" ? " is critical" : " is high"),
            desc
          );
        });

        const cap = stats.capacity || {};
        if (cap.full === true && rawCodes.capacity !== "critical") {
          const used = cap.used;
          const max = cap.max;
          add(
            "capacity-full",
            "error",
            "Engine capacity is full",
            (typeof used === "number" && typeof max === "number"
              ? "All " + max + " stream slots are in use (" + used + "/" + max + "). "
              : "") +
              "New streams are blocked until capacity frees or the limit is raised."
          );
        } else if (Number(cap.pending) > 0) {
          add(
            "capacity-pending",
            "info",
            "Streams are waiting for assignment",
            cap.pending +
              " pending stream(s) will be assigned when an engine instance is available."
          );
        }

        const adm = stats.admission || {};
        if (
          adm.enforced === false &&
          (adm.would_block_starts ||
            adm.would_block_scans ||
            adm.would_block_new_streams)
        ) {
          const would = [];
          if (adm.would_block_starts) would.push("new starts");
          if (adm.would_block_scans) would.push("scans");
          if (adm.would_block_new_streams) would.push("new streams");
          add(
            "observe",
            "info",
            "Observe mode: limits are not enforced",
            "Thresholds would currently block " +
              would.join(", ") +
              ". Switch the resource response mode in Settings to enforce them."
          );
        }
      }

      const order = { error: 0, warning: 1, info: 2 };
      out.sort((a, b) => order[a.type] - order[b.type]);
      return out;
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
  mounted() {
    document.addEventListener("visibilitychange", this.onVisibility);
  },
  beforeDestroy() {
    this.stop();
    document.removeEventListener("visibilitychange", this.onVisibility);
  },
  methods: {
    start() {
      this.stop();
      this.fetchNow();
      this.schedule();
    },
    schedule() {
      const failures = this.$store.state.system.failures || 0;
      const delay = Math.min(
        5000 * Math.pow(2, Math.min(failures, 3)),
        30000
      );
      this.timer = setTimeout(async () => {
        this.now = Date.now();
        if (!document.hidden && this.$store.state.token) {
          await this.fetchNow();
        }
        this.schedule();
      }, delay);
    },
    stop() {
      if (this.timer) {
        clearTimeout(this.timer);
        this.timer = null;
      }
    },
    fetchNow() {
      this.now = Date.now();
      return this.$store.dispatch("fetchStats").catch(() => {});
    },
    onVisibility() {
      if (!document.hidden) {
        this.now = Date.now();
        if (this.token) this.fetchNow();
      }
    },
  },
};
</script>

<style scoped>
.system-banner-wrap {
  margin-bottom: 14px;
}
.system-banner-alert {
  margin-bottom: 8px;
}
</style>
