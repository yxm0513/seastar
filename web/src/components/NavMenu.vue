<template>
  <el-row class="nav-row" type="flex">
    <el-col :span="16" :xs="24" class="brand-col">
      <h2>
        <router-link to="/vms" class="title">Streamify RTSP</router-link>
      </h2>
    </el-col>
    <el-col :span="8" :xs="24" class="right-col">
      <div class="actions">
        <div class="user-tools">
          <div class="search-wrap"><Search /></div>
          <div class="user-wrap"><User /></div>
        </div>
        <nav class="menu" :aria-label="$t('nav.primary')">
          <router-link to="/vms" class="menu-item" exact>{{ $t('nav.home') }}</router-link>
          <router-link to="/vms/ffservers" class="menu-item">{{ $t('nav.engines') }}</router-link>
          <router-link to="/vms/scan" class="menu-item">{{ $t('nav.scan') }}</router-link>
          <router-link to="/vms/tags" class="menu-item">{{ $t('nav.tags') }}</router-link>
          <router-link v-if="isAdmin" to="/vms/upload" class="menu-item">{{ $t('nav.upload') }}</router-link>
          <router-link v-if="isAdmin" to="/vms/setting" class="menu-item">{{ $t('nav.settings') }}</router-link>
          <router-link v-if="isAdmin" to="/vms/audit" class="menu-item">{{ $t('nav.audit') }}</router-link>
          <router-link v-if="isAdmin" to="/admin/user" class="menu-item">{{ $t('nav.users') }}</router-link>
          <router-link to="/vms/about" class="menu-item">{{ $t('nav.about') }}</router-link>
        </nav>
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
.nav-row {
  align-items: flex-start;
}
.brand-col h2 {
  margin: 12px 0 8px;
  color: white;
  font-family: "Helvetica Neue", Helvetica, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "微软雅黑", Arial, sans-serif;
}
.right-col .actions {
  margin-right: 20px;
  padding-top: 8px;
  font-size: 0.9em;
  margin-bottom: 4px;
}
.user-tools {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 10px;
}
.search-wrap {
  flex: 1 1 auto;
  min-width: 0;
  max-width: 240px;
  display: flex;
  justify-content: flex-end;
}
.user-wrap {
  flex: 0 0 auto;
}
.menu {
  margin-top: 6px;
  font-weight: bold;
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 0 2px;
}
.menu-item {
  color: white;
  padding: 2px 8px;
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
@media (max-width: 900px) {
  .nav-row {
    flex-wrap: wrap;
  }
  .brand-col,
  .right-col {
    float: none !important;
    flex: 0 0 100% !important;
    width: 100% !important;
    max-width: 100% !important;
  }
  .right-col .actions {
    margin-right: 0;
    padding-top: 0;
    width: 100%;
  }
  .user-tools {
    width: 100%;
  }
  .user-tools {
    justify-content: space-between;
  }
  .search-wrap {
    max-width: 300px;
    width: 68%;
  }
  .menu {
    justify-content: flex-start;
    flex-wrap: nowrap;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    padding-bottom: 4px;
    gap: 0;
  }
  .menu-item {
    padding: 4px 10px;
  }
  .brand-col h2 {
    margin: 10px 0 4px;
    font-size: 20px;
  }
}
</style>
