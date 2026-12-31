import { createRouter, createWebHistory } from "vue-router";
import { ElMessage } from "element-plus";
import store from "./store";
import i18n from "./lang/index.js";

const routes = [
  {
    path: "/install",
    name: "install",
    component: () => import("./components/admin/Install.vue"),
    meta: { plain: true },
  },
  {
    path: "/login",
    name: "login",
    component: () => import("./components/auth/Login.vue"),
    meta: { plain: true },
  },
  {
    path: "/register",
    name: "register",
    component: () => import("./components/auth/Register.vue"),
    meta: { plain: true },
  },
  {
    path: "/",
    name: "Vms",
    component: () => import("./components/app/Vms.vue"),
    meta: { requiresAuth: true },
  },
  {
    path: "/media",
    name: "Media",
    component: () => import("./components/app/Media.vue"),
    meta: { requiresAuth: true },
  },
  {
    path: "/labels",
    name: "Tags",
    component: () => import("./components/app/Tags.vue"),
    meta: { requiresAuth: true },
  },
  {
    path: "/engines",
    name: "Engines",
    component: () => import("./components/app/Engines.vue"),
    meta: { requiresAuth: true },
  },
  {
    path: "/upload",
    name: "Upload",
    component: () => import("./components/app/Upload.vue"),
    meta: { requiresAuth: true, requiresAdmin: true },
  },
  {
    path: "/audit-log",
    name: "Audit",
    component: () => import("./components/app/Audit.vue"),
    meta: { requiresAuth: true, requiresAdmin: true },
  },
  {
    path: "/scanner",
    name: "Scan",
    component: () => import("./components/app/Scan.vue"),
    meta: { requiresAuth: true },
  },
  {
    path: "/alert-center",
    name: "Alerts",
    component: () => import("./components/app/Alerts.vue"),
    meta: { requiresAuth: true },
  },
  {
    path: "/about",
    name: "About",
    component: () => import("./components/app/About.vue"),
    meta: { requiresAuth: true },
  },
  {
    path: "/api",
    name: "API",
    component: () => import("./components/app/API.vue"),
    meta: { requiresAuth: true },
  },
  {
    path: "/setting",
    name: "Setting",
    component: () => import("./components/app/Setting.vue"),
    meta: { requiresAuth: true, requiresAdmin: true },
  },
  {
    path: "/users",
    name: "User",
    component: () => import("./components/admin/User.vue"),
    meta: { requiresAuth: true, requiresAdmin: true },
  },
  {
    path: "/:catchAll(.*)*",
    name: "NotFound",
    component: () => import("./components/NotFound.vue"),
    meta: { plain: true },
  },
];

// Legacy paths kept working so old bookmarks and shared links still resolve.
const LEGACY_PAGES = {
  "/vms/media": "/media",
  "/vms/tags": "/labels",
  "/vms/ffservers": "/engines",
  "/vms/upload": "/upload",
  "/vms/audit": "/audit-log",
  "/vms/scan": "/scanner",
  "/vms/alerts": "/alert-center",
  "/vms/about": "/about",
  "/vms/api": "/api",
  "/vms/setting": "/setting",
  "/admin/user": "/users",
};

const LEGACY_VMS_TABS = {
  "0": "/media",
  "1": "/engines",
  "2": "/labels",
};

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior() {
    return { left: 0, top: 0 };
  },
  routes,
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
    value === "/register" ||
    value.indexOf("/register?") === 0 ||
    value === "/install" ||
    value.indexOf("/install?") === 0
  ) {
    return "/";
  }
  return value;
}

router.beforeEach(async (to, from, next) => {
  if (to.path === "/vms") {
    const target =
      LEGACY_VMS_TABS[String(to.query.tab)] ||
      (to.query.search_value ? "/media" : "/");
    return next({ path: target, query: to.query, replace: true });
  }
  if (LEGACY_PAGES[to.path]) {
    return next({ path: LEGACY_PAGES[to.path], query: to.query, replace: true });
  }
  let install;
  try {
    const refresh = ["/login", "/register", "/install"].includes(to.path);
    install = await store.dispatch("fetchInstalled", refresh);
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
    if (store.state.token) return next(safeRedirect(to.query.redirect));
    return next();
  }
  if (to.path === "/register") {
    if (store.state.token) return next(safeRedirect(to.query.redirect));
    if (!installed || !install.registrationEnabled) return next("/login");
    return next();
  }
  if (to.meta && to.meta.requiresAuth && !store.state.token) {
    return next({ path: "/login", query: { redirect: to.fullPath } });
  }
  if (to.meta && to.meta.requiresAdmin && !store.getters.isAdmin) {
    ElMessage.warning(i18n.global.t("auth.adminRequired"));
    return next("/");
  }
  return next();
});

export default router;
