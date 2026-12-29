<template>
  <div class="stat-container">
    <div class="stat-card stat-card--clickable" @click="emitChangeComponent(0)">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('文件') }}</span>
        <span class="stat-icon stat-icon--blue"><i class="fas fa-film"></i></span>
      </div>
      <div class="stat-value">{{ stats.rtsp || 0 }}</div>
      <div class="stat-hint">{{ $t('home.hints.files') }}</div>
    </div>

    <div class="stat-card stat-card--clickable" @click="emitChangeComponent(1)">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('引 擎') }}</span>
        <span class="stat-icon stat-icon--teal"><i class="fas fa-broadcast-tower"></i></span>
      </div>
      <div class="stat-value">{{ stats.ffserver_live || 0 }}<span class="stat-value-sub">/{{ stats.ffserver_all || 0 }}</span></div>
      <div class="stat-hint">{{ $t('home.hints.engines') }}</div>
    </div>

    <div class="stat-card stat-card--clickable" @click="emitChangeComponent(2)">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('标签') }}</span>
        <span class="stat-icon stat-icon--indigo"><i class="fas fa-tags"></i></span>
      </div>
      <div class="stat-value">{{ stats.tags || 0 }}</div>
      <div class="stat-hint">{{ $t('home.hints.tags') }}</div>
    </div>

    <div class="stat-card">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('home.labels.cpu') }}</span>
        <span class="stat-icon stat-icon--amber"><i class="fas fa-microchip"></i></span>
      </div>
      <div class="stat-value stat-value--small">{{ stats.cpu_usage || '0%' }}</div>
      <div class="stat-hint">{{ $t('home.hints.cpu') }}</div>
    </div>

    <div class="stat-card">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('home.labels.mem') }}</span>
        <span class="stat-icon stat-icon--purple"><i class="fas fa-server"></i></span>
      </div>
      <div class="stat-value stat-value--small">{{ stats.mem_usage || '0%' }}</div>
      <div class="stat-hint">{{ $t('home.hints.mem') }}</div>
    </div>

    <div class="stat-card">
      <div class="stat-card-top">
        <span class="stat-label">{{ $t('home.labels.disk') }}</span>
        <span class="stat-icon stat-icon--rose"><i class="fas fa-hdd"></i></span>
      </div>
      <div class="stat-value stat-value--small">{{ stats.disk_usage || '0%' }}</div>
      <div class="stat-hint">{{ $t('home.hints.disk') }}</div>
    </div>
  </div>
</template>

<script>
import { EventBus } from 'components/app/event-bus';

export default {
  data() {
    return {
      loading: false,
      stats: {},
    };
  },
  mounted() {
    this.getStat();
    this.startGetStat();
  },
  beforeUnmount() {
    this.stopGetStat();
  },
  methods: {
    emitChangeComponent(index) {
      EventBus.$emit('change-component', index);
    },
    startGetStat() {
      this.intervalId = setInterval(() => {
        this.getStat();
      }, 5000);
    },
    stopGetStat() {
      if (this.intervalId) {
        clearInterval(this.intervalId);
        this.intervalId = null;
      }
    },
    getStat() {
      this.$axios
        .get('stats')
        .then((res) => {
          this.stats = res.data.data;
        })
        .catch((error) => {
          console.log(error);
        });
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
  box-shadow: var(--sf-shadow-sm);
  padding: 16px 18px;
  transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
}
.stat-card--clickable {
  cursor: pointer;
}
.stat-card--clickable:hover {
  transform: translateY(-2px);
  border-color: #bfdbfe;
  box-shadow: var(--sf-shadow-md);
}
.stat-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}
.stat-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--sf-text-secondary);
  letter-spacing: 0.01em;
}
.stat-icon {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
}
.stat-icon--blue { background: #eff6ff; color: #2563eb; }
.stat-icon--teal { background: #f0fdfa; color: #0d9488; }
.stat-icon--indigo { background: #eef2ff; color: #4f46e5; }
.stat-icon--amber { background: #fffbeb; color: #d97706; }
.stat-icon--purple { background: #faf5ff; color: #9333ea; }
.stat-icon--rose { background: #fff1f2; color: #e11d48; }

.stat-value {
  font-size: 26px;
  font-weight: 700;
  line-height: 1.2;
  letter-spacing: -0.02em;
  color: var(--sf-text);
  font-variant-numeric: tabular-nums;
}
.stat-value--small {
  font-size: 20px;
}
.stat-value-sub {
  font-size: 15px;
  color: var(--sf-text-muted);
  font-weight: 500;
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
