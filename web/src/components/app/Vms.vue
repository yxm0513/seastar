<template>
  <div>
    <div class="sf-page-header">
      <div>
        <h1 class="sf-page-title">{{ $t('home.title') }}</h1>
        <p class="sf-page-subtitle">{{ $t('home.subtitle') }}</p>
      </div>
      <span class="sf-live-badge"><i class="fas fa-circle"></i> {{ $t('home.live') }}</span>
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
import { defineAsyncComponent } from 'vue';
import { EventBus } from 'components/app/event-bus';
import Stat from 'components/app/Stat.vue';

const Video = defineAsyncComponent(() => import('components/app/Video.vue'));
const Tags = defineAsyncComponent(() => import('components/app/Tags.vue'));
const FFserver = defineAsyncComponent(() => import('components/app/FFserver.vue'));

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
    };
  },
  computed: {
    tabs() {
      return [
        { name: 'Video', label: this.$t('home.tabs.media'), icon: 'fas fa-film' },
        { name: 'FFserver', label: this.$t('home.tabs.engines'), icon: 'fas fa-server' },
        { name: 'Tags', label: this.$t('home.tabs.tags'), icon: 'fas fa-tags' },
      ];
    },
    currentComponent() {
      return (this.tabs[this.active] || this.tabs[0]).name;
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
  padding: 5px 11px;
  border-radius: 999px;
  background: rgba(39, 166, 68, 0.1);
  border: 1px solid rgba(39, 166, 68, 0.28);
  color: #7fd89b;
  font-size: 12px;
  font-weight: 500;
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
  padding: 10px 14px;
  border: none;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--sf-text-secondary);
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  letter-spacing: -0.011em;
  cursor: pointer;
  transition: color 0.16s ease, border-color 0.16s ease;
}
.sf-tab i {
  font-size: 11px;
  opacity: 0.85;
}
.sf-tab:hover {
  color: #ffffff;
}
.sf-tab.is-active {
  color: #ffffff;
  border-bottom-color: var(--sf-lime);
}

@media (max-width: 600px) {
  .sf-tabs {
    flex-wrap: wrap;
    gap: 0 2px;
  }
  .sf-tab {
    padding: 9px 10px;
    font-size: 12px;
  }
}
</style>
