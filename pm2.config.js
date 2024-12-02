let master = true;

config = {
  apps: [],
};

let appbe = {
  name: "app-be",
  script: "run.py",
  interpreter: "/usr/bin/python3",
};

let appfe = {
  name: "app-fe",
  script: "npm run dev",
  cwd: "web",
};

let ff = {
  name: "ff",
  script: "start_ff.py",
  interpreter: "python3",
  cwd :'./test',
  cron_restart: "* * * * *",
  autorestart: false,
}

if (master) {
  config.apps.push(appbe);
}
config.apps.push(appfe);
config.apps.push(ff);
module.exports = config;
