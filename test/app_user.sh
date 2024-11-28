ip='10.151.3.74'
ip='localhost'
# add
curl -H 'Content-Type: application/json' -d "{\"username\": \"admin\", \"password\":\"admin\"}" -X POST "http://$ip:3700/user"
curl -H 'Content-Type: application/json' -d "{\"username\": \"user\", \"password\":\"user\"}" -X POST "http://$ip:3700/user"

# get
echo "after creation"
curl "http://$ip:3700/user"

# update
curl -H 'Content-Type: application/json' -d "{\"username\": \"admin\", \"password\":\"Nebula123$%^\"}" -X PUT "http://$ip:3700/user"

# delete
curl -H 'Content-Type: application/json' -d "{\"username\": \"user\"}" -X DELETE "http://$ip:3700/user"
echo "after delete"
curl "http://$ip:3700/user"

