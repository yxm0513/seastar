<template>
  <div>
    <div class="sf-page-header">
      <div>
        <h1 class="sf-page-title">Streaming Overview</h1>
        <p class="sf-page-subtitle">Monitor media assets, RTSP endpoints and streaming services</p>
      </div>
      <span class="sf-live-badge"><i class="fas fa-circle"></i> Live</span>
    </div>

    <Stat></Stat>

    <div class="sf-tabs">
      <button
        v-for="(tab, index) in tabs"
        :key="tab.name"
        class="sf-tab"
        :class="{ 'is-active': active === index }"
        @click="active = index"
      >
        <i :class="tab.icon"></i>
        <span>{{ tab.label }}</span>
      </button>
    </div>

    <component :is="currentComponent"></component>
  </div>
</template>

<script>
import { EventBus } from 'components/app/event-bus';
import Stat from 'components/app/Stat.vue';
import Video from 'components/app/Video.vue';
import Tags from 'components/app/Tags.vue';
import FFserver from 'components/app/FFserver.vue';

export default {
  components: {
    Stat,
    Video,
    Tags,
    FFserver,
  },
  data() {
    return {
      active: this.tabFromQuery(),
      tabs: [
        { name: 'Video', label: 'Media Library', icon: 'fas fa-film' },
        { name: 'FFserver', label: 'FFserver Instances', icon: 'fas fa-broadcast-tower' },
        { name: 'Tags', label: 'Tag Groups', icon: 'fas fa-tags' },
      ],
    };
  },
  computed: {
    currentComponent() {
      return this.tabs[this.active].name;
    },
  },
  watch: {
    '$route.query.tab'(value) {
      this.active = this.tabFromQuery(value);
    },
  },
  created() {
    EventBus.$on('change-component', (index) => {
      this.active = index;
    });
  },
  beforeUnmount() {
    EventBus.$off('change-component');
  },
  methods: {
    tabFromQuery(value = this.$route.query.tab) {
      const index = Number(value);
      return Number.isInteger(index) && index >= 0 && index < 3 ? index : 0;
    },
  },
};
</script>

<style scoped>
.sf-live-badge {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 6px 12px;
  border-radius: 999px;
  background: var(--sf-success-soft);
  border: 1px solid #a7f3d0;
  color: #047857;
  font-size: 12px;
  font-weight: 600;
}
.sf-live-badge i {
  font-size: 7px;
  color: var(--sf-success);
}

.sf-tabs {
  display: flex;
  gap: 4px;
  border-bottom: 1px solid var(--sf-border);
  margin-bottom: 18px;
}
.sf-tab {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 16px;
  border: none;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--sf-text-secondary);
  font-family: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: color 0.16s ease, border-color 0.16s ease;
}
.sf-tab i {
  font-size: 12px;
}
.sf-tab:hover {
  color: var(--sf-brand);
}
.sf-tab.is-active {
  color: var(--sf-brand);
  border-bottom-color: var(--sf-brand);
}
</style>
