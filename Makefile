N ?= 100000
SQL = docker compose exec -T db mariadb shop

up:    ## start MariaDB with the binlog settings FLASHBACK needs
	docker compose up -d --wait

seed:  ## load N customers and their accounts, orders and items
	(echo "SET @n = $(N);"; cat sql/seed.sql) | $(SQL)

drill: seed  ## break the shop twice, roll each disaster back, verify
	./fb.py drill update
	./fb.py drill deploy

bench:  ## time FLASHBACK against a dump restore and a physical restore (about 17 minutes)
	uv run bench.py
	uv run report.py

limits:  ## show what FLASHBACK cannot undo, one experiment at a time (about 30 seconds)
	PYTHONUNBUFFERED=1 ./limits.py 2>&1 | tee results/limits.txt

down:  ## stop MariaDB and delete its data
	docker compose down -v
