import { createRouter, createWebHistory } from 'vue-router';
import Install from "./components/admin/Install.vue";
import Vms from "./components/app/Vms.vue";
import Setting from "./components/app/Setting.vue";
import Scan from "./components/app/Scan.vue";
import About from "./components/app/About.vue";
import API from "./components/app/API.vue";
import Login from "./components/auth/Login.vue";
import User from "./components/admin/User.vue";
import NotFound from "./components/NotFound.vue";

export default createRouter({
  history: createWebHistory(),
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
      component: Vms,
    },
    {
      path: "/vms",
      name: "Vms",
      component: Vms,
    },
    {
      path: "/vms/tags",
      redirect: "/vms?tab=2",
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
      path: "/:catchAll(.*)*",
      name: "NotFound",
      component: NotFound,
    },
  ],
});
