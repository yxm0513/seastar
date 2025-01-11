<template>
  <div class="table-container">
      <el-dropdown class="dropdown">
        <el-button class="dropbtn" type="success" plain size="mini">操作 <i class="el-icon-caret-right el-icon--right"></i></el-button>
        <el-dropdown-menu slot="dropdown" class="dropdown-menu">
          <el-dropdown-item>
            <span @click="batchUpdate" :disabled="selected.length == 0">{{$t('批量更新')}}</span>
          </el-dropdown-item>
          <el-dropdown-item>
            <span @click="batchDelete" :disabled="selected.length == 0">{{$t('批量删除')}}</span>
          </el-dropdown-item>
        </el-dropdown-menu>
      </el-dropdown>
      <el-table
        :data="videos"
        ref="table"
        v-loading="loading"
        :row-key="getRowKeys"
        :expand-row-keys="expands"
        @expand-change="handleExpandChange"
        stripe
        @selection-change="handleSelectionChange"
      >
        <el-table-column type="selection" width="55"> </el-table-column>
        <el-table-column type="expand">
          <template slot-scope="props">
            <el-row>
              <el-col :span="12">
                <video
                  :src="get_video_url(props.row)"
                  class="video"
                  id="video"
                  controls
                  style="width: 95%; height: 95%"
                ></video>
              </el-col>
              <el-col :span="12">
            <el-descriptions
              class="margin-top"
              :column="1"
              size="mini"
              border
              style="margin-top: 8px"
            >
              <el-descriptions-item>
                <template slot="label"> Scan ID: </template>
                {{ props.row.scan_id }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label"> MD5: </template>
                {{ props.row.md5 }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label"> Added Time: </template>
                {{ props.row.date_added }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label"> FFserver Config: </template>
                {{ props.row.ff_conf }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label"> Path: </template>
                {{ props.row.path }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label"> Comments: </template>
                {{ props.row.comments }}
              </el-descriptions-item>
              <el-descriptions-item>
                <template slot="label">{{$t('同一文件的RTSP')}}</template>
                {{ md5_rtsp }}
              </el-descriptions-item>
              <el-descriptions-item>
                <el-drawer :visible.sync="drawer" :with-header="false">
                  <span
                    ><H2 style="text-align: center"> Info </H2>
                    <pre class="details">{{ detail }} </pre>
                  </span>
                </el-drawer>
                <template slot="label" >{{$t('详情：')}}</template>
                <el-link
                  type="info"
                  icon="el-icon-info"
                  @click="get_detail(props.row.id)"
                  style="font-size: 0.7rem"
                  >{{$t('查看')}}</el-link
                >
              </el-descriptions-item>
            </el-descriptions>
              </el-col>
            </el-row>
          </template>
        </el-table-column>
        <el-table-column prop="file" label="File" sortable>
          <template slot-scope="props">
            <el-popover placement="top-start" width="200" trigger="hover">
              <el-image :src="get_image(props.row)"></el-image>
              <span slot="reference">{{ props.row.file }}</span>
            </el-popover>
          </template>
        </el-table-column>
        <el-table-column prop="rtsp" label="RTSP" sortable>
          <template #default="{ row }">
            <el-link :underline="false">
              {{ row.rtsp }}
            </el-link>
            <i v-if="row.rtsp"
               style="margin-left: 4px; cursor: pointer"
               class="el-icon-document-copy"
               @click="copyText(row.rtsp)"></i>
          </template>
        </el-table-column>
        <el-table-column label="Tags" sortable>
          <template v-slot="scope">
            <div v-if="scope.row.tags && scope.row.tags.trim() !== ''">
            <el-tag
              v-for="tag in scope.row.tags.split(',')"
              :key="tag"
              style="margin: 0px 2px;"
            >
              {{ tag.trim() }}
            </el-tag>
            </div>
      </template>
        </el-table-column>
        <el-table-column label="Actions" width="100px">
          <template slot-scope="props">
            <span
              style="color: Dodgerblue; margin-right: 10px"
              class="myhover"
              @click="editVideo(props.row)"
              ><i class="el-icon-collection-tag"></i
            ></span>
            <span
              style="color: Tomato"
              class="myhover"
              @click="deleteVideo(props.row.id, props.row.file)"
              v-if="last_action != 'getDeletedVideos'"
              ><i class="el-icon-delete"></i
            ></span>
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination-container">
        <el-pagination
          background
          layout="prev, pager, next"
          @current-change="getChange"
          :page-size="pageSize"
          :total="total"
        >
        </el-pagination>
      </div>
      <el-dialog
        :title="$t('更新')"
        :close-on-click-modal="false"
        :visible.sync="editVisible"
        @close="handleCloseEdit"
      >
        <el-form :model="form" label-position="left">
          <el-form-item :label="$t('文件名')" :label-width="formLabelWidth">
            <el-input
              v-model="form.file"
              placeholder=""
              autocomplete="off"
              disabled
              size="mini"
            ></el-input>
          </el-form-item>
          <el-form-item label="Tags" :label-width="formLabelWidth">
            <div class="input-with-tags">
            <el-input
            v-model="form.tags"
            ref="saveTagInput"
            size="small"
            @keyup.enter.native="handleInputConfirm"
            @blur="handleInputConfirm"
            class="input-with-tags-input"
            >
              <template v-slot:prepend>
                <div class="tags-container" v-if="tags.length > 0">
                  <el-tag
                  v-for="tag in tags"
                  :key="tag"
                  closable
                  size="small"
                  @close="handleClose(tag)"
                  style="margin: 0 2px;"
                  >
                  {{ tag }}
                  </el-tag>
                </div>
              </template>
            </el-input>
            </div>
          </el-form-item>
          <el-form-item :label="$t('备注')" :label-width="formLabelWidth">
            <el-input
              v-model="form.comments"
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
        </el-form>
        <div slot="footer" class="dialog-footer">
          <el-button @click="editVisible = false" size="mini">{{$t('取 消')}}</el-button>
          <el-button type="primary" @click="submitVideo(form.id)" size="mini"
            >{{$t('确 定')}}</el-button
          >
        </div>
      </el-dialog>
      <el-dialog
        :title="$t('批量更新')"
        :close-on-click-modal="false"
        :visible.sync="batchUpdateVisible"
      >
        <el-form :model="form">
          <el-form-item :label="$t('文件名')" :label-width="formLabelWidth">
            <ul>
              <li
                v-for="file in form.files"
                size="mini"
                style="
                  list-style-type: none;
                  padding: 0;
                  mrgin: 0;
                  line-height: 18px;
                "
              >
                {{ file }}
              </li>
            </ul>
          </el-form-item>
          <el-form-item label="Tags" :label-width="formLabelWidth">
            <el-input
              v-model="form.tags"
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
          <el-form-item :label="$t('备注')" :label-width="formLabelWidth">
            <el-input
              v-model="form.comments"
              autocomplete="off"
              size="mini"
            ></el-input>
          </el-form-item>
        </el-form>
        <div slot="footer" class="dialog-footer">
          <el-button @click="batchUpdateVisible = false" size="mini"
            >{{$t('取 消')}}</el-button
          >
          <el-button type="primary" @click="batchUpdateSubmit" size="mini"
            >{{$t('确 定')}}</el-button
          >
        </div>
      </el-dialog>
      <el-dialog :title="$t('批量删除')" :visible.sync="batchDeleteVisible">
        <el-form :model="form">
          <el-form-item :label="$t('文件名')" :label-width="formLabelWidth">
            <ul>
              <li
                v-for="file in form.files"
                size="mini"
                style="
                  list-style-type: none;
                  padding: 0;
                  mrgin: 0;
                  line-height: 18px;
                "
              >
                {{ file }}
              </li>
            </ul>
          </el-form-item>
        </el-form>
        <div slot="footer" class="dialog-footer">
          <el-button @click="batchDeleteVisible = false" size="mini"
            >{{$t('取 消')}}</el-button
          >
          <el-button type="primary" @click="batchDeleteSubmit" size="mini"
            >{{$t('确 定')}}</el-button
          >
        </div>
      </el-dialog>
    </div>
</template>

<script>
import i18n from '../../lang/index'

export default {
  components: {
  },
  data() {
    return {
      tags: [],
      editVisible: false,
      batchUpdateVisible: false,
      batchDeleteVisible: false,
      video_info: {},
      videos: [],
      selected: [],
      form: {
        file: "",
        mp4: "",
        rtsp: "",
        tags: "",
        comments: "",
      },
      formLabelWidth: "120px",
      loading: true,
      last_action: "",
      value: [],
      expands: [],
      pageSize: 30,
      page: 1,
      total: 0,
      md5_rtsp: [],
      drawer: false,
      detail: "",
    };
  },
  created:function() {
    this.getVideos(this.page);
  },
  methods: {
    get_video_url(row) {
      return "http://" + this.$config.ip  + ":3700/video/" + row.id;
    },
    get_image(row) {
      return "http://" + this.$config.ip + ":3700/thumbnail/" + row.thumbnail;
    },
    copyText(text) {
      const input = document.createElement('input');
      input.value = text;
      document.body.appendChild(input);
      input.select();
      document.execCommand('copy');
      document.body.removeChild(input);
      this.$message.success('复制成功');
    },
    get_detail(id) {
      var that = this;
      this.$axios.get("rtsp/" + id)
        .then((res) => {
          that.detail = res.data.info.replace(/(^[ \t]*\n)/gm, "");
          that.drawer = true;
        })
        .catch((error) => {
          console.log(error);
        });
    },
    getRowKeys(row) {
        return row.id;
    },
    handleExpandChange(row) {
      const id = row.id;
      const lastId = this.expands[0];
      this.expands = id === lastId ? [] : [id];
      this.getMd5RTSP(row);
    },
    getMd5RTSP(row) {
      var that = this;
      this.$axios
        .get("md5/" + row.md5)
        .then((res) => {
          that.md5_rtsp = [];

          res.data.data.forEach(function (r) {
            that.md5_rtsp.push(r.rtsp);
          });
        })
        .catch((error) => {
          console.log(error);
        });
    },
    handleSelectionChange(val) {
      this.selected = val;
    },
    handleClose(tag) {
      this.tags.splice(this.tags.indexOf(tag), 1);
    },
    handleInputConfirm() {
      const value = this.form.tags.trim();
      if (value && this.tags.indexOf(value) === -1) {
        this.tags.push(value);
      }
      this.form.tags = '';
    },
    batchUpdate() {
      const files = this.selected.map(function (element) {
        return element.file;
      });
      this.form.files = files;
      this.batchUpdateVisible = true;
    },
    batchUpdateSubmit() {
      const ids = this.selected.map(function (element) {
        return element.id;
      });
      const data = { ids: ids, form: this.form };
      this.$axios
        .put("rtsps", data)
        .then((res) => {
          this.batchUpdateVisible = false;
          if (this.last_action == "search") {
            this.search(this.page);
          } else if (this.last_action == "getDeletedVideos") {
            this.getDeletedVideos();
          } else {
            this.getVideos(this.page);
          }
          this.$Message.success(i18n.t('批量更新成功'));
        })
        .catch((error) => {
          console.log(error);
        });
    },
    batchDelete() {
      const files = this.selected.map(function (element) {
        return element.file;
      });
      this.form.files = files;
      this.batchDeleteVisible = true;
    },
    batchDeleteSubmit() {
      const ids = this.selected.map(function (element) {
        return element.id;
      });
      const data = { ids: ids };
      this.$axios
        .post("rtsps", data)
        .then((res) => {
          this.batchDeleteVisible = false;
          if (this.last_action == "search") {
            this.search(this.page);
          } else {
            this.getVideos(this.page);
          }
          this.$Message.success(i18n.t('批量删除成功'));
        })
        .catch((error) => {
          console.log(error);
        });
    },
    getVideos(val) {
      this.page = val;
      this.last_action = "getVideos";
      this.loading = true;
      this.$axios
        .get("rtsps/" + val)
        .then((res) => {
          this.videos = res.data.data.items;
          this.total = res.data.data.total;
          this.loading = false;
        })
        .catch((error) => {
          console.log(error);
        });
    },
    getChange(val) {
      if (this.last_action === "getVideos") {
        this.getVideos(val);
      } else {
        this.search(val);
      }
    },
    getVideoInfo(id) {
      this.$axios
        .get("trsp/" + id)
        .then((res) => {
          this.video_info = res.data.data;
        })
        .catch((error) => {
          console.log(error);
        });
    },
    deleteVideo(id, name) {
      this.$confirm(
        i18n.t('此操作将删除数据库记录，并移动文件到deleted, 是否继续?'),
        i18n.t('提示'),
        {
          confirmButtonText: i18n.t('确定'),
          cancelButtonText: i18n.t('取消'),
          type: "warning",
        }
      ).then(() => {
        this.$axios
          .delete("rtsp/" + id)
          .then((res) => {
            this.$Message.success(i18n.t('删除 {0} 成功.', [name]));
            const index = this.videos.findIndex((video) => video.id === id);
            if (~index) this.videos.splice(index, 1);
          })
          .catch((error) => {
            console.log(error);
          });
      });
    },
    editVideo(obj) {
      console.log(obj);
      this.editVisible = true;
      this.form = obj;
      if(this.form.tags.includes(',')){
        this.tags = this.form.tags.split(',');
      } else{
        if(this.form.tags.trim() && !this.tags.includes(this.form.tags.trim())){
          this.tags.push(this.form.tags.trim());
        }else{
          this.tags = [];
        }
      }
      console.log(this.tags)
      this.form.tags = '';
    },
    handleCloseEdit(){
      this.editVisible = false;
      this.form.tags = this.tags.join(',')
    },
    submitVideo(id) {
      this.editVisible = false;
      this.form.tags = this.tags.join(',');
      this.$axios
        .put("rtsp/" + id, this.form)
        .then((res) => {
          this.$Message.success(i18n.t('更新 {0} 成功.', [name]));
        })
        .catch((error) => {
          console.log(error);
        });
    },
    search(val) {
      this.last_action = "search";
      this.loading = true;
      this.page = val;
      this.$axios
        .get("search?q=" + this.$store.state.search_value + "&page=" + val)
        .then((res) => {
          this.videos = res.data.data.items;
          this.total = res.data.data.total;
          this.loading = false;
        })
        .catch((error) => {
          console.log(error);
        });
    },
    handleSelect(event, element) {
      if (element === i18n.t('全部')) {
        this.getVideos();
      }
      if (element === i18n.t('已删除')) {
        this.getDeletedVideos();
      }
    },
  },
  watch: {
    // 如果是搜索，search.vue 点击之后会往router里push 也就是跳转
    $route(to, from) {
      if (to.query.search_value) {
        this.search(1);
      }else{
        this.$router.go(0)
      }
    }
  }
};
</script>

<style>
.table-container {
  position: relative;
  width: 100%;
  overflow-x: auto;
}

.dropdown {
  float: right;
  margin: 3px 20px;
}

.dropbtn {
  border-radius: 5px;
  margin-right: 15px;
}
.pagination-container {
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 20px 0 30px 0;
}
.details {
  padding: 5px;
  text-wrap: normal;
}

.input-with-tags {
  width: 100%;
  display: flex;
  flex-wrap: wrap;
  flex-direction: column;
}

.el-input__inner {
  min-width: 200px;
}

.el-tag {
  line-height: unset;
  height: unset;
}

.el-input-group__prepend {
  max-width: 100%;
  background-color: #fff;
  padding: 0px;
  border-right: none;
}

</style>
