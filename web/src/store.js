import Vue from "vue";
import Vuex from "vuex";
import axios from "axios";
import createPersistedState from "vuex-persistedstate";
import { apiError } from "./utils/api";

Vue.use(Vuex);

function readStoredUser() {
  try {
    const raw = localStorage.getItem("user");
    const u = raw ? JSON.parse(raw) : null;
    return u && u.name ? { name: u.name, admin: !!u.admin } : null;
  } catch (e) {
    return null;
  }
}

function normalizeUser(user) {
  if (!user) return null;
  if (typeof user === "string") return { name: user, admin: false };
  const name = user.name || user.username || "";
  if (!name) return null;
  return { name: name, admin: !!user.admin };
}

// Module-level (non-reactive) promos so pollers/guards share one request.
let statsInFlight = null;
let installedInFlight = null;

const state = {
  token: localStorage.getItem("token") || "",
  user: readStoredUser(),
  search_value: "",
  expand_row: "",
  install: {
    loaded: false,
    installed: localStorage.getItem("installed") === "OK",
    setupRequired: false,
    setupTokenRequired: false,
  },
  system: {
    stats: null,
    fetchedAt: 0,
    loading: false,
    error: null,
    errorAt: 0,
    failures: 0,
  },
};

const mutations = {
  set_search(state, value) {
    state.search_value = value;
  },
  set_expand(state, value) {
    state.expand_row = value;
  },
  set_token(state, payload) {
    const p = payload || {};
    const token = p.token || "";
    const user = normalizeUser(p.user);
    state.token = token;
    state.user = token ? user : null;
    if (token && user) {
      localStorage.setItem("token", token);
      localStorage.setItem("user", JSON.stringify(user));
    } else {
      localStorage.removeItem("token");
      localStorage.removeItem("user");
    }
  },
  del_token(state) {
    state.token = "";
    state.user = null;
    localStorage.removeItem("token");
    localStorage.removeItem("user");
    state.system = {
      stats: null,
      fetchedAt: 0,
      loading: false,
      error: null,
      errorAt: 0,
      failures: 0,
    };
  },
  set_install_state(state, patch) {
    state.install = Object.assign({}, state.install, patch || {});
    if (state.install.loaded) {
      if (state.install.installed) localStorage.setItem("installed", "OK");
      else localStorage.removeItem("installed");
    }
  },
  SYSTEM_LOADING(state) {
    state.system.loading = true;
  },
  SYSTEM_SUCCESS(state, payload) {
    state.system.stats = payload.stats;
    state.system.fetchedAt = payload.at;
    state.system.loading = false;
    state.system.error = null;
    state.system.errorAt = 0;
    state.system.failures = 0;
  },
  SYSTEM_ERROR(state, payload) {
    state.system.loading = false;
    state.system.error = payload.message;
    state.system.errorAt = payload.at;
    state.system.failures += 1;
  },
};

const actions = {
  // GET /installed is public. Used by the router guard and the install flow.
  fetchInstalled({ commit, state }, force) {
    if (state.install.loaded && !force) return Promise.resolve(state.install);
    if (installedInFlight) return installedInFlight;
    installedInFlight = axios
      .get("installed")
      .then((res) => {
        const body = res.data || {};
        const d = body.data && typeof body.data === "object" ? body.data : body;
        commit("set_install_state", {
          loaded: true,
          installed: !!d.installed,
          setupRequired: !!d.setup_required,
          setupTokenRequired: !!d.setup_token_required,
        });
        return state.install;
      })
      .catch(() => {
        // Keep the cached installed flag (localStorage) when the API is down.
        commit("set_install_state", { loaded: true });
        return state.install;
      })
      .then((result) => {
        installedInFlight = null;
        return result;
      });
    return installedInFlight;
  },

  // GET /stats: single shared poller fetches; components read state.system.stats.
  fetchStats({ commit, state }) {
    if (!state.token) return Promise.resolve(null);
    if (statsInFlight) return statsInFlight;
    commit("SYSTEM_LOADING");
    statsInFlight = axios
      .get("stats")
      .then((res) => {
        const body = res.data || {};
        const d =
          body.data && typeof body.data === "object" ? body.data : {};
        // Be tolerant of both {status, data:{typed}} and flat typed responses.
        const merged = Object.assign({}, body, d);
        delete merged.data;
        delete merged.status;
        commit("SYSTEM_SUCCESS", { stats: merged, at: Date.now() });
        return merged;
      })
      .catch((error) => {
        const e = apiError(error);
        commit("SYSTEM_ERROR", {
          message: e.message || e.code || "Request failed",
          at: Date.now(),
        });
        throw e;
      })
      .then(
        (result) => {
          statsInFlight = null;
          return result;
        },
        (err) => {
          statsInFlight = null;
          throw err;
        }
      );
    return statsInFlight;
  },
};

export default new Vuex.Store({
  plugins: [
    createPersistedState({
      storage: window.localStorage,
      // Auth is stored explicitly under token/user by set_token/del_token;
      // only UI preferences are persisted here. System status is always fresh.
      paths: ["search_value", "expand_row"],
    }),
  ],
  state,
  mutations,
  actions,
  getters: {
    isAdmin: (state) => !!(state.user && state.user.admin),
    currentUser: (state) => state.user,
    systemStats: (state) => state.system.stats,
  },
});
