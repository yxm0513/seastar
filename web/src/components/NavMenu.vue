<template>
  <el-row>
    <el-col :span="16">
      <div class="grid-content bg-purple-dark">
        <h2><router-link to="/vms" class="title">Streamify RTSP</router-link></h2>
      </div>
    </el-col>
    <el-col :span="8">
      <div class="actions">
        <el-row>
          <el-col :span="16"><Search /></el-col>
          <el-col :span="8"><User /></el-col>
        </el-row>
        <div class="menu">
          <router-link to="/vms" class="menu-item" exact>{{$t('首 页')}}</router-link>
          <router-link to="/vms/ffservers" class="menu-item">FFservers</router-link>
          <router-link to="/vms/scan" class="menu-item">{{$t('扫 描')}}</router-link>
          <router-link to="/vms/tags" class="menu-item">{{$t('标签')}}</router-link>
          <router-link v-if="isAdmin" to="/vms/setting" class="menu-item">{{$t('设 置')}}</router-link>
          <router-link v-if="isAdmin" to="/admin/user" class="menu-item">Users</router-link>
          <router-link to="/vms/about" class="menu-item">{{$t('关 于')}}</router-link>
        </div>
      </div>
    </el-col>
  </el-row>
</template>

<script>
import Search from "./app/Search.vue";
import User from "./auth/User.vue";

export default {
  components: {
    Search,
    User,
  },
  computed: {
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
  },
};
</script>

<style scoped>
h2 {
  color: white;
  font-family: "Helvetica Neue", Helvetica, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "微软雅黑", Arial, sans-serif;
}
.actions {
  margin-right: 30px;
  padding-top: 5px;
  font-size: 0.9em;
  margin-top: 15px;
  margin-bottom: 10px;
}
.menu {
  margin-top: 15px;
  font-weight: bold;
  display: flex;
  justify-content: space-between;
  flex-wrap: wrap;
}
.menu-item {
  color: white;
  padding: 0px 8px;
  font-weight: bold;
  border-bottom: 2px solid transparent;
  position: relative;
  height: 100%;
  text-decoration: none;
  font-size: 13px;
  white-space: nowrap;
}
.menu-item::after {
  content: '';
  position: absolute;
  left: 50%;
  bottom: 0;
  width: 0;
  height: 1px;
  background-color: #66512c;
  transition: width 0.3s ease, left 0.3s ease;
}
.menu-item:hover {
  color: #66512c;
  font-weight: 900;
}
.menu-item:hover::after {
  width: 100%;
  left: 0;
}
.menu-item.router-link-active {
  border-bottom-color: #66512c;
  color: #fff3cd;
}
.title {
  text-decoration: none;
  color: white;
}
.title:hover {
  padding: 2px;
}
</style>
