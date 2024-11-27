<template>
  <div>
    <span type="info" @click="logout">退出</span>
  </div>
</template>

<script>
export default {
  methods: {
    logout() {
      this.$store.commit("del_token");
      this.$Message.success("登出成功");
      this.$router.push("/login");
    },
  },
};
</script>

<style scoped></style>
