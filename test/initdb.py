import requests


baseurl = "http://localhost:3700"
headers = {'Content-Type': 'application/json'}
data = {"username": "admin", "password":"admin"}
resp = requests.post('%s/login' % baseurl, json=data, headers=headers)
token  = resp.json()['data']['token']
headers['Authorization'] = 'Bearer %s' % token
resp = requests.get('%s/rtsps' % baseurl, headers=headers)
print(resp.json())
del headers['Content-Type']
resp = requests.get('%s/init_db' % baseurl, headers=headers)
print(resp.json())

