import Vue from "vue";
import router from "vue-router";
import Install from "../components/app/Install.vue";
import Video from "../components/app/Video.vue";
import Tags from "../components/app/Tags.vue";
import Setting from "../components/app/Setting.vue";
import Scan from "../components/app/Scan.vue";
import About from "../components/app/About.vue";
import API from "../components/app/API.vue";
import Login from "../components/auth/Login.vue";
import User from "../components/admin/User.vue";
import MarkdownHome from "../components/markdown/Home.vue";
import Page from "../components/markdown/Page.vue";
import Push from "../components/push/index.vue";
import NotFound from "../components/NotFound.vue";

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
      path: "/app",
      name: "Video",
      component: Video,
    },
    {
      path: "/app/tags",
      name: "Tags",
      component: Tags,
    },
    {
      path: "/app/scan",
      name: "Scan",
      component: Scan,
    },
    {
      path: "/app/about",
      name: "About",
      component: About,
    },
    {
      path: "/app/api",
      name: "API",
      component: API,
    },
    {
      path: "/app/setting",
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
      path: "/push",
      name: "Push",
      component: Push,
    },
    {
      path: "/:catchAll(.*)*",
      name: "NotFound",
      component: NotFound,
    },
  ],
  mode: "history",
});
