<template>
  <el-row>
    <el-col :span="18">
      <div class="grid-content bg-purple-dark">
        <h2>Markdown 文档</h2>
      </div>
    </el-col>
    <el-col :span="6">
      <div class="float-right actions">
        <div style="margin-top: 30px; font-weight: bold">
          <a href="/mds"> 文 档 </a> | <a href="/md/about"> 关 于 </a>
        </div>
      </div>
    </el-col>
  </el-row>
</template>

<script>
export default {
  components: {},
  data() {
    return {
      users: [],
    };
  },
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
