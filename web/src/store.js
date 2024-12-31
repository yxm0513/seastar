import i18n from './lang/index'
import Vue from "vue";
import Vuex from "vuex";
import createPersistedState from "vuex-persistedstate";

Vue.use(Vuex);

// the root, initial state object
const state = {
  search_value: "",
  expand_row: "",
  token: "",
};

// define the possible mutations that can be applied to our state
const mutations = {
  set_search(state, value) {
    // 增加一个带参数的mutations方法
    state.search_value = value;
  },
  set_expand(state, value) {
    // 增加一个带参数的mutations方法
    state.expand_row = value;
  },
  set_token(state, { token, user }) {
    state.token = token;
    state.user = user;
    localStorage.setItem("token", token);
    localStorage.setItem("user", user);
    //localStorage.token = token
    //localStorage.user = user
  },
  del_token(state) {
    state.token = "";
    localStorage.removeItem("token");
    localStorage.removeItem("user");
  },
};

// create the Vuex instance by combining the state and mutations objects
// then export the Vuex store for use by our components
export default new Vuex.Store({
  plugins: [
    createPersistedState({
      storage: window.sessionStorage,
    }),
  ],
  state,
  mutations,
});
