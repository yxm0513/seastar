<template>
  <el-row>
    <el-col :span="16">
      <div class="grid-content bg-purple-dark">
        <h2>{{$t('系统管理')}}</h2>
      </div>
    </el-col>
    <el-col :span="6">
      <div class="float-right actions"></div>
    </el-col>
  </el-row>
</template>

<script>
import i18n from '../../lang/index'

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
