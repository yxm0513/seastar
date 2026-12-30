<template>
  <div class="md-container">
    <div class="page-head">
      <div>
        <h3 class="page-title">{{ name }}</h3>
        <div class="muted"><router-link to="/docs" class="back-link">← {{ $t('docs.allDocuments') }}</router-link></div>
      </div>
      <div v-if="isAdmin && loaded && !loadError" class="head-actions">
        <el-button size="small" @click="changeMode">{{ action }}</el-button>
        <el-button
          v-if="mode === 'editable'"
          type="primary"
          size="small"
          :loading="saving"
          @click="save()"
        >{{ $t('docs.save') }}</el-button>
      </div>
    </div>
    <el-alert
      v-if="loadError"
      type="error"
      :title="loadError"
      :closable="false"
      show-icon
      class="mb"
    />
    <el-alert
      v-if="!isAdmin && loaded"
      type="info"
      :title="$t('docs.readOnly')"
      :closable="false"
      show-icon
      class="mb"
    />
    <div v-loading="loading" class="editor-wrap">
      <v-md-editor
        v-model="text"
        height="70vh"
        :mode="mode"
        @save="onEditorSave"
      ></v-md-editor>
    </div>
  </div>
</template>

<script>
import { apiError, errorMessage } from "../../utils/api";
import VMdEditor from "../../utils/mdeditor";

export default {
  name: "MarkdownPage",
  components: { VMdEditor },
  data() {
    return {
      text: "",
      loading: true,
      loaded: false,
      saving: false,
      loadError: "",
      mode: "preview",
    };
  },
  computed: {
    isAdmin() {
      return this.$store.getters.isAdmin;
    },
    name() {
      return (this.$route.params && this.$route.params.name) || "";
    },
    action() {
      return this.mode === "editable" ? this.$t("docs.preview") : this.$t("docs.edit");
    },
  },
  watch: {
    name() {
      this.loadDocument();
    },
  },
  created() {
    this.loadDocument();
  },
  methods: {
    loadDocument() {
      const name = this.name;
      this.text = "";
      this.loaded = false;
      this.loadError = "";
      this.mode = "preview";
      if (!name) {
        this.loading = false;
        this.loadError = this.$t('docs.noName');
        return;
      }
      this.loading = true;
      this.$axios
        .get("md/" + encodeURIComponent(name))
        .then((res) => {
          const body = res.data || {};
          const d = body.data !== undefined ? body.data : body;
          this.text = (d && d.content) || "";
          this.loaded = true;
          if (this.isAdmin && !this.text) this.mode = "editable";
        })
        .catch((error) => {
          const e = apiError(error);
          // A missing document is an expected state for admins creating a new one.
          if (e.status === 404 && this.isAdmin) {
            this.text = "";
            this.loaded = true;
            this.mode = "editable";
          } else if (e.status === 404) {
            this.loadError = this.$t('docs.notFound');
          } else {
            this.loadError = errorMessage(error, this.$t('docs.loadError'));
          }
        })
        .then(() => {
          this.loading = false;
        });
    },
    changeMode() {
      this.mode = this.mode === "editable" ? "preview" : "editable";
    },
    onEditorSave(markdown) {
      this.save(markdown);
    },
    save(markdown) {
      if (!this.isAdmin || this.saving) return;
      if (typeof markdown === "string") this.text = markdown;
      const name = this.name;
      if (!name) return;
      this.saving = true;
      this.$axios
        .post("md/" + encodeURIComponent(name), { name: name, content: this.text })
        .then((res) => {
          const body = res.data || {};
          if (body.status === "fail") {
            throw new Error(body.msg || this.$t('docs.saveError'));
          }
          this.loaded = true;
          this.loadError = "";
          this.$Message.success(this.$t('docs.saved'));
        })
        .catch((error) => {
          this.$Message.error(errorMessage(error, this.$t('docs.saveError')));
        })
        .then(() => {
          this.saving = false;
        });
    },
  },
};
</script>

<style scoped>
.page-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 10px;
}
.page-title {
  margin: 0 0 4px 0;
}
.muted {
  color: var(--sf-text-secondary);
  font-size: 12px;
}
.back-link {
  color: var(--sf-text-secondary);
  text-decoration: none;
}
.back-link:hover {
  color: var(--sf-lime);
}
.mb {
  margin-bottom: 10px;
}
.editor-wrap {
  min-height: 200px;
}
</style>
