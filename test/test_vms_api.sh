#curl http://localhost:3700/init_db
#curl http://localhost:3700/rtsp/1
#curl http://localhost:3700/tags
#curl -X DELETE http://localhost:3700/rtsp/1
# insert
#curl -H 'Content-Type: application/json' -d '{"rtsp": "test2"}' -X POST http://localhost:3700/rtsps
# scan
#curl -H 'Content-Type: application/json' -d '{"event_id": 1}' -X POST http://localhost:3700/action
# get
#curl -H 'Content-Type: application/json' -d '{"event_id": 3}' -X POST http://localhost:3700/
#login
curl -H 'Content-Type: application/json' -d '{"username":"admin", "password":"Nebula123$%^"}' -X POST http://localhost:3700/login
#check
curl http://localhost:3700/rtsps -H 'Authorization:Bearer eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJmcmVzaCI6ZmFsc2UsImlhdCI6MTYzMTI0ODY3OCwianRpIjoiODFiOTU1NTQtNGY3YS00MDllLWFkZWQtNWU5YjMxOWNkM2U4IiwidHlwZSI6ImFjY2VzcyIsInN1YiI6ImFkbWluIiwibmJmIjoxNjMxMjQ4Njc4LCJleHAiOjE2MzEyNDk1Nzh9.AdHI2A0j7Yx7MYvBXmDjrA5TSNeV36ln7CyiOqWPEYk'
