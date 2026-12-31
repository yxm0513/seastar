<template>
  <form @submit.prevent="submitSearch">
    <div class="search">
      <input :placeholder="$t('搜索')" :aria-label="$t('搜索')" v-model="search_value" />
      <button type="submit" class="search-btn" :aria-label="$t('搜索')">
        <i class="fas fa-search"></i>
      </button>
    </div>
  </form>
</template>

<script>
//https://freefrontend.com/css-search-boxes/
export default {
  components: {},
  data() {
    return {
      search_value: "",
    };
  },
  methods: {
    submitSearch(event) {
      if (event && event.preventDefault) event.preventDefault();
      this.$store.commit("set_search", this.search_value);
      const target = String(this.search_value || "").trim()
        ? { path: "/media", query: { search_value: this.search_value } }
        : { path: "/media" };
      this.$router.push(target).catch((err) => {
        if (
          err.name !== "NavigationDuplicated" &&
          !err.message.includes(
            "Avoided redundant navigation to current location"
          )
        ) {
          console.error(err);
        }
      });
    },
  },
  created() {
    this.search_value = this.$store.state.search_value;
  },
};
</script>

<style scoped>
.search {
  width: 240px;
  display: flex;
  align-items: center;
  position: relative;
  background: var(--sf-surface-2);
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius);
  transition: border-color 0.16s ease, box-shadow 0.16s ease, background 0.16s ease;
}
.search:focus-within {
  border-color: var(--sf-border-strong);
  box-shadow: 0 0 0 3px rgba(29, 36, 47, 0.04);
}
.search input {
  width: 100%;
  height: 32px;
  border: none;
  background: transparent;
  padding: 0 34px 0 12px;
  font-family: inherit;
  font-size: 13px;
  color: var(--sf-ink);
  outline: none;
  box-sizing: border-box;
}
.search input::placeholder {
  color: var(--sf-ash);
}
.search-btn {
  position: absolute;
  right: 4px;
  top: 50%;
  transform: translateY(-50%);
  width: 26px;
  height: 26px;
  border: none;
  background: transparent;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--sf-fog);
  cursor: pointer;
  font-size: 12px;
  border-radius: 4px;
}
.search-btn:hover {
  color: var(--sf-accent-text);
}
</style>
