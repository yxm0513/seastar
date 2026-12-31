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
      <router-link to="/" class="sf-brand">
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
        <el-dropdown trigger="click" popper-class="sf-theme-pop" @command="setTheme">
          <button
            type="button"
            class="sf-theme-btn"
            :aria-label="$t('theme.label')"
            :title="$t('theme.label')"
          >
            <i class="fas fa-palette"></i>
            <span class="sf-theme-name">{{ theme === 'grafbase' ? 'Grafbase' : 'Prisma' }}</span>
            <i class="fas fa-chevron-down caret"></i>
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item
                v-for="option in themes"
                :key="option"
                :command="option"
                :class="{ 'is-active': theme === option }"
              >
                <span>{{ option === 'grafbase' ? 'Grafbase' : 'Prisma' }}</span>
                <i v-if="theme === option" class="fas fa-check"></i>
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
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
import zhTw from 'element-plus/es/locale/lang/zh-tw';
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
    return { navOpen: false, theme: 'prisma', themes: ['prisma', 'grafbase'] };
  },
  created() {
    this.applyTheme(this.readStoredTheme());
    this.applyLang(this.$i18n.locale);
  },
  watch: {
    '$route.fullPath'() {
      this.navOpen = false;
    },
    '$i18n.locale'(value) {
      this.applyLang(value);
    },
  },
  computed: {
    elLocale() {
      if (this.$i18n.locale === 'zh-TW') return zhTw;
      return this.$i18n.locale === 'zh' ? zhCn : en;
    },
  },
  methods: {
    applyLang(locale) {
      const map = { zh: 'zh-CN', 'zh-TW': 'zh-TW', en: 'en' };
      document.documentElement.lang = map[locale] || 'zh-CN';
    },
    readStoredTheme() {
      let saved = '';
      try {
        saved = window.localStorage.getItem('seastart-theme') || '';
      } catch (e) {
        saved = '';
      }
      return this.themes.includes(saved) ? saved : 'prisma';
    },
    applyTheme(value) {
      this.theme = value;
      document.documentElement.setAttribute('data-theme', value);
      try {
        window.localStorage.setItem('seastart-theme', value);
      } catch (e) {
        /* storage may be disabled */
      }
    },
    setTheme(value) {
      if (this.themes.includes(value)) this.applyTheme(value);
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
  background: var(--sf-bg);
}

.sf-shell {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
  background: var(--sf-bg);
  color: var(--sf-text);
}

.sf-header {
  height: 60px;
  min-height: 60px;
  background: var(--sf-carbon);
  border-bottom: 1px solid var(--sf-border);
  box-shadow: var(--sf-shadow-sm);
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
  width: 30px;
  height: 30px;
  border-radius: 6px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--sf-brand);
  border: 1px solid var(--sf-brand);
  color: var(--sf-ink);
  font-size: 14px;
  flex: 0 0 auto;
}
.sf-brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.15;
}
.sf-brand-name {
  color: var(--sf-ink);
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0.02em;
}
.sf-brand-sub {
  color: var(--sf-steel);
  font-size: 9px;
  font-weight: 500;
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
  width: 32px;
  height: 32px;
  flex: 0 0 auto;
  border: 1px solid var(--sf-border);
  border-radius: 6px;
  background: #ffffff;
  color: var(--sf-ink);
  font-size: 13px;
  cursor: pointer;
  transition: border-color 0.14s ease, color 0.14s ease, background-color 0.14s ease;
}
.sf-menu-btn:hover {
  border-color: var(--sf-accent-border);
  background: var(--sf-accent-soft);
  color: var(--sf-accent-text);
}
.sf-theme-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius);
  background: #ffffff;
  color: var(--sf-ink);
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: border-color 0.14s ease, color 0.14s ease, background-color 0.14s ease;
}
.sf-theme-btn > i:first-child,
.sf-theme-btn .caret {
  font-size: 10px;
  color: var(--sf-steel);
}
.sf-theme-btn:hover {
  border-color: var(--sf-accent-border);
  background: var(--sf-accent-soft);
  color: var(--sf-accent-text);
}
.sf-theme-btn:hover > i {
  color: var(--sf-accent-text);
}
.sf-theme-pop .el-dropdown-menu__item {
  display: flex;
  align-items: center;
  gap: 16px;
}
.sf-theme-pop .el-dropdown-menu__item i {
  margin-left: auto;
  font-size: 11px;
}
.sf-theme-pop .el-dropdown-menu__item.is-active {
  color: var(--sf-accent-text);
  background: var(--sf-accent-soft);
  font-weight: 600;
}
.sf-nav-overlay {
  display: none;
}

.sf-content {
  flex: 1;
  width: 100%;
  max-width: 1200px;
  margin: 0 auto;
  padding: 24px 24px 40px;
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
    background: rgba(29, 36, 47, 0.28);
  }
  .sf-content {
    padding: 16px;
  }
}

@media (max-width: 640px) {
  .sf-header {
    padding: 0 12px;
    gap: 8px;
    height: 56px;
    min-height: 56px;
  }
  .sf-brand > .sf-brand-text {
    display: none;
  }
  .sf-brand-mark {
    width: 28px;
    height: 28px;
    font-size: 13px;
  }
  .sf-header-right {
    gap: 8px;
  }
  .sf-header .sf-divider {
    display: none;
  }
  .sf-theme-btn {
    padding: 0 8px;
  }
  .sf-theme-name,
  .sf-theme-btn .caret {
    display: none;
  }
  .sf-content {
    padding: 14px 12px 24px;
  }
}
</style>
