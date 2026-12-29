<template>
  <aside class="sf-sidebar" :class="{ 'is-open': open }" @click="$emit('close')">
    <router-link to="/vms" class="sf-brand">
      <span class="sf-brand-mark"><i class="fas fa-satellite-dish"></i></span>
      <span class="sf-brand-text">
        <span class="sf-brand-name">SeaStar</span>
        <span class="sf-brand-sub">{{ $t('nav.tagline') }}</span>
      </span>
    </router-link>

    <nav class="sf-nav">
      <div class="sf-nav-label">{{ $t('工作区') }}</div>
      <router-link to="/vms" class="sf-nav-item" exact-active-class="is-active">
        <i class="fas fa-video"></i>
        <span>{{ $t('首 页') }}</span>
      </router-link>
      <router-link to="/vms/ffservers" class="sf-nav-item" active-class="is-active">
        <i class="fas fa-server"></i>
        <span>{{ $t('引 擎') }}</span>
      </router-link>
      <router-link to="/vms/scan" class="sf-nav-item" active-class="is-active">
        <i class="fas fa-crosshairs"></i>
        <span>{{ $t('扫 描') }}</span>
      </router-link>
      <router-link to="/docs" class="sf-nav-item" active-class="is-active">
        <i class="fas fa-file-alt"></i>
        <span>{{ $t('文 档') }}</span>
      </router-link>
      <template v-if="isAdmin">
        <router-link to="/vms/upload" class="sf-nav-item" active-class="is-active">
          <i class="fas fa-upload"></i>
          <span>{{ $t('上 传') }}</span>
        </router-link>
        <router-link to="/vms/audit" class="sf-nav-item" active-class="is-active">
          <i class="fas fa-clipboard-list"></i>
          <span>{{ $t('审 计') }}</span>
        </router-link>
        <router-link to="/admin/user" class="sf-nav-item" active-class="is-active">
          <i class="fas fa-users"></i>
          <span>{{ $t('用 户') }}</span>
        </router-link>
      </template>
      <div class="sf-nav-label">{{ $t('系统') }}</div>
      <router-link to="/vms/alerts" class="sf-nav-item" active-class="is-active">
        <i class="fas fa-bell"></i>
        <span>{{ $t('告 警') }}</span>
      </router-link>
      <router-link to="/vms/setting" class="sf-nav-item" active-class="is-active">
        <i class="fas fa-sliders-h"></i>
        <span>{{ $t('设 置') }}</span>
      </router-link>
      <router-link to="/vms/about" class="sf-nav-item" active-class="is-active">
        <i class="fas fa-info-circle"></i>
        <span>{{ $t('关 于') }}</span>
      </router-link>
      <router-link to="/vms/api" class="sf-nav-item" active-class="is-active">
        <i class="fas fa-code"></i>
        <span>API</span>
      </router-link>
    </nav>

    <div class="sf-sidebar-footer">
      <span class="sf-status-dot"></span>
      <span>SeaStar v3.1.0</span>
    </div>
  </aside>
</template>

<script>
export default {
  name: 'NavMenu',
  props: {
    open: { type: Boolean, default: false },
  },
  emits: ['close'],
  computed: {
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
  },
};
</script>

<style scoped>
.sf-sidebar {
  width: 232px;
  min-width: 232px;
  height: 100vh;
  background: var(--sf-sidebar);
  color: var(--sf-sidebar-text);
  display: flex;
  flex-direction: column;
  position: sticky;
  top: 0;
  overflow-y: auto;
}

.sf-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 22px 20px 20px;
  text-decoration: none;
  border-bottom: 1px solid rgba(148, 163, 184, 0.14);
}
.sf-brand-mark {
  width: 38px;
  height: 38px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #2563eb, #0d9488);
  color: #fff;
  font-size: 18px;
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.35);
}
.sf-brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.2;
}
.sf-brand-name {
  color: #f8fafc;
  font-size: 17px;
  font-weight: 700;
  letter-spacing: -0.02em;
}
.sf-brand-sub {
  color: #64748b;
  font-size: 9px;
  font-weight: 600;
  letter-spacing: 0.12em;
  margin-top: 4px;
}

.sf-nav {
  padding: 16px 12px;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.sf-nav-label {
  color: #64748b;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  padding: 12px 12px 6px;
}
.sf-nav-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border-radius: var(--sf-radius);
  color: var(--sf-sidebar-text);
  text-decoration: none;
  font-size: 13px;
  font-weight: 500;
  transition: background-color 0.16s ease, color 0.16s ease;
}
.sf-nav-item i {
  width: 18px;
  text-align: center;
  font-size: 14px;
  color: #94a3b8;
}
.sf-nav-item:hover {
  background: var(--sf-sidebar-hover);
  color: #f8fafc;
}
.sf-nav-item.is-active {
  background: rgba(37, 99, 235, 0.18);
  color: #fff;
  box-shadow: inset 3px 0 0 #3b82f6;
}
.sf-nav-item.is-active i {
  color: #60a5fa;
}

.sf-sidebar-footer {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 16px 20px;
  border-top: 1px solid rgba(148, 163, 184, 0.14);
  color: #64748b;
  font-size: 11px;
  font-family: var(--sf-font-mono);
}
.sf-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--sf-success);
  box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.16);
}

@media (max-width: 760px) {
  .sf-sidebar {
    width: 188px;
    min-width: 188px;
  }
  .sf-brand {
    padding: 16px 14px;
  }
  .sf-brand-sub {
    display: none;
  }
  .sf-nav {
    padding: 12px 8px;
  }
  .sf-nav-label {
    padding: 10px 8px 4px;
  }
  .sf-sidebar-footer {
    padding: 12px 14px;
  }
}

@media (max-width: 640px) {
  .sf-sidebar {
    position: fixed;
    top: 0;
    left: 0;
    z-index: 40;
    width: 232px;
    min-width: 232px;
    transform: translateX(-102%);
    transition: transform 0.2s ease;
    box-shadow: 0 20px 50px rgba(2, 6, 23, 0.45);
  }
  .sf-sidebar.is-open {
    transform: translateX(0);
  }
  .sf-brand {
    padding: 22px 20px 20px;
  }
  .sf-brand-sub {
    display: block;
  }
  .sf-nav {
    padding: 16px 12px;
  }
  .sf-nav-label {
    padding: 12px 12px 6px;
  }
  .sf-sidebar-footer {
    padding: 16px 20px;
  }
}
</style>
