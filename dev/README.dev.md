### Setup
   Web: 
      Node 12.9.0,  
      npm ci #install packages
      npm run dev
   Dev:
      npm install pm2 -g
### Plan
 * Celery : how to replace screen with celery, screen run job backend
 * init setup (after docker up)
   * config start port: default 9000, will devide by 100
 * CRUD
   * upload file
   * remove file
 * 影藏开发信息

### Backend

#### ff_server config 文件，规则

    app_ff_port.conf

#### start as service

    pm2 start app.py --name test_app --interpreter python3

#### cronjob

    0 0 * * * scan.py

### 前端

    Vue

### API docs

    编辑views.py内文档注释
    apidoc -i app -o web/docs -t /Users/yangxinming/apidoc-template
    open web/docs/index.html
    apidoc-markdown -p web/docs -o web/src/components/api.md