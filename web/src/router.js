import { createRouter, createWebHistory } from "vue-router";
import { ElMessage } from "element-plus";
import store from "./store";
import Install from "./components/admin/Install.vue";
import Vms from "./components/app/Vms.vue";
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

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior() {
    return { left: 0, top: 0 };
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
      redirect: "/vms",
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
      redirect: "/vms?tab=2",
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
  if (
    value === "/login" ||
    value.indexOf("/login?") === 0 ||
    value === "/install" ||
    value.indexOf("/install?") === 0
  ) {
    return "/";
  }
  return value;
}

router.beforeEach(async (to, from, next) => {
  let install;
  try {
    install = await store.dispatch("fetchInstalled");
  } catch (e) {
    install = store.state.install;
  }
  const installed = !!(install && install.installed);

  if (!installed && to.path !== "/install") {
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
    ElMessage.warning("Admin permission required.");
    return next("/");
  }
  return next();
});

export default router;
