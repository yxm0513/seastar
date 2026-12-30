<template>
  <el-config-provider :locale="elLocale">
  <div class="sf-shell">
    <header v-if="!$route.meta.plain" class="sf-header">
      <button
        type="button"
        class="sf-menu-btn"
        :aria-label="$t('nav.toggle')"
        :aria-expanded="navOpen ? 'true' : 'false'"
        @click="navOpen = !navOpen"
      >
        <i class="fas fa-bars"></i>
      </button>
      <router-link to="/vms" class="sf-brand">
        <span class="sf-brand-mark"><i class="fas fa-satellite-dish"></i></span>
        <span class="sf-brand-text">
          <span class="sf-brand-name">SeaStar</span>
          <span class="sf-brand-sub">{{ $t('nav.tagline') }}</span>
        </span>
      </router-link>
      <NavMenu :open="navOpen" @close="navOpen = false" />
      <div class="sf-header-right">
        <Search />
        <AlertBell />
        <span class="sf-divider"></span>
        <LanguageSelector />
        <UserMenu />
      </div>
    </header>

    <main class="sf-content">
      <router-view :key="$route.path"></router-view>
    </main>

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
import AlertBell from './components/app/AlertBell.vue';

export default {
  components: {
    NavMenu,
    LanguageSelector,
    Search,
    UserMenu,
    AlertBell,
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
  flex-direction: column;
  min-height: 100vh;
  background: var(--sf-bg);
}

.sf-header {
  height: 64px;
  min-height: 64px;
  background: var(--sf-surface);
  border-bottom: 1px solid var(--sf-border);
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 0 24px;
  position: sticky;
  top: 0;
  z-index: 30;
}

.sf-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  text-decoration: none;
  flex: 0 0 auto;
}
.sf-brand-mark {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #2563eb, #0d9488);
  color: #fff;
  font-size: 16px;
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.28);
  flex: 0 0 auto;
}
.sf-brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.15;
}
.sf-brand-name {
  color: var(--sf-text);
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.02em;
}
.sf-brand-sub {
  color: var(--sf-text-muted);
  font-size: 9px;
  font-weight: 600;
  letter-spacing: 0.1em;
}

.sf-header-right {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-left: auto;
  min-width: 0;
}
.sf-header-right > form {
  flex: 0 1 240px;
  min-width: 0;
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
  flex: 1;
  padding: 24px 28px 36px;
  box-sizing: border-box;
  min-width: 0;
  overflow-x: auto;
}

@media (max-width: 1023px) {
  .sf-header {
    padding: 0 16px;
    gap: 10px;
  }
  .sf-menu-btn {
    display: inline-flex;
  }
  .sf-header-right {
    flex: 1;
    justify-content: flex-end;
    gap: 10px;
  }
  .sf-header-right > form {
    flex: 1 1 auto;
    max-width: 220px;
    margin-left: auto;
  }
  .sf-header-right .search {
    width: 100%;
  }
  .sf-nav-overlay {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 40;
    background: rgba(15, 23, 42, 0.45);
  }
  .sf-content {
    padding: 16px;
  }
}

@media (max-width: 640px) {
  .sf-header {
    padding: 0 12px;
    gap: 8px;
    height: 58px;
    min-height: 58px;
  }
  .sf-brand > .sf-brand-text {
    display: none;
  }
  .sf-brand-mark {
    width: 30px;
    height: 30px;
    font-size: 14px;
    box-shadow: none;
  }
  .sf-header-right {
    gap: 8px;
  }
  .sf-header .sf-divider {
    display: none;
  }
  .sf-content {
    padding: 14px 12px 24px;
  }
}
</style>
