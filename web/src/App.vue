<template>
  <el-config-provider :locale="elLocale">
  <div class="sf-shell">
    <NavMenu v-if="!$route.meta.plain" :open="navOpen" @close="navOpen = false" />

    <div class="sf-workspace">
      <header v-if="!$route.meta.plain" class="sf-topbar">
        <button
          type="button"
          class="sf-menu-btn"
          :aria-label="$t('nav.toggle')"
          :aria-expanded="navOpen ? 'true' : 'false'"
          @click="navOpen = !navOpen"
        >
          <i class="fas fa-bars"></i>
        </button>
        <div class="sf-topbar-left">
          <span class="sf-breadcrumb">Console</span>
          <i class="fas fa-chevron-right sf-sep"></i>
          <span class="sf-page-label">{{ pageTitle }}</span>
        </div>
        <div class="sf-topbar-right">
          <Search />
          <span class="sf-divider"></span>
          <LanguageSelector />
          <UserMenu />
        </div>
      </header>

      <main class="sf-content">
        <SystemBanner v-if="!$route.meta.plain" />
        <router-view :key="$route.path"></router-view>
      </main>
    </div>
    <div
      v-if="navOpen && !$route.meta.plain"
      class="sf-nav-overlay"
      @click="navOpen = false"
    ></div>
  </div>
  </el-config-provider>
</template>

<script>
import NavMenu from './components/NavMenu.vue';
import LanguageSelector from './components/LangSelect.vue';
import Search from './components/app/Search.vue';
import UserMenu from './components/auth/UserMenu.vue';
import zhCn from 'element-plus/es/locale/lang/zh-cn';
import en from 'element-plus/es/locale/lang/en';
import SystemBanner from './components/app/SystemBanner.vue';

export default {
  components: {
    NavMenu,
    LanguageSelector,
    Search,
    UserMenu,
    SystemBanner,
  },
  data() {
    return { navOpen: false };
  },
  watch: {
    '$route.fullPath'() {
      this.navOpen = false;
    },
  },
  computed: {
    elLocale() {
      return this.$i18n.locale === 'zh' ? zhCn : en;
    },
    pageTitle() {
      const titles = {
        '/vms': '首 页',
        '/vms/scan': '扫 描',
        '/vms/ffservers': '引 擎',
        '/vms/tags': '标签',
        '/vms/upload': '上 传',
        '/vms/audit': '审 计',
        '/vms/setting': '设 置',
        '/vms/about': '关 于',
        '/vms/api': 'API',
        '/admin/user': '用 户',
        '/docs': '文 档',
      };
      return this.$t(titles[this.$route.path] || '首 页');
    },
  },
};
</script>

<style>
body,
html,
#app {
  width: 100%;
  min-height: 100%;
  padding: 0;
  margin: 0;
}

.sf-shell {
  display: flex;
  min-height: 100vh;
  background: var(--sf-bg);
}

.sf-workspace {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.sf-topbar {
  height: 64px;
  min-height: 64px;
  background: var(--sf-surface);
  border-bottom: 1px solid var(--sf-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 28px;
  position: sticky;
  top: 0;
  z-index: 20;
}

.sf-topbar-left {
  display: flex;
  align-items: center;
  gap: 9px;
  font-size: 13px;
}
.sf-breadcrumb {
  color: var(--sf-text-muted);
  font-weight: 500;
}
.sf-sep {
  color: #cbd5e1;
  font-size: 10px;
}
.sf-page-label {
  color: var(--sf-text);
  font-weight: 600;
}

.sf-topbar-right {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-left: auto;
}
.sf-divider {
  width: 1px;
  height: 20px;
  background: var(--sf-border);
}
.sf-menu-btn {
  display: none;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex: 0 0 auto;
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius);
  background: var(--sf-surface);
  color: var(--sf-text);
  font-size: 14px;
  cursor: pointer;
  transition: border-color 0.16s ease, color 0.16s ease;
}
.sf-menu-btn:hover {
  border-color: var(--sf-brand);
  color: var(--sf-brand);
}
.sf-nav-overlay {
  display: none;
}

.sf-content {
  padding: 24px 28px 36px;
  min-height: calc(100vh - 64px);
  box-sizing: border-box;
  min-width: 0;
  overflow-x: auto;
}

@media (max-width: 900px) {
  .sf-topbar {
    padding: 0 12px;
    gap: 8px;
  }
  .sf-topbar-left {
    display: none;
  }
  .sf-topbar-right {
    flex: 1;
    min-width: 0;
    gap: 10px;
    justify-content: flex-end;
  }
  .sf-topbar-right > form {
    flex: 1;
    min-width: 0;
  }
  .sf-topbar-right .search {
    width: 100%;
    max-width: 220px;
  }
  .sf-content {
    padding: 16px;
  }
}

@media (max-width: 640px) {
  .sf-menu-btn {
    display: inline-flex;
  }
  .sf-nav-overlay {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 35;
    background: rgba(15, 23, 42, 0.45);
  }
  .sf-topbar-right {
    gap: 8px;
  }
  .sf-topbar .sf-divider {
    display: none;
  }
}
</style>
