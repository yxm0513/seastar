<template>
  <nav class="sf-topnav" :aria-label="$t('nav.primary')">
    <router-link
      to="/"
      class="sf-topnav-item"
      :class="{ 'is-active': $route.path === '/' }"
    >
      <i class="fas fa-th-large"></i>
      <span>{{ $t('nav.items.home') }}</span>
    </router-link>
    <router-link
      to="/media"
      class="sf-topnav-item"
      :class="{ 'is-active': $route.path === '/media' }"
    >
      <i class="fas fa-film"></i>
      <span>{{ $t('nav.items.media') }}</span>
    </router-link>
    <el-dropdown
      v-for="group in groups"
      :key="group.key"
      trigger="click"
      popper-class="sf-nav-pop"
      @command="go"
      @visible-change="(visible) => onVisible(group.key, visible)"
    >
      <button
        type="button"
        class="sf-topnav-item sf-topnav-trigger"
        :class="{ 'is-active': groupActive(group), 'is-open': openKey === group.key }"
        :aria-expanded="openKey === group.key ? 'true' : 'false'"
      >
        <i :class="group.icon"></i>
        <span>{{ group.label }}</span>
        <span v-if="group.key === 'manage' && unhandled" class="nav-badge">{{ badgeText }}</span>
        <i class="fas fa-chevron-down caret"></i>
      </button>
      <template #dropdown>
        <el-dropdown-menu>
          <el-dropdown-item
            v-for="item in group.items"
            :key="item.to"
            :command="item.to"
            :class="{ 'is-active': isActive(item) }"
          >
            <i :class="item.icon"></i>
            <span>{{ item.label }}</span>
            <span v-if="item.badge" class="pop-badge">{{ item.badge > 99 ? '99+' : item.badge }}</span>
          </el-dropdown-item>
        </el-dropdown-menu>
      </template>
    </el-dropdown>
  </nav>

  <div class="sf-mobile-nav" :class="{ 'is-open': open }" @click.self="$emit('close')">
    <div class="sf-mobile-panel">
      <div class="sf-mobile-head">
        <span class="sf-brand-mark"><i class="fas fa-satellite-dish"></i></span>
        <span class="sf-brand-text">
          <span class="sf-brand-name">SeaStar</span>
          <span class="sf-brand-sub">{{ $t('nav.tagline') }}</span>
        </span>
        <button
          type="button"
          class="sf-mobile-close"
          :aria-label="$t('common.close')"
          @click="$emit('close')"
        >
          <i class="fas fa-times"></i>
        </button>
      </div>

      <div class="sf-mobile-scroll">
        <router-link
          to="/"
          class="sf-nav-item sf-mobile-home"
          :class="{ 'is-active': $route.path === '/' }"
          @click="$emit('close')"
        >
          <i class="fas fa-th-large"></i>
          <span>{{ $t('nav.items.home') }}</span>
        </router-link>
        <router-link
          to="/media"
          class="sf-nav-item"
          :class="{ 'is-active': $route.path === '/media' }"
          @click="$emit('close')"
        >
          <i class="fas fa-film"></i>
          <span>{{ $t('nav.items.media') }}</span>
        </router-link>

        <div v-for="group in groups" :key="group.key" class="sf-mobile-group">
          <button
            type="button"
            class="sf-mobile-group-head"
            :aria-expanded="expanded[group.key] ? 'true' : 'false'"
            @click="toggle(group.key)"
          >
            <i :class="group.icon"></i>
            <span class="sf-mobile-group-label">{{ group.label }}</span>
            <span v-if="group.key === 'manage' && unhandled" class="sf-mobile-count">{{ badgeText }}</span>
            <i class="fas" :class="expanded[group.key] ? 'fa-chevron-up' : 'fa-chevron-down'"></i>
          </button>
          <div v-show="expanded[group.key]" class="sf-mobile-items">
            <router-link
              v-for="item in group.items"
              :key="item.to"
              :to="item.to"
              class="sf-nav-item"
              :class="{ 'is-active': isActive(item) }"
              @click="$emit('close')"
            >
              <i :class="item.icon"></i>
              <span>{{ item.label }}</span>
              <span v-if="item.badge" class="sf-mobile-item-badge">{{ badgeText }}</span>
            </router-link>
          </div>
        </div>
      </div>

      <div class="sf-mobile-footer">
        <span class="sf-status-dot"></span>
        <span>SeaStar v3.1.0</span>
      </div>
    </div>
  </div>
</template>

<script>
export default {
  name: 'NavMenu',
  props: {
    open: { type: Boolean, default: false },
  },
  emits: ['close'],
  data() {
    return {
      openKey: '',
      expanded: {},
    };
  },
  computed: {
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
    summary() {
      const stats = (this.$store.state.system && this.$store.state.system.stats) || {};
      return stats.alert_summary || {};
    },
    unhandled() {
      return Number(this.summary.unhandled) || 0;
    },
    badgeText() {
      return this.unhandled > 99 ? '99+' : String(this.unhandled);
    },
    groups() {
      const t = (key) => this.$t(key);
      const operations = [
        { to: '/engines', icon: 'fas fa-server', label: t('nav.items.engines') },
        { to: '/scanner', icon: 'fas fa-crosshairs', label: t('nav.items.scan') },
      ];
      if (this.isAdmin) {
        operations.push({ to: '/upload', icon: 'fas fa-upload', label: t('nav.items.upload') });
      }
      const manage = [
        { to: '/alert-center', icon: 'fas fa-bell', label: t('nav.items.alerts'), badge: this.unhandled },
        { to: '/setting', icon: 'fas fa-sliders-h', label: t('nav.items.settings') },
      ];
      if (this.isAdmin) {
        manage.splice(1, 0,
          { to: '/audit-log', icon: 'fas fa-clipboard-list', label: t('nav.items.audit') },
          { to: '/users', icon: 'fas fa-users', label: t('nav.items.users') },
        );
      }
      const help = [
        { to: '/about', icon: 'fas fa-info-circle', label: t('nav.items.about') },
        { to: '/api', icon: 'fas fa-code', label: t('nav.items.api') },
      ];
      return [
        { key: 'operations', icon: 'fas fa-play-circle', label: t('nav.groups.operations'), items: operations },
        { key: 'manage', icon: 'fas fa-shield-alt', label: t('nav.groups.manage'), items: manage },
        { key: 'help', icon: 'fas fa-question-circle', label: t('nav.groups.help'), items: help },
      ];
    },
  },
  watch: {
    '$route.fullPath'() {
      this.openKey = '';
      this.expandActiveGroup();
    },
    open(value) {
      if (value) this.expandActiveGroup();
    },
  },
  created() {
    this.expandActiveGroup();
  },
  methods: {
    isActive(item) {
      const path = this.$route.path;
      if (item.to === '/') return path === '/';
      return path === item.to || path.startsWith(item.to + '/');
    },
    groupActive(group) {
      return group.items.some((item) => this.isActive(item));
    },
    activeGroupKey() {
      const group = this.groups.find((g) => g.items.some((item) => this.isActive(item)));
      return group ? group.key : '';
    },
    expandActiveGroup() {
      const active = this.activeGroupKey();
      const next = {};
      this.groups.forEach((group) => {
        next[group.key] = group.key === active;
      });
      this.expanded = next;
    },
    toggle(key) {
      this.expanded = { ...this.expanded, [key]: !this.expanded[key] };
    },
    onVisible(key, visible) {
      if (visible) this.openKey = key;
      else if (this.openKey === key) this.openKey = '';
    },
    go(path) {
      this.openKey = '';
      if (this.$route.fullPath !== path) {
        this.$router.push(path).catch(() => {});
      }
    },
  },
};
</script>

<style scoped>
.sf-topnav {
  display: flex;
  align-items: stretch;
  align-self: stretch;
  margin-left: 4px;
  border-left: 1px solid var(--sf-border);
  border-right: 1px solid var(--sf-border);
}
.sf-topnav :deep(.el-dropdown) {
  display: flex;
  align-items: stretch;
  height: auto;
}
.sf-topnav :deep(.el-tooltip__trigger:focus-visible) {
  outline: 2px solid var(--sf-accent);
  outline-offset: -2px;
}
.sf-topnav-item {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 0 14px;
  color: var(--sf-ink);
  font-family: inherit;
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0.02em;
  text-decoration: none;
  background: transparent;
  border: none;
  border-bottom: 2px solid transparent;
  cursor: pointer;
  white-space: nowrap;
  transition: color 0.14s ease, background-color 0.14s ease, border-color 0.14s ease;
}
.sf-topnav-item > i:first-child {
  font-size: 11px;
  color: var(--sf-steel);
}
.sf-topnav-item:hover {
  color: var(--sf-ink);
  background: var(--sf-bone);
}
.sf-topnav-item.is-active {
  color: var(--sf-accent-text);
  border-bottom-color: var(--sf-accent);
  background: var(--sf-accent-soft);
}
.sf-topnav-item.is-active > i:first-child {
  color: var(--sf-accent-text);
}
.sf-topnav-trigger .caret {
  font-size: 9px;
  color: var(--sf-steel);
  transition: transform 0.14s ease;
}
.sf-topnav-trigger.is-open {
  color: var(--sf-accent-text);
  background: var(--sf-bone);
}
.sf-topnav-trigger.is-open .caret {
  transform: rotate(180deg);
}
.nav-badge {
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 6px;
  background: #dc2626;
  color: var(--sf-ink);
  font-size: 10px;
  font-weight: 600;
  line-height: 16px;
  text-align: center;
  box-sizing: border-box;
}

.sf-mobile-nav {
  display: none;
}

@media (max-width: 1023px) {
  .sf-topnav {
    display: none;
  }
  .sf-mobile-nav {
    display: block;
    position: fixed;
    inset: 0 auto 0 0;
    width: 300px;
    max-width: 84vw;
    z-index: 50;
    pointer-events: none;
  }
  .sf-mobile-panel {
    height: 100%;
    display: flex;
    flex-direction: column;
    background: var(--sf-paper);
    border-right: 1px solid var(--sf-border);
    color: var(--sf-ink);
    transform: translateX(-102%);
    transition: transform 0.2s ease;
    box-shadow: 24px 0 60px rgba(0, 0, 0, 0.08);
    pointer-events: auto;
  }
  .sf-mobile-nav.is-open .sf-mobile-panel {
    transform: translateX(0);
  }
}

.sf-mobile-head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--sf-border);
}
.sf-mobile-head .sf-brand-text {
  flex: 1;
}
.sf-mobile-head .sf-brand-name {
  color: var(--sf-ink);
  font-size: 15px;
  font-weight: 600;
}
.sf-mobile-close {
  width: 32px;
  height: 32px;
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--sf-border);
  border-radius: 6px;
  background: var(--sf-paper);
  color: var(--sf-slate);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.14s ease, color 0.14s ease;
}
.sf-mobile-close:hover {
  border-color: var(--sf-accent-border);
  color: var(--sf-accent-text);
}
.sf-mobile-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 10px 8px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.sf-mobile-home {
  margin-bottom: 4px;
}
.sf-mobile-group-head {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--sf-ink);
  font-family: inherit;
  font-size: 13px;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.14s ease, color 0.14s ease;
}
.sf-mobile-group-head:hover {
  background: var(--sf-bone);
  color: var(--sf-accent-text);
}
.sf-mobile-group-head > i:first-child {
  width: 18px;
  text-align: center;
  font-size: 11px;
  color: var(--sf-steel);
}
.sf-mobile-group-head > i:last-child {
  font-size: 9px;
  color: var(--sf-steel);
}
.sf-mobile-group-label {
  flex: 1;
}
.sf-mobile-count {
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 6px;
  background: #dc2626;
  color: var(--sf-ink);
  font-size: 10px;
  font-weight: 600;
  line-height: 18px;
  text-align: center;
  box-sizing: border-box;
}
.sf-mobile-items {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 2px 0 6px 6px;
}
.sf-nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border-radius: 6px;
  color: var(--sf-ink);
  text-decoration: none;
  font-size: 13px;
  font-weight: 500;
  transition: background-color 0.14s ease, color 0.14s ease;
}
.sf-nav-item i {
  width: 18px;
  text-align: center;
  font-size: 12px;
  color: var(--sf-steel);
}
.sf-nav-item:hover {
  background: var(--sf-bone);
  color: var(--sf-accent-text);
}
.sf-nav-item.is-active {
  background: var(--sf-accent-soft);
  color: var(--sf-accent-text);
  box-shadow: inset 2px 0 0 var(--sf-accent);
}
.sf-nav-item.is-active i {
  color: var(--sf-accent-text);
}
.sf-mobile-item-badge {
  margin-left: auto;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 6px;
  background: #dc2626;
  color: var(--sf-ink);
  font-size: 10px;
  font-weight: 600;
  line-height: 18px;
  text-align: center;
  box-sizing: border-box;
}
.sf-mobile-footer {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 14px 16px;
  border-top: 1px solid var(--sf-border);
  color: var(--sf-fog);
  font-size: 11px;
  font-family: var(--sf-font-mono);
}
.sf-status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--sf-accent);
}
</style>
