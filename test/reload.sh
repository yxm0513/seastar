echo "reload"
path="/storage4/appbackup"
from="/root/xinming/flask_app"
mdkir -p "${from}"/db
mkdir -p "${from}"/ffconf/
cp -r "${path}"/db/* "${from}"/db/
cp -r "${path}"/ffconf/* "${from}"/ffconf/
cp -r "${path}"/thumbnail/* "${from}"/thumbnail/
python3 kill_ff.py
python3 start_ff.py
echo "done"
