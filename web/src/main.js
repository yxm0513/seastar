import Vue from "vue";

import ElementUI, { Message } from "element-ui";
import JwPagination from "jw-vue-pagination";
import "element-ui/lib/theme-chalk/index.css";
import "@/assets/fontawesome-free-5.15.4-web/css/all.css";
import DonMessage from "utils"
import i18n from '@/lang';

import "@/assets/element.scss";
import "@/assets/main.css";
import App from "@/App.vue";
import router from "@/router";
import store from "@/store";
import Plugin from "v-fit-columns";
import axios from "axios";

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
Vue.use(ElementUI, {i18n: (key, value) => i18n.t(key, value)});
Vue.use(Plugin);
Vue.component("jw-pagination", JwPagination);
Vue.use(VueMarkdownEditor);

Vue.config.productionTip = false;


//var config = {"ip": location.hostname, "port": '${be_port}'}
var config = {"ip": location.hostname, "port": '3700'}

axios.defaults.baseURL = "http://" + config.ip  + ":" + config.port;

axios.interceptors.request.use(
  (config) => {
    let token = localStorage.getItem("token");
    config.headers["Access-Control-Allow-Origin"] = "*";
    config.headers["Access-Control-Allow-Methods"] =
      "GET, POST, PATCH, PUT, DELETE, OPTIONS";
    if (token && config["url"] !== "login") {
      config.headers["Authorization"] = `Bearer ${token}`;
    }
    return config;
  },
  (error) => {
    return Promise.reject(error);
  }
);

axios.interceptors.response.use(
  (response) => {
    return response;
  },
  (error) => {
    if (error.response) {
      switch (error.response.status) {
        case 401:
          store.commit("del_token");
          router.push("/login");
      }
    }
    return Promise.reject(error);
  }
);


// global variable
Vue.prototype.$axios = axios;
Vue.prototype.$config = config

axios
.get("sysinfo")
.then((res) => {
  console.log('test')
  if(res.data.status === "ok"){
    const sysinfo = res.data.config;
    console.log(sysinfo)
    if (sysinfo && sysinfo.installed) {
      localStorage.setItem("installed", "OK")
    }
  }
})
.catch((error) => {
  console.error(error);
});


router.beforeEach((to, from, next) => {
  if (to.path !== '/install' && !localStorage.installed){
      next({
        path: "/install",
      });
  }
  else if (to.meta.required) {
    if (localStorage.token) {
      store.commit("set_token", localStorage.token);
      next();
    } else {
      next({
        path: "/login",
      });
    }
  } else {
    next();
  }
});

router.afterEach((to, from, next) => {});

var vm = new Vue({
  el: "#app",
  router,
  store,
  i18n,
  render: (h) => h(App),
});




