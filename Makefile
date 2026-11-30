N ?= 100000
SQL = docker compose exec -T db mariadb shop

up:    ## start MariaDB with the binlog settings FLASHBACK needs
	docker compose up -d --wait

seed:  ## load N customers and their accounts, orders and items
	(echo "SET @n = $(N);"; cat sql/seed.sql) | $(SQL)

drill: seed  ## break the shop twice, roll each disaster back, verify
	./fb.py drill update
	./fb.py drill deploy

down:  ## stop MariaDB and delete its data
	docker compose down -v
