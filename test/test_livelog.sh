curl http://localhost:3800/init_db
curl -X DELETE http://localhost:3800/rtsp/1
curl -H 'Content-Type: application/json' -d '{"rtsp": "test2"}' -X POST http://localhost:3800/rtsps
curl -H 'Content-Type: application/json' -d '{"event_id": 1}' -X POST http://localhost:3800/action
curl -H 'Content-Type: application/json' -d '{"username":"admin", "password":"Nebula123$%^"}' -X POST http://localhost:3800/login
curl http://localhost:3800/rtsps -H 'Authorization:Bearer eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9'
curl -d "param1=value1&param2=value2" -X POST http://localhost:3800
curl -d "param1=value1&param2=value2" -X POST -H "Content-Type: application/x-www-form-urlencoded" http://localhost:3800
curl -X PUT -d 'name=mkyong&email=abc@gmail.com' http://localhost:3800
curl -X PUT -H "Content-Type: application/json" -d '{"name":"mkyong","email":"abc@gmail.com"}' http://localhost:3800