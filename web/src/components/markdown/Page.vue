<template>
  <Markdown>
    <div>
      <el-button
        type="primary"
        @click="changeMode"
        style="float: right; margin-right: 20px"
        >{{ this.action }}</el-button
      >
    </div>
    <v-md-editor
      v-model="text"
      height="100vh"
      :mode="mode"
      @save="save"
    ></v-md-editor>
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
      text: "",
      loading: false,
      mode: "preview",
      action: i18n.t('编辑'),
    };
  },
  methods: {
    getMarkdown() {
      const name = window.location.pathname.split("/").pop();
      if (name) {
        this.$axios
          .get("md/" + name)
          .then((res) => {
            this.text = res.data.data.content;
            this.loading = false;
          })
          .catch((error) => {
            console.error(error);
          });
      }
    },
    save(text, html) {
      const name = window.location.pathname.split("/").pop();
      if (name) {
        let data = { name: name, content: text };
        this.$axios
          .post("/md/" + name, data)
          .then((res) => {
            this.text = res.data.data;
            this.loading = false;
            this.$Message.success(res.data.msg);
            this.getMarkdown();
          })
          .catch((error) => {
            console.error(error);
            this.$Message.error(i18n.t('保存失败'));
          });
      }
    },
    changeMode() {
      if (this.mode === "editable") {
        this.mode = "preview";
        this.action = i18n.t('编辑');
      } else {
        this.mode = "editable";
        this.action = i18n.t('预览');
      }
    },
  },
  created() {
    this.getMarkdown();
  },
};
</script>

评价标准 -> 测试 评估 ->

<style scoped>
.active > .page-link {
  background-color: #eee;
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
