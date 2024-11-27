date=`date +"%Y_%m_%d_%T"`
path="/storage4/appbackup"
from="/root/xinming/flask_app"

echo "backup"
to="${path}/${date}"
mkdir -p "${to}"
cp -r "${from}"/db "${to}"
cp -r "${from}"/ffconf "${to}"
cp -r "${from}"/thumbnail "${to}"

echo "remove old files"
find "${path}" -mindepth 1 -maxdepth 1 -ctime +7 -type d -exec echo {} \;
find "${path}" -mindepth 1 -maxdepth 1 -ctime +7 -type d -exec rm -rf {} \;
#find "${path}" -mindepth 1 -maxdepth 2 -ctime +7 -type d -exec echo {} \;
#find "/storage4" -mindepth 1 -maxdepth 2 -mtime +7  -type d -print;
echo "back done"
