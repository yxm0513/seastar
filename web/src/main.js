import { createApp } from "vue";
import ElementPlus, { ElMessage, ElMessageBox } from "element-plus";
import "element-plus/dist/index.css";
import "@/assets/fontawesome-free-5.15.4-web/css/all.css";
import DonMessage from "@/utils/index.js";
import i18n from "@/lang/index.js";

import "@/assets/element.scss";
import "@/assets/main.css";
import App from "@/App.vue";
import router from "@/router";
import store from "./store";
import axios from "axios";
import { API_BASE } from "./utils/api";
import hljs from "highlight.js";

import VMdEditor from "@kangc/v-md-editor";
import "@kangc/v-md-editor/lib/style/base-editor.css";
import githubTheme from "@kangc/v-md-editor/lib/theme/github.js";
import "@kangc/v-md-editor/lib/theme/style/github.css";

VMdEditor.use(githubTheme, { Hljs: hljs });

axios.defaults.baseURL = API_BASE || window.location.origin;
axios.defaults.headers.common["Accept"] = "application/json";

axios.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem("token");
    if (token && config.url !== "login") {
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
    const current = router.currentRoute.value
      ? router.currentRoute.value.path
      : "";
    const url = String((error.config && error.config.url) || "").replace(/^\/+/, "");
    if (status === 401) {
      const skipRedirect =
        current === "/login" ||
        current === "/install" ||
        url === "login" ||
        url === "me/password" ||
        url === "logout";
      if (!skipRedirect && store.state.token) {
        store.commit("del_token");
        const target = router.currentRoute.value
          ? router.currentRoute.value.fullPath
          : "/";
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
    return Promise.reject(error);
  }
);

const app = createApp(App);
app.config.globalProperties.$axios = axios;
app.config.globalProperties.$config = { apiBase: API_BASE };
app.config.globalProperties.$Message = new DonMessage();
app.config.globalProperties.$message = ElMessage;
app.config.globalProperties.$confirm = ElMessageBox.confirm;
app.use(store);
app.use(i18n);
app.use(router);
app.use(ElementPlus, { i18n: (key, value) => i18n.global.t(key, value) });
app.use(VMdEditor);
app.mount("#app");
