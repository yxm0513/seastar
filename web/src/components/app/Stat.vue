<template>
  <div class="stat-container">
    <div class="stat-card stat-card--clickable" role="button" tabindex="0" @click="$router.push('/media')" @keyup.enter="$router.push('/media')">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('nav.items.media') }}</span>
        <span class="stat-icon"><i class="fas fa-film"></i></span>
      </div>
      <div class="stat-value">{{ stats.rtsp || 0 }}</div>
      <div class="stat-hint">{{ $t('home.hints.files') }}</div>
    </div>

    <div class="stat-card stat-card--clickable" role="button" tabindex="0" @click="$router.push('/engines')" @keyup.enter="$router.push('/engines')">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('nav.items.engines') }}</span>
        <span class="stat-icon"><i class="fas fa-broadcast-tower"></i></span>
      </div>
      <div class="stat-value">{{ stats.engines_live || 0 }}<span class="stat-value-sub">/{{ stats.engines_all || 0 }}</span></div>
      <div class="stat-hint">{{ $t('home.hints.engines') }}</div>
    </div>

    <div class="stat-card stat-card--clickable" role="button" tabindex="0" @click="$router.push('/labels')" @keyup.enter="$router.push('/labels')">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('nav.items.tags') }}</span>
        <span class="stat-icon"><i class="fas fa-tags"></i></span>
      </div>
      <div class="stat-value">{{ stats.tags || 0 }}</div>
      <div class="stat-hint">{{ $t('home.hints.tags') }}</div>
    </div>

    <div class="stat-card">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('home.labels.cpu') }}</span>
        <span class="stat-icon"><i class="fas fa-microchip"></i></span>
      </div>
      <div class="stat-value stat-value--small">{{ stats.cpu_usage || '0%' }}</div>
      <div class="stat-hint">{{ $t('home.hints.cpu') }}</div>
    </div>

    <div class="stat-card">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('home.labels.mem') }}</span>
        <span class="stat-icon"><i class="fas fa-server"></i></span>
      </div>
      <div class="stat-value stat-value--small">{{ stats.mem_usage || '0%' }}</div>
      <div class="stat-hint">{{ $t('home.hints.mem') }}</div>
    </div>

    <div class="stat-card">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('home.labels.disk') }}</span>
        <span class="stat-icon"><i class="fas fa-hdd"></i></span>
      </div>
      <div class="stat-value stat-value--small">{{ stats.disk_usage || '0%' }}</div>
      <div class="stat-hint">{{ $t('home.hints.disk') }}</div>
    </div>
  </div>
</template>

<script>
export default {
  computed: {
    stats() {
      return (this.$store.state.system && this.$store.state.system.stats) || {};
    },
  },
};
</script>

<style scoped>
.stat-container {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 20px;
}

.stat-card {
  background: var(--sf-surface);
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius-lg);
  box-shadow: none;
  padding: 16px 18px;
  transition: border-color 0.16s ease, background-color 0.16s ease;
}
.stat-card--clickable {
  cursor: pointer;
}
.stat-card--clickable:hover,
.stat-card--clickable:focus-visible {
  border-color: var(--sf-accent-border);
  background: var(--sf-accent-soft);
  outline: none;
}
.stat-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}
.stat-label {
  font-size: 12px;
  font-weight: 500;
  color: var(--sf-slate);
  letter-spacing: 0.02em;
}
.stat-icon {
  width: 28px;
  height: 28px;
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  background: var(--sf-bone);
  border: 1px solid var(--sf-border);
  color: var(--sf-accent-text);
}

.stat-value {
  font-size: 26px;
  font-weight: 600;
  line-height: 1.2;
  letter-spacing: 0.01em;
  color: var(--sf-ink);
  font-variant-numeric: tabular-nums;
}
.stat-value--small {
  font-size: 20px;
}
.stat-value-sub {
  font-size: 14px;
  color: var(--sf-text-muted);
  font-weight: 400;
}
.stat-hint {
  margin-top: 4px;
  font-size: 11px;
  color: var(--sf-text-muted);
}

@media (max-width: 1300px) {
  .stat-container {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@media (max-width: 700px) {
  .stat-container {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .stat-card {
    padding: 14px;
  }
  .stat-value {
    font-size: 23px;
  }
}
</style>
