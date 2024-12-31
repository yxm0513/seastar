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
              logError(err);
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
              logError(err);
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
  max-width: 230px;
  display: flex;
  justify-content: space-between;
  position: relative;
}

.search input {
  width: 100%;
  height: 15px;
  border-radius: 50px;
  border: none;
  padding: 5px 10px;
  margin: 4px 0;
}

.search input:focus {
  border-color: #9d9d9d;
  outline: none;
  box-shadow: 0 0 5px #4a90e2;
  background-color: #b0b0b0;
  color: white;
}

.search span {
  position: absolute;
  right: 10px;
  margin-top: 5px;
  padding: 5px 0px;
  line-height: 1;
  cursor: pointer;
  font-family: inherit;
  font-weight: normal;
  text-align: center;
  letter-spacing: 0.5px;
  font-size: 0.8rem;
}
</style>
