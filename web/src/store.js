import { defineStore } from 'pinia';

export const useConsoleStore = defineStore('console', {
  state: () => ({
    search_value: '',
    expand_row: '',
    token: '',
    user: '',
  }),
  actions: {
    set_search(value) {
      this.search_value = value;
    },
    set_expand(value) {
      this.expand_row = value;
    },
    set_token({ token, user }) {
      this.token = token;
      this.user = user || localStorage.getItem('user') || '';
      localStorage.setItem('token', token);
      if (this.user) localStorage.setItem('user', this.user);
    },
    del_token() {
      this.token = '';
      this.user = '';
      localStorage.removeItem('token');
      localStorage.removeItem('user');
    },
    hydrate() {
      this.token = localStorage.getItem('token') || '';
      this.user = localStorage.getItem('user') || '';
    },
  },
});

// Backwards-compatible $store bridge for Options API components
export const legacyStore = {
  get state() {
    return useConsoleStore();
  },
  commit(mutation, payload) {
    const store = useConsoleStore();
    if (typeof store[mutation] === 'function') {
      store[mutation](payload);
    } else {
      console.warn('Unknown store mutation:', mutation);
    }
  },
};
