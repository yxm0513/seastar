<template>
  <div class="dashboard">
    <div class="sf-page-header">
      <div>
        <h1 class="sf-page-title">{{ $t('home.title') }}</h1>
        <p class="sf-page-subtitle">{{ $t('home.subtitle') }}</p>
      </div>
      <span class="sf-live-badge" :class="{ 'is-off': !stats.agent_online }">
        <i class="fas fa-circle"></i> {{ stats.agent_online ? $t('home.live') : $t('home.offline') }}
      </span>
    </div>

    <Stat />

    <div class="dashboard-grid">
      <section class="dash-card">
        <h2 class="dash-card-title">{{ $t('home.quick.title') }}</h2>
        <div class="quick-list">
          <router-link
            v-for="item in quickLinks"
            :key="item.to"
            :to="item.to"
            class="quick-item"
          >
            <span class="quick-icon"><i :class="item.icon"></i></span>
            <span class="quick-text">
              <span class="quick-name">{{ item.label }}</span>
              <span class="quick-desc">{{ item.desc }}</span>
            </span>
            <i class="fas fa-arrow-right quick-arrow"></i>
          </router-link>
        </div>
      </section>

      <section class="dash-card">
        <h2 class="dash-card-title">{{ $t('home.status.title') }}</h2>
        <div class="status-list">
          <div class="status-row">
            <span>{{ $t('home.status.agent') }}</span>
            <span class="status-value" :class="stats.agent_online ? 'is-ok' : 'is-bad'">
              {{ stats.agent_online ? $t('home.status.on') : $t('home.status.off') }}
            </span>
          </div>
          <div class="status-row">
            <span>{{ $t('home.status.mode') }}</span>
            <span class="status-value">{{ modeLabel }}</span>
          </div>
          <div class="status-row">
            <span>{{ $t('home.status.unhandled') }}</span>
            <span class="status-value" :class="unhandled ? 'is-bad' : 'is-ok'">{{ unhandled }}</span>
          </div>
          <div class="status-row">
            <span>{{ $t('home.status.handled') }}</span>
            <span class="status-value">{{ summary.handled || 0 }}</span>
          </div>
        </div>
        <router-link to="/alert-center" class="dash-link">
          {{ $t('home.status.open') }} <i class="fas fa-arrow-right"></i>
        </router-link>
      </section>
    </div>
  </div>
</template>

<script>
import Stat from 'components/app/Stat.vue';

export default {
  components: { Stat },
  computed: {
    stats() {
      return (this.$store.state.system && this.$store.state.system.stats) || {};
    },
    summary() {
      return this.stats.alert_summary || {};
    },
    unhandled() {
      return Number(this.summary.unhandled) || 0;
    },
    modeLabel() {
      const mode = this.stats.mode;
      if (!mode) return "—";
      const key = "home.modes." + String(mode).toLowerCase();
      return this.$te(key) ? this.$t(key) : String(mode);
    },
    quickLinks() {
      const t = (key) => this.$t(key);
      const items = [
        { to: '/media', icon: 'fas fa-film', label: t('nav.items.media'), desc: t('home.quick.media') },
        { to: '/engines', icon: 'fas fa-server', label: t('nav.items.engines'), desc: t('home.quick.engines') },
        { to: '/scanner', icon: 'fas fa-crosshairs', label: t('nav.items.scan'), desc: t('home.quick.scan') },
        { to: '/labels', icon: 'fas fa-tags', label: t('nav.items.tags'), desc: t('home.quick.tags') },
        { to: '/alert-center', icon: 'fas fa-bell', label: t('nav.items.alerts'), desc: t('home.quick.alerts') },
      ];
      if (this.$store.getters.isAdmin) {
        items.push({ to: '/upload', icon: 'fas fa-upload', label: t('nav.items.upload'), desc: t('home.quick.upload') });
      }
      return items;
    },
  },
};
</script>

<style scoped>
.sf-live-badge {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 5px 10px;
  border-radius: 6px;
  background: var(--sf-accent-soft);
  border: 1px solid var(--sf-accent-border);
  color: var(--sf-accent-text);
  font-size: 12px;
  font-weight: 500;
}
.sf-live-badge i {
  font-size: 7px;
  color: var(--sf-accent);
}
.sf-live-badge.is-off {
  background: #f9fafb;
  border-color: var(--sf-border);
  color: var(--sf-slate);
}
.sf-live-badge.is-off i {
  color: var(--sf-fog);
}

.dashboard-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr);
  gap: 16px;
}
.dash-card {
  background: var(--sf-paper);
  border: 1px solid var(--sf-border);
  border-radius: 10px;
  padding: 20px;
  box-shadow: var(--sf-shadow-sm);
}
.dash-card-title {
  margin: 0 0 14px;
  font-size: 14px;
  font-weight: 600;
  color: var(--sf-ink);
  letter-spacing: 0.02em;
}
.quick-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.quick-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--sf-border);
  border-radius: 6px;
  text-decoration: none;
  color: inherit;
  transition: border-color 0.14s ease, background-color 0.14s ease;
}
.quick-item:hover {
  border-color: var(--sf-accent-border);
  background: var(--sf-accent-soft);
}
.quick-icon {
  width: 28px;
  height: 28px;
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  border: 1px solid var(--sf-border);
  background: var(--sf-bone);
  color: var(--sf-accent-text);
  font-size: 12px;
}
.quick-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.quick-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--sf-ink);
}
.quick-desc {
  font-size: 11px;
  color: var(--sf-slate);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.quick-arrow {
  margin-left: auto;
  font-size: 10px;
  color: var(--sf-fog);
}

.status-list {
  display: flex;
  flex-direction: column;
}
.status-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 0;
  border-bottom: 1px solid var(--sf-border);
  font-size: 13px;
  color: var(--sf-slate);
}
.status-row:first-child {
  padding-top: 0;
}
.status-value {
  font-weight: 600;
  color: var(--sf-ink);
  font-variant-numeric: tabular-nums;
}
.status-value.is-ok {
  color: var(--sf-accent-text);
}
.status-value.is-bad {
  color: #dc2626;
}
.dash-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 14px;
  color: var(--sf-accent-text);
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
}
.dash-link:hover {
  color: var(--sf-accent-hover);
}

@media (max-width: 960px) {
  .dashboard-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 640px) {
  .quick-list {
    grid-template-columns: 1fr;
  }
  .dash-card {
    padding: 16px;
  }
}
</style>
