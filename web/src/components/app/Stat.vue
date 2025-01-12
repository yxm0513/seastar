<template>
  <div class="stat-container">
    <el-row :gutter="12">
      <el-col :span="4">
        <el-card shadow="always" class="stat-item" @click.native="emitChangeComponent(0)">
          <i class="el-icon-files stat-icon"></i>
          <span class="stat-value">{{$t('文件')}}: <span class="stat-value-num">{{stats.rtsp}}</span></span>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="always" class="stat-item" @click.native="emitChangeComponent(1)">
          <i class="el-icon-s-flag stat-icon"></i>
          <span class="stat-value">FFserver: <span class="stat-value-num">{{stats.ffserver_live}}/{{stats.ffserver_all}}</span></span>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="always" class="stat-item" @click.native="emitChangeComponent(2)">
          <i class="el-icon-collection-tag stat-icon"></i>
          <span class="stat-value">{{$t('标签')}}: <span class="stat-value-num">{{stats.tags}}</span></span>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="always" class="stat-item">
          <i class="el-icon-cpu stat-icon"></i>
          <span class="stat-value"> CPU: <span class="stat-value-num">{{stats.cpu_usage}}</span></span>
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="always" class="stat-item">
          <i class="el-icon-c-scale-to-original stat-icon"></i>
          <span class="stat-value">Mem: <span class="stat-value-num">{{stats.mem_usage}}</span></span>
          <!--<span style="font-size: 0.8rem;">({{stats.mem_used}}/{{stats.mem_total}})</span>-->
        </el-card>
      </el-col>
      <el-col :span="4">
        <el-card shadow="always" class="stat-item">
          <i class="el-icon-coin stat-icon"></i>
          <span class="stat-value">Disk: <span class="stat-value-num">{{stats.disk_usage}}</span></span>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script>
import i18n from '../../lang/index';
import {EventBus} from "components/app/event-bus";

export default {
  components: {},
  data() {
    return {
      loading: false,
      stats: {},
    }
  },
  mounted() {
    this.startGetStat();
  },
  // beforeDestroy() {
  //   this.stopGetStat();
  // },
  methods: {
    emitChangeComponent(index) {
      EventBus.$emit('change-component', index);
    },
    startGetStat() {
      // this.intervalId = setInterval(() => {
      //   this.getStat();
      // }, 5000);
      this.getStat();
    },
    stopGetStat() {
      if (this.intervalId) {
        clearInterval(this.intervalId);
        this.intervalId = null;
      }
    },
    getStat() {
      this.loading = true;
      this.$axios
        .get("stats")
        .then((res) => {
          this.stats = res.data.data;
          this.loading = false;
        })
        .catch((error) => {
          console.log(error);
        });
    },
  }
}

</script>

<style scoped>
.el-col-5{
	width: 20%;
}

.stat-container {
  padding-bottom: 20px;
}

.stat-item {
  border-radius: 10px;
  display: flex;
  justify-content: center;
  align-items: center;
}

.stat-item:hover {
  background-color: #7ec699;
  border: #3c763d 1px solid;
  color: white;
}

.stat-value {
  font-family: "Tsukimi Rounded", serif;
  font-style: normal;
}

.stat-value-num {
  font-weight: 900;
}

.stat-icon {
  color: #67b168;
  font-weight: 900;
  font-size: large;
}

</style>