import Vue from "vue";
import Router from "vue-router";
import { Message } from "element-ui";
import store from "./store";
import Install from "./components/admin/Install.vue";
import Vms from "./components/app/Vms.vue";
import Tags from "./components/app/Tags.vue";
import FFserver from "./components/app/FFserver.vue";
import Setting from "./components/app/Setting.vue";
import Scan from "./components/app/Scan.vue";
import Upload from "./components/app/Upload.vue";
import Audit from "./components/app/Audit.vue";
import About from "./components/app/About.vue";
import API from "./components/app/API.vue";
import Login from "./components/auth/Login.vue";
import User from "./components/admin/User.vue";
import MarkdownHome from "./components/markdown/Home.vue";
import Page from "./components/markdown/Page.vue";
import NotFound from "./components/NotFound.vue";

Vue.use(Router);

const router = new Router({
  mode: "history",
  scrollBehavior() {
    return { x: 0, y: 0 };
  },
  routes: [
    {
      path: "/install",
      name: "install",
      component: Install,
      meta: { plain: true },
    },
    {
      path: "/login",
      name: "login",
      component: Login,
      meta: { plain: true },
    },
    {
      path: "/",
      name: "root",
      component: Vms,
      meta: { requiresAuth: true },
    },
    {
      path: "/vms",
      name: "Vms",
      component: Vms,
      meta: { requiresAuth: true },
    },
    {
      path: "/vms/ffservers",
      name: "Engines",
      component: FFserver,
      meta: { requiresAuth: true },
    },
    {
      path: "/vms/upload",
      name: "Upload",
      component: Upload,
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: "/vms/audit",
      name: "Audit",
      component: Audit,
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: "/vms/tags",
      name: "Tags",
      component: Tags,
      meta: { requiresAuth: true },
    },
    {
      path: "/vms/scan",
      name: "Scan",
      component: Scan,
      meta: { requiresAuth: true },
    },
    {
      path: "/vms/about",
      name: "About",
      component: About,
      meta: { requiresAuth: true },
    },
    {
      path: "/vms/api",
      name: "API",
      component: API,
      meta: { requiresAuth: true },
    },
    {
      path: "/vms/setting",
      name: "Setting",
      component: Setting,
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: "/admin/user",
      name: "User",
      component: User,
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    // Markdown SPA routes live under /docs so they do not collide with the
    // markdown data API (/mds, /md/<name>).
    {
      path: "/docs",
      name: "MarkdownHome",
      component: MarkdownHome,
      meta: { requiresAuth: true },
    },
    {
      path: "/docs/:name",
      name: "Page",
      component: Page,
      meta: { requiresAuth: true },
    },
    {
      path: "/:catchAll(.*)*",
      name: "NotFound",
      component: NotFound,
      meta: { plain: true },
    },
  ],
});

function safeRedirect(value) {
  if (
    typeof value !== "string" ||
    value.charAt(0) !== "/" ||
    value.indexOf("//") === 0
  ) {
    return "/";
  }
  if (value === "/login" || value.indexOf("/login?") === 0 || value === "/install" || value.indexOf("/install?") === 0) {
    return "/";
  }
  return value;
}

router.beforeEach(async (to, from, next) => {
  // The install state is fetched once per page load (GET /installed is public).
  let install;
  try {
    install = await store.dispatch("fetchInstalled");
  } catch (e) {
    install = store.state.install;
  }
  const installed = !!(install && install.installed);

  if (!installed && to.path !== "/install") {
    // An administrator can exist before setup is marked finished; allow
    // signing in so the wizard can resume at the network/finish steps.
    const canSignIn =
      to.path === "/login" &&
      install &&
      install.loaded &&
      install.setupRequired === false;
    if (!canSignIn) return next("/install");
  }
  if (installed && to.path === "/install") {
    return next(store.state.token ? "/" : "/login");
  }
  if (to.path === "/login") {
    if (store.state.token) {
      return next(safeRedirect(to.query.redirect));
    }
    return next();
  }
  if (to.meta && to.meta.requiresAuth && !store.state.token) {
    return next({ path: "/login", query: { redirect: to.fullPath } });
  }
  if (to.meta && to.meta.requiresAdmin && !store.getters.isAdmin) {
    Message.warning("Admin permission required.");
    return next("/");
  }
  return next();
});

export default router;
