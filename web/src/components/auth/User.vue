<template>
  <div class="right-menu">
    <el-dropdown
      class="avatar-container right-menu-item hover-effect"
      trigger="click"
    >
      <el-avatar shape="square" :size="30" :src="squareUrl"></el-avatar>
      <div style="font-size: 0.8em; text-align: center">
        {{ user }}
      </div>

      <el-dropdown-menu slot="dropdown">
        <router-link to="/profile/index">
          <el-dropdown-item>Profile</el-dropdown-item>
        </router-link>
        <el-dropdown-item divided>
          <span style="display: block" @click="logout">登出</span>
        </el-dropdown-item>
      </el-dropdown-menu>
    </el-dropdown>
  </div>
</template>

<script>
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
      this.$store.commit("del_token");
      this.$Message.success("登出成功");
      this.$router.push("/login");
    },
  },
};
</script>

<style lang="scss" scoped>
.right-menu {
  margin-top: 10px;
  &:focus {
    outline: none;
  }
  .right-menu-item {
    display: inline-block;
    padding: 0 8px;

    height: 90%;
    font-size: 16px;
    color: #5a5e66;
    vertical-align: text-bottom;

    &.hover-effect {
      cursor: pointer;
      transition: background 0.3s;

      &:hover {
        background: rgba(0, 0, 0, 0.025);
      }
    }
  }
}
</style>
