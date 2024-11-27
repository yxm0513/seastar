<template>
  <form class="search_form" style="display:flex; justify-content: space-center; ">
    <input placeholder="" v-model="search_value" @keydown.enter.prevent="submitSearch" />
    <el-button type="danger" @click="submitSearch">搜索</el-button>
  </form>
</template>

<script>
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
.search_form {
  max-width: 290px;
  display: flex;
}

.search_form > div {
  flex: 1;
}

.search_form > input {
  width: 100%;
  height: 15px;
  border-radius: 0;
  border: 1px solid #ddd;
  padding: 4px;
  margin: 4px 0;
}

.search_form > button {
  border-radius: 0;
  border: 1px solid #ddd;
  padding: 5px 5px;
  margin: 4px 0;
  line-height: 1;
  cursor: pointer;
  font-family: inherit;
  font-size: 8px;
  font-weight: normal;
  text-align: center;
  letter-spacing: 0.5px;
}

.search_form pre {
  position: fixed;
  top: 0;
  left: 0;
  height: 100%;
  overflow: auto;
}
</style>
