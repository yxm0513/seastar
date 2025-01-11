<template>
  <div class="md-container">
    <h3>Setting</h3>

  </div>
</template>

<script>
import i18n from '../../lang/index'

export default {
  name: "Setting",
  data(){
    return {
      config : {},
      loading: false
    }
  },
  components: {
  },
  methods: {
    getConfig() {
      this.loading = true;
      this.$axios
        .get("sysinfo")
        .then((res) => {
          this.config = res.data.data;
          this.loading = false;
        })
        .catch((error) => {
          console.log(error);
        });
    }
  },
  created() {
    this.getConfig()
  }
};
</script>

<style scoped>
</style>
