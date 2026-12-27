install:
	python3 -m venv .venv
	.venv/bin/pip install -r requirements.txt
	cd web && npm install

local:
	cd web && npm run build
	.venv/bin/python run.py

web-dev:
	cd web && npm run dev

e2e:
	node test/e2e.mjs

start:
	pm2 start pm2.config.js

restart:
	pm2 restart pm2.config.js

stop:
	pm2 stop pm2.config.js

delete:
	pm2 delete pm2.config.js

build:
	find ./  -name '*.py' -and -not -path node_modules | xargs black
	prettier --write .
	#apidoc -i app -o web/docs
	#apidoc-markdown -p web/docs -o web/src/components/api.md
	#sed -i '' 's/&lt;/\</g' web/src/components/api.md
	#sed -i '' 's/&gt;/\>/g' web/src/components/api.md
	#open web/src/components/api.md

buildimage:
	cd web; npm run build
	#docker build --platform=linux/amd64 -f  build/Dockerfile -t streamify .
	docker buildx build --platform linux/amd64,linux/arm64  -f  build/Dockerfile -t streamify .
pushimage:
	docker tag searstar:latest searstar:latest
	docker push searstar:latest

cleandocker:
	docker system prune -a



