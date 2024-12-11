<template>
  <el-row>
    <el-col :span="16">
      <div class="grid-content bg-purple-dark">
        <h2>视频管理()</h2>
      </div>
    </el-col>
    <el-col :span="6">
      <div class="float-right actions">
        <Search />
        <el-col :span="2" :offset="20">
          <User style="float: right" />
        </el-col>
        <div style="margin-top: 5px; font-weight: bold;display:flex; justify-content: space-between;">
          <a href="/vms"> 首 页 </a> | <a href="/vms/scan"> 扫 描 </a> |
          <a href="/vms/tags"> Tags </a> | <a href="/vms/api"> API </a> |
          <a href="/vms/setting"> 设置 </a> | <a href="/vms/about"> 关 于 </a>
        </div>
      </div>
    </el-col>
  </el-row>
</template>

<script>
import Search from "./app/Search.vue";

export default {
  components: {
    Search,
  }
};
</script>

<style scoped>
.actions {
  margin-right: 30px;
  padding-top: 5px;
  font-size: 0.9em;
  margin-top: 15px;
  margin-bottom: 10px;
}
</style>
