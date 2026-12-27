<template>
  <div class="md-container">
    <div class="page-head">
      <div>
        <h3 class="page-title">{{ name }}</h3>
        <div class="muted"><router-link to="/docs" class="back-link">← All documents</router-link></div>
      </div>
      <div v-if="isAdmin && loaded && !loadError" class="head-actions">
        <el-button size="small" @click="changeMode">{{ action }}</el-button>
        <el-button
          v-if="mode === 'editable'"
          type="primary"
          size="small"
          :loading="saving"
          @click="save()"
        >Save</el-button>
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
      title="Read-only: admin permission is required to edit documents."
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

export default {
  name: "MarkdownPage",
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
      return this.mode === "editable" ? "Preview" : "Edit";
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
        this.loadError = "No document name was provided.";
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
            this.loadError = "Document not found.";
          } else {
            this.loadError = errorMessage(error, "Could not load the document.");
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
            throw new Error(body.msg || "Save failed.");
          }
          this.loaded = true;
          this.loadError = "";
          this.$Message.success(res.data && res.data.msg ? res.data.msg : "Saved.");
        })
        .catch((error) => {
          this.$Message.error(errorMessage(error, "Save failed."));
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
  color: #909399;
  font-size: 12px;
}
.back-link {
  color: #909399;
  text-decoration: none;
}
.back-link:hover {
  color: #409eff;
}
.mb {
  margin-bottom: 10px;
}
.editor-wrap {
  min-height: 200px;
}
</style>
