import { createApp } from 'vue';
import ElementPlus, { ElMessage, ElMessageBox } from 'element-plus';
import 'element-plus/dist/index.css';
import '@/assets/fontawesome-free-5.15.4-web/css/all.css';
import DonMessage from '@/utils/index.js';
import i18n from '@/lang/index.js';

import '@/assets/element.scss';
import '@/assets/main.css';
import App from '@/App.vue';
import router from '@/router';
import { createPinia } from 'pinia';
import { legacyStore, useConsoleStore } from '@/store.js';
import axios from 'axios';

// Runtime config injected by Vite (see vite.config.js) or docker entrypoint
const runtimeConfig = window.__STREAMIFY_CONFIG__ || {};
const config = {
  ip: runtimeConfig.ip || location.hostname,
  port: runtimeConfig.port || 3700,
};

axios.defaults.baseURL = 'http://' + config.ip + ':' + config.port;

axios.interceptors.request.use(
  (cfg) => {
    const token = localStorage.getItem('token');
    cfg.headers['Access-Control-Allow-Origin'] = '*';
    cfg.headers['Access-Control-Allow-Methods'] =
      'GET, POST, PATCH, PUT, DELETE, OPTIONS';
    if (token && cfg.url !== 'login') {
      cfg.headers['Authorization'] = `Bearer ${token}`;
    }
    return cfg;
  },
  (error) => Promise.reject(error)
);

axios.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      useConsoleStore().del_token();
      router.push('/login');
    }
    return Promise.reject(error);
  }
);

router.beforeEach((to, from, next) => {
  if (to.path !== '/install' && !localStorage.installed) {
    next({ path: '/install' });
  } else if (to.meta.required) {
    if (localStorage.token) {
      useConsoleStore().hydrate();
      next();
    } else {
      next({ path: '/login' });
    }
  } else {
    next();
  }
});

const app = createApp(App);
app.config.globalProperties.$axios = axios;
app.config.globalProperties.$config = config;
app.config.globalProperties.$Message = new DonMessage();
app.config.globalProperties.$message = ElMessage;
app.config.globalProperties.$confirm = ElMessageBox.confirm;
app.config.globalProperties.$store = legacyStore;

app.use(createPinia());
app.use(i18n);
app.use(router);
app.use(ElementPlus, { i18n: (key, value) => i18n.global.t(key, value) });

// Resolve installation state before mounting so the first route guard sees it
axios
  .get('sysinfo')
  .then((res) => {
    if (res.data.status === 'ok') {
      const sysinfo = res.data.config;
      if (sysinfo && sysinfo.installed) {
        localStorage.setItem('installed', 'OK');
      }
    }
  })
  .catch((error) => {
    console.error('sysinfo check failed:', error);
  })
  .finally(() => {
    app.mount('#app');
  });
