<template>
  <div>
    <el-dropdown
      class="avatar-container"
      trigger="click"
    >
      <span class="sf-avatar">{{ (user || 'A').charAt(0).toUpperCase() }}</span>
      <template #dropdown><el-dropdown-menu class="dropdown-menu">
        <div class="username">{{$t('用户：{0}', [user])}}</div>
        <el-dropdown-item divided> Profile</el-dropdown-item>
        <el-dropdown-item>
          <div @click="logout">{{$t('登出')}}</div>
        </el-dropdown-item>
      </el-dropdown-menu></template>
    </el-dropdown>
  </div>
</template>

<script>
import i18n from '../../lang/index'

export default {
  data() {
    return {
      user: this.$store.state.user,
      circleUrl:
        "https://cube.elemecdn.com/3/7c/3ea6beec64369c2642b92c6726f1epng.png",
      squareUrl:
        "https://cube.elemecdn.com/9/c2/f0ee8a3c7c9638a54940382568c9dpng.png",
    };
  },
  methods: {
    logout() {
      console.log("logout");
      this.$store.commit("del_token");
      this.$Message.success(i18n.t('登出成功'));
      this.$router.push("/login");
    },
  },
};
</script>

<style scoped>
.avatar-container {
  cursor: pointer;
  display: flex;
  align-items: center;
}
.sf-avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #2563eb, #0d9488);
  color: #fff;
  font-weight: 700;
  font-size: 13px;
  box-shadow: 0 2px 6px rgba(37, 99, 235, 0.28);
}
.dropdown-menu {
  min-width: 150px;
}
.dropdown-menu * {
  font-size: small;
}
.dropdown-menu .username {
  padding: 0 20px;
  font-weight: 600;
  color: var(--sf-text-secondary);
}
</style>
