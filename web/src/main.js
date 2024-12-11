import Vue from "vue";
import ElementUI, { Message } from "element-ui";

import JwPagination from "jw-vue-pagination";
import "element-ui/lib/theme-chalk/index.css";
import "./assets/fontawesome-free-5.15.4-web/css/all.css";
import "./assets/main.css";
import App from "./App.vue";
import router from "./router";
import store from "./store";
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

const showMessage = Symbol("showMessage");
class DonMessage {
  success(options, single = true) {
    this[showMessage]("success", options, single);
  }
  warning(options, single = true) {
    this[showMessage]("warning", options, single);
  }
  info(options, single = true) {
    this[showMessage]("info", options, single);
  }
  error(options, single = true) {
    this[showMessage]("error", options, single);
  }

  [showMessage](type, options, single) {
    if (single) {
      //Determine whether message already exists
      if (document.getElementsByClassName("el-message").length === 0) {
        Message[type](options);
      }
    } else {
      Message[type](options);
    }
  }
}

Vue.prototype.$Message = new DonMessage();

// use plugin
Vue.use(ElementUI);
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


console.log('test1')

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
  render: (h) => h(App),
});




