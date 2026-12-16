<template>
  <div>
    <el-dropdown class="avatar-container" trigger="click">
      <el-avatar shape="circle" :size="30" :src="circleUrl"></el-avatar>
      <el-dropdown-menu slot="dropdown" class="dropdown-menu">
        <div class="username">
          {{$t('用户：{0}', [displayName])}}
          <el-tag v-if="isAdmin" size="mini" type="success" effect="plain" class="role-tag">Admin</el-tag>
        </div>
        <el-dropdown-item divided>
          <div @click="logout">{{$t('登出')}}</div>
        </el-dropdown-item>
      </el-dropdown-menu>
    </el-dropdown>
  </div>
</template>

<script>
import i18n from '../../lang/index'

export default {
  data() {
    return {
      circleUrl:
        "https://cube.elemecdn.com/3/7c/3ea6beec64369c2642b92c6726f1epng.png",
    };
  },
  computed: {
    user() {
      return this.$store.state.user || null;
    },
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
    displayName() {
      return this.user && this.user.name ? this.user.name : "—";
    },
  },
  methods: {
    logout() {
      // The token is stateless; best-effort call then always clear locally.
      this.$axios.post("logout", {}).catch(() => {});
      this.$store.commit("del_token");
      this.$Message.success(i18n.t('登出成功'));
      this.$router.replace("/login").catch(() => {});
    },
  },
};
</script>

<style scoped>
.avatar-container {
  cursor: pointer;
}
.dropdown-menu * {
  font-size: small;
}
.username {
  padding: 0 20px;
  font-weight: bold;
  white-space: nowrap;
}
.role-tag {
  margin-left: 6px;
}
</style>
