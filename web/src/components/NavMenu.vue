<template>
  <el-row>
    <el-col :span="15">
      <div class="grid-content bg-purple-dark">
        <h2><a href="/vms" class="title" >Streamify RTSP</a></h2>
      </div>
    </el-col>
    <el-col :span="9">
      <div class="actions">
        <el-row>
          <el-col :span="16"><Search /></el-col>
          <el-col :span="8"><User /></el-col>
        </el-row>

        <div class="menu">
          <a href="/vms" class="menu-item">{{$t('首 页')}}</a>
          <a href="/vms/scan" class="menu-item">{{$t('扫 描')}}</a>
          <a href="/vms/tags" class="menu-item"> Tags </a>
          <a href="/vms/api" class="menu-item"> API </a>
          <a href="/mds" class="menu-item"> {{$t('文 档')}} </a>
          <a href="/vms/setting" class="menu-item">{{$t('设 置')}}</a>
          <a href="/vms/about" class="menu-item">{{$t('关 于')}}</a>
        </div>
      </div>
    </el-col>
  </el-row>
</template>

<script>
import i18n from '../lang/index'

import Search from "./app/Search.vue";
import User from "./auth/User.vue";

export default {
  data() {
  },
  methods: {
  },
  components: {
    Search,
    User
  }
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
  display:flex;
  justify-content: space-between;

}

.menu-item {
  color: white;
  padding: 3px 10px;
  border-bottom: 2px solid transparent;
  position: relative;
}

.menu-item::after {
  content: '';
  position: absolute;
  left: 50%;
  bottom: 0;
  width: 0;
  height: 1px;
  background-color: #bce8f1;
  transition: width 0.3s ease, left 0.3s ease;
}

.menu-item:hover {
  color: #bce8f1;
}

.menu-item:hover::after {
  width: 100%;
  left: 0;
}

.menu a {
  text-decoration: none;
}

.title {
  text-decoration: none;
  color: white;
}

.title:hover {
  padding: 2px;
}

</style>
