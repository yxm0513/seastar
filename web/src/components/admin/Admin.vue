<template>
  <div>
    <el-header height="150px">
      <el-row>
        <el-col :span="2">
          <span v-on:click="Clicked">
            <i
              :class="isCollapse ? 'el-icon-s-unfold' : 'el-icon-s-fold'"
              style="color: #092423; font-size: 25px; margin-top: 10px"
            ></i>
          </span>
        </el-col>
        <el-col :span="2" :offset="20">
          <User style="float: right" />
        </el-col>
      </el-row>
      <el-row>
        <Nav />
      </el-row>
    </el-header>
    <div style="width: 90%; margin-left: 5%">
      <slot />
    </div>
  </div>
</template>

<script>
import i18n from '../../lang/index'

import Nav from "./Nav.vue";
import User from "../auth/User.vue";

export default {
  name: "Admin",
  data() {
    return {
      isCollapse: false,
    };
  },
  methods: {
    Clicked: function () {
      this.isCollapse = !this.isCollapse;
      this.$root.$emit("CollapseSide", this.isCollapse);
    },
  },
  components: {
    Nav,
    User,
  },
};
</script>
