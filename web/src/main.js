import Vue from "vue";

import ElementUI from "element-ui";
import "element-ui/lib/theme-chalk/index.css";
import "@/assets/fontawesome-free-5.15.4-web/css/all.css";
import DonMessage from "utils";
import i18n from "@/lang";

import "@/assets/main.css";
import App from "@/App.vue";
import router from "@/router";
import store from "./store";
import Plugin from "v-fit-columns";
import axios from "axios";
import { API_BASE } from "./utils/api";

import VueMarkdownEditor from "@kangc/v-md-editor";
import "@kangc/v-md-editor/lib/style/base-editor.css";

import githubTheme from "@kangc/v-md-editor/lib/theme/github.js";
import "@kangc/v-md-editor/lib/theme/style/github.css";

// 引入所有语言包
import hljs from "highlight.js";

VueMarkdownEditor.use(githubTheme, {
  Hljs: hljs,
});
Vue.prototype.$Message = new DonMessage();

// use plugin
Vue.use(ElementUI, { i18n: (key, value) => i18n.t(key, value) });
Vue.use(Plugin);
Vue.use(VueMarkdownEditor);

Vue.config.productionTip = false;

// Same-origin API by default; in development API_BASE is /__api, proxied by
// webpack-dev-server to the Flask backend. window.__SEASTART_API_BASE__ can
// override the origin at runtime when the SPA is served separately.
axios.defaults.baseURL = API_BASE || window.location.origin;
axios.defaults.headers.common["Accept"] = "application/json";

axios.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem("token");
    if (token) {
      config.headers["Authorization"] = "Bearer " + token;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

axios.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response && error.response.status;
    const current = router.currentRoute ? router.currentRoute.path : "";
    const url = String((error.config && error.config.url) || "").replace(/^\/+/, "");
    if (status === 401) {
      // Login attempts, setup calls and the self-service password dialog
      // surface their own errors instead of triggering an expired redirect.
      const skipRedirect =
        current === "/login" ||
        current === "/install" ||
        url === "login" ||
        url === "me/password" ||
        url === "logout";
      if (!skipRedirect && store.state.token) {
        store.commit("del_token");
        const target = router.currentRoute ? router.currentRoute.fullPath : "/";
        const query = { expired: "1" };
        if (
          target &&
          target !== "/" &&
          target.indexOf("/login") !== 0 &&
          target.indexOf("/install") !== 0
        ) {
          query.redirect = target;
        }
        router.replace({ path: "/login", query }).catch(() => {});
      }
    }
    // 403 responses are surfaced by the calling page/action with a specific
    // message (and the router guard blocks admin-only pages). No generic toast
    // here, so setup-token failures and read-only APIs report the real reason.
    return Promise.reject(error);
  }
);

// Make the configured axios instance available as this.$axios in components.
Vue.prototype.$axios = axios;
// Backwards-compatible global for any remaining components.
Vue.prototype.$config = { apiBase: API_BASE };

var vm = new Vue({
  el: "#app",
  router,
  store,
  i18n,
  render: (h) => h(App),
});
