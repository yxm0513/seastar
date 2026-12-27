<template>
  <Markdown>
    <div class="md-container">
      <div>
        <el-button type="info" circle class="add"><i class="fas fa-plus"></i></el-button>
        <el-dialog :title="添加"
        :close-on-click-modal="false"
        v-model="addVisible">
            <el-form class="new_form" :rules="rules" ref="form" :model="model">
              <el-form-item prop="name">
                <el-input
                  v-model="changepwd.password"
                  placeholder=""
                  autocomplete="off"
                  size="mini"
                  ></el-input>
              </el-form-item>
            </el-form>
          <template #footer><div class="dialog-footer">
          <el-button @click="editVisible = false" size="mini">{{$t('取 消')}}</el-button>
          <el-button
            type="primary"
            @click="changePasswordSubmit"
            size="mini"
            >{{$t('确 定')}}</el-button
          >
        </div></template>
        </el-dialog>
      </div>
      <el-row :gutter="20">
        <div v-for="item in pageOfItems">
          <h4>
            <a :href="'/docs/' + item.name">{{ item.name }} </a>
          </h4>
          <p>{{ keep300chars(item.content) }}</p>
          <el-col :span="7" :offset="17" style="font-size: 0.7em; color:#D0D3D">
            <div>
              Created by: {{ item.created_user }}
            </div>
            <div>Date: {{ item.created_date }}</div>
          </el-col>
        </div>
      </el-row>
      <div class="pagination-container">
        <el-pagination
        layout="prev, pager, next"
        @current-change="handleCurrentChange"
        :page-size="pageSize"
        :total="total"
        >
        </el-pagination>
      </div>
    </div>
  </Markdown>
</template>

<script>
import i18n from '../../lang/index'
import Markdown from "./Markdown.vue";
export default {
  components: {
    Markdown,
  },
  data() {
    return {
      pageOfItems: [],
      pageSize: 20,
      page: 1,
      total: 0,
      markdowns: [],
      loading: true,
      model: {
        name: "",
      },
      rules: {
        name: [
          {
            required: true,
            message: i18n.t('需要markdown名称'),
            trigger: "blur",
          },
          {
            min: 2,
            message: i18n.t('名称需要大于 2 字符'),
            trigger: "blur",
          },
        ],
      },
    };
  },
  methods: {
    keep300chars: function (content) {
      const l = 300;
      if (content.length > l) {
        return content.slice(0, l) + " ...";
      } else {
        return content;
      }
    },
    getMarkdowns() {
      this.$axios
        .get("mds")
        .then((res) => {
          this.markdowns = res.data.data;
          this.loading = false;
        })
        .catch((error) => {
          console.error(error);
        });
    },
    addMarkdown(name) {
      this.$refs[name].validate((valid) => {
        if (valid) {
          this.$router.push("/md/" + this.model.name);
        } else {
          this.$Message.error(i18n.t('校验失败'));
        }
      });
    },
    handleCurrentChange(val) {
        this.page = val;
        let start = (this.page - 1) * this.pageSize;
        let end = this.page * this.pageSize;
        this.pageOfItems = this.markdowns.slice(start, end)
     }
  },
  created() {
    this.getMarkdowns();
    this.handleCurrentChange(1)
  },
};
</script>

<style scoped>
.pagination-container {
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 20px 0 30px 0;
}
</style>
