<template>
  <router-link
    to="/alert-center"
    class="sf-alert-bell"
    :class="{ 'is-clear': !unhandled && !fetchError, 'is-warning': unhandled > 0 && !critical, 'is-critical': critical > 0, 'has-error': fetchError }"
    :aria-label="ariaLabel"
    :title="title"
  >
    <i class="fas fa-bell"></i>
    <span v-if="badge" class="bell-badge">{{ badge }}</span>
    <span v-else-if="fetchError" class="bell-dot"></span>
  </router-link>
</template>

<script>
// Global system poller + alert-centre shortcut.  Keeps the shared stats
// snapshot in the store fresh (the dashboard tabs read the same state) and
// surfaces the unhandled-alert count from /stats.alert_summary.
export default {
  name: "AlertBell",
  data() {
    return { timer: null };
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
    summary() {
      return this.stats.alert_summary || {};
    },
    unhandled() {
      return Number(this.summary.unhandled) || 0;
    },
    critical() {
      return Number(this.summary.critical) || 0;
    },
    badge() {
      if (this.unhandled <= 0) return "";
      return this.unhandled > 99 ? "99+" : String(this.unhandled);
    },
    fetchError() {
      return Boolean(this.system.error && !this.system.stats);
    },
    title() {
      if (this.fetchError) return this.$t("alerts.bellError");
      if (this.unhandled > 0) return this.$t("alerts.bellUnhandled", [String(this.unhandled)]);
      return this.$t("alerts.bellClear");
    },
    ariaLabel() {
      return this.$t("alerts.bellTitle") + " — " + this.title;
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
      const delay = Math.min(5000 * Math.pow(2, Math.min(failures, 3)), 30000);
      this.timer = setTimeout(async () => {
        if (!document.hidden && this.$store.state.token) {
          await this.fetchNow();
        }
        if (this.$store.state.token) this.schedule();
      }, delay);
    },
    stop() {
      if (this.timer) {
        clearTimeout(this.timer);
        this.timer = null;
      }
    },
    fetchNow() {
      return this.$store.dispatch("fetchStats").catch(() => {});
    },
    onVisibility() {
      if (!document.hidden && this.token) this.fetchNow();
    },
  },
};
</script>

<style scoped>
.sf-alert-bell {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  box-sizing: border-box;
  flex: 0 0 auto;
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius);
  background: #f3f4f6;
  color: var(--sf-ink);
  font-size: 13px;
  text-decoration: none;
  transition: border-color 0.16s ease, color 0.16s ease, background-color 0.16s ease;
}
.sf-alert-bell:hover {
  border-color: var(--sf-accent-border);
  background: var(--sf-accent-soft);
  color: var(--sf-ink);
}
.sf-alert-bell.is-warning {
  color: #b45309;
  border-color: rgba(217, 119, 6, 0.35);
  background: rgba(217, 119, 6, 0.08);
}
.sf-alert-bell.is-critical,
.sf-alert-bell.has-error {
  color: #b91c1c;
  border-color: rgba(220, 38, 38, 0.30);
  background: rgba(220, 38, 38, 0.08);
}
.bell-badge {
  position: absolute;
  top: -6px;
  right: -6px;
  min-width: 17px;
  height: 17px;
  padding: 0 4px;
  border-radius: 999px;
  background: #b45309;
  color: #ffffff;
  font-size: 10px;
  font-weight: 700;
  line-height: 17px;
  text-align: center;
  box-shadow: 0 0 0 2px var(--sf-carbon);
  box-sizing: border-box;
}
.is-critical .bell-badge,
.has-error .bell-badge {
  background: #dc2626;
  color: #ffffff;
}
.bell-dot {
  position: absolute;
  top: 4px;
  right: 4px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--sf-danger);
  box-shadow: 0 0 0 2px var(--sf-carbon);
}
</style>
