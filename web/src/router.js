import i18n from './lang/index'
import Vue from "vue";
import router from "vue-router";
import Install from "./components/admin/Install.vue";
import Video from "./components/app/Video.vue";
import Tags from "./components/app/Tags.vue";
import Setting from "./components/app/Setting.vue";
import Scan from "./components/app/Scan.vue";
import About from "./components/app/About.vue";
import API from "./components/app/API.vue";
import Login from "./components/auth/Login.vue";
import User from "./components/admin/User.vue";
import MarkdownHome from "./components/markdown/Home.vue";
import Page from "./components/markdown/Page.vue";
import NotFound from "./components/NotFound.vue";

Vue.use(router);

export default new router({
  routes: [
      {
      path: "/install",
      name: "install",
      component: Install,
      meta: {
        plain: true,
      },
    },
    {
      path: "/login",
      name: "login",
      component: Login,
      meta: {
        plain: true,
      },
    },
    {
      path: "/",
      name: "root",
      component: Video,
    },
    {
      path: "/vms",
      name: "Video",
      component: Video,
    },
    {
      path: "/vms/tags",
      name: "Tags",
      component: Tags,
    },
    {
      path: "/vms/scan",
      name: "Scan",
      component: Scan,
    },
    {
      path: "/vms/about",
      name: "About",
      component: About,
    },
    {
      path: "/vms/api",
      name: "API",
      component: API,
    },
    {
      path: "/vms/setting",
      name: "Setting",
      component: Setting,
    },
    {
      path: "/admin/user",
      name: "User",
      component: User,
    },
    {
      path: "/mds",
      name: "MarkdownHome",
      component: MarkdownHome,
    },
    {
      path: "/md/*",
      name: "Page",
      component: Page,
    },
    {
      path: "/:catchAll(.*)*",
      name: "NotFound",
      component: NotFound,
    },
  ],
  mode: "history",
});
