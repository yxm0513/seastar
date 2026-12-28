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
      const t = (key, args) => this.$t(key, args);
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
          t("banner.fetchErrorTitle"),
          t("banner.fetchErrorDesc", [String(system.error)])
        );
      } else if (system.error && system.stats) {
        add(
          "fetch",
          "warning",
          t("banner.fetchStaleTitle"),
          t("banner.fetchStaleDesc", [String(system.error)])
        );
      }

      if (system.stats) {
        const interval =
          Number(stats.governance && stats.governance.sample_interval_s) || 5;
        const age =
          system.fetchedAt && !system.error
            ? Math.max(0, Math.round((this.now - system.fetchedAt) / 1000))
            : null;
        const agentOffline = stats.agent_online === false;
        if (
          !agentOffline &&
          (stats.stale === true ||
            (age !== null && age > Math.max(15, interval * 3)))
        ) {
          const freshLocal = age !== null && age < 5;
          add(
            "stale",
            "warning",
            t("banner.staleTitle"),
            stats.stale === true && freshLocal
              ? t("banner.staleFresh")
              : age !== null
              ? t("banner.staleAgo", [String(age)])
              : t("banner.staleOld")
          );
        }
        if (stats.agent_online === false) {
          add(
            "agent",
            "error",
            t("banner.agentTitle"),
            t("banner.agentDesc")
          );
        }

        const rawAlerts = Array.isArray(stats.alerts) ? stats.alerts : [];
        const rawCodes = {};
        rawAlerts.forEach((a) => {
          if (!a || (a.severity !== "warning" && a.severity !== "critical")) {
            return;
          }
          const code = a.code || "resource";
          rawCodes[code] = a.severity;
          const codeKey = "banner.codes." + code;
          const label = this.$te(codeKey)
            ? t(codeKey)
            : t("banner.otherResource", [String(code)]);
          const type = a.severity === "critical" ? "error" : "warning";
          let desc = "";
          if (typeof a.value_pct === "number" && isFinite(a.value_pct)) {
            const pct = Number(a.value_pct).toFixed(1);
            desc =
              typeof a.threshold_pct === "number"
                ? t("banner.currentWithThreshold", [pct, String(a.threshold_pct)])
                : t("banner.currentOnly", [pct]);
          }
          add(
            "alert-" + code,
            type,
            a.severity === "critical"
              ? t("banner.critical", [label])
              : t("banner.high", [label]),
            desc
          );
        });

        const cap = stats.capacity || {};
        if (cap.full === true && rawCodes.capacity !== "critical") {
          const used = cap.used;
          const max = cap.max;
          const slots =
            typeof used === "number" && typeof max === "number"
              ? t("banner.capacityFullSlots", [String(max), String(used), String(max)])
              : "";
          add(
            "capacity-full",
            "error",
            t("banner.capacityFullTitle"),
            slots + t("banner.capacityFullRest")
          );
        } else if (Number(cap.pending) > 0) {
          add(
            "capacity-pending",
            "info",
            t("banner.pendingTitle"),
            t("banner.pendingDesc", [String(cap.pending)])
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
          if (adm.would_block_starts) would.push(t("banner.wouldStarts"));
          if (adm.would_block_scans) would.push(t("banner.wouldScans"));
          if (adm.would_block_new_streams) would.push(t("banner.wouldNewStreams"));
          add(
            "observe",
            "info",
            t("banner.observeTitle"),
            t("banner.observeDesc", [would.join(", ")])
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
  beforeUnmount() {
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
