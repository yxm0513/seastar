<template>
  <div>
    <span type="info" @click="logout">{{$t('退出')}}</span>
  </div>
</template>

<script>
import i18n from '../../lang/index'

export default {
  methods: {
    logout() {
      this.$store.commit("del_token");
      this.$Message.success(i18n.t('登出成功'));
      this.$router.push("/login");
    },
  },
};
</script>

<style scoped></style>
