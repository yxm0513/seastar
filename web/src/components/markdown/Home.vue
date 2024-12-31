<template>
  <Markdown>
    <div style="width: 90%; margin-left: 5%; margin-top: 10px">
      <div>
        <el-row :gutter="20">
          <el-col :span="6" :offset="18">
            <el-form class="new_form" :rules="rules" ref="form" :model="model">
              <el-form-item prop="name">
                <input placeholder="" v-model="model.name" />
                <el-button type="primary" @click="addMarkdown('form')"
                  >{{$t('新增')}}</el-button
                >
              </el-form-item>
            </el-form>
          </el-col>
        </el-row>
      </div>
      <el-row :gutter="20">
        <div v-for="item in pageOfItems">
          <h4>
            <i class="fas fa-paragraph"></i>
            <a :href="'/md/' + item.name">{{ item.name }} </a>
          </h4>
          <p>{{ keep300chars(item.content) }}</p>
          <el-col :span="7" :offset="17">
            <span style="font-size: 0.7em;color:#D0D3D">
              Created by: {{ item.created_user }} / Date:
              {{ item.created_date }}
              <hr />
            </span>
          </el-col>
        </div>
      </el-row>
      <div
        style="
          display: flex;
          align-items: center;
          justify-content: center;
          margin: 20px 0 30px 0;
        "
      >
        <jw-pagination
          :items="markdowns"
          :pageSize="15"
          @changePage="onChangePage"
          :labels="customLabels"
        ></jw-pagination>
      </div>
    </div>
  </Markdown>
</template>

<script>
import i18n from '../../lang/index'

const customLabels = {
  first: "<<",
  last: ">>",
  previous: "<",
  next: ">",
};
import Markdown from "./Markdown.vue";
export default {
  components: {
    Markdown,
  },
  data() {
    return {
      pageOfItems: [],
      markdowns: [],
      customLabels,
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
  computed: {},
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
    onChangePage(pageOfItems) {
      this.pageOfItems = pageOfItems;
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
  },
  created() {
    this.getMarkdowns();
  },
};
</script>

<style scoped>
.new_form {
  max-width: 290px;
  display: flex;
}

.new_form > div {
  flex: 1;
}

input {
  width: 180px;
  height: 15px;
  border-radius: 0;
  border: 1px solid #ddd;
  padding: 4px;
  margin: 4px 0;
}

button {
  border-radius: 0;
  border: 1px solid #ddd;
  padding: 5px 5px;
  margin: 4px 0;
  line-height: 1;
  cursor: pointer;
  font-family: inherit;
  font-size: 8px;
  font-weight: normal;
  text-align: center;
  letter-spacing: 0.5px;
}
</style>
