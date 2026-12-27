<template>
  <form>
    <div class="search">
      <input :placeholder="$t('搜索')" v-model="search_value" @keydown.enter.prevent="submitSearch" />
      <span @click="submitSearch"><i class="fas fa-search"></i></span>
    </div>
  </form>
</template>

<script>
import i18n from '../../lang/index'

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
      event.preventDefault();
      this.$store.commit("set_search", this.search_value);
      if (this.search_value){
        this.$router
          .push({ path: "/", query: { search_value: this.search_value } })
          .catch((err) => {
            if (
              err.name !== "NavigationDuplicated" &&
              !err.message.includes(
                "Avoided redundant navigation to current location"
              )
            ) {
              console.error(err);
            }
          });
      }else{
        this.$router
          .push({ path: "/"})
          .catch((err) => {
            if (
              err.name !== "NavigationDuplicated" &&
              !err.message.includes(
                "Avoided redundant navigation to current location"
              )
            ) {
              console.error(err);
            }
          });
      }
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
  background: #f8fafc;
  border: 1px solid var(--sf-border);
  border-radius: var(--sf-radius);
  transition: border-color 0.16s ease, box-shadow 0.16s ease, background 0.16s ease;
}
.search:focus-within {
  background: #fff;
  border-color: var(--sf-brand);
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.search input {
  width: 100%;
  height: 34px;
  border: none;
  background: transparent;
  padding: 0 34px 0 12px;
  font-family: inherit;
  font-size: 13px;
  color: var(--sf-text);
  outline: none;
  box-sizing: border-box;
}
.search input::placeholder {
  color: var(--sf-text-muted);
}
.search span {
  position: absolute;
  right: 10px;
  display: flex;
  align-items: center;
  color: var(--sf-text-muted);
  cursor: pointer;
  font-size: 12px;
}
.search span:hover {
  color: var(--sf-brand);
}
</style>
